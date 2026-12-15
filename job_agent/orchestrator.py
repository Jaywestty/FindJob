"""The Plan -> Execute -> Validate loop for one job application.

Plan: create() snapshots the posting, classifies the application route and
stores an ordered step list. Execute: advance() runs exactly one step, so
an HTTP request never blocks on long work and the caller stays in control.
Validate: a step only counts as done after its own validate() passes; a
failed check stops the run instead of letting the next step build on it.

Human handoffs are first-class state, not errors. A step can return
"waiting", the run is parked as waiting_for_user with the handoff stored,
and a later advance(decision="approved") resumes the same step with its
scratch data intact. The agent never submits an application by itself: the
submit step is always a handoff.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from . import store
from .models import (TERMINAL_RUN_STATUSES, Handoff, StepContext, StepResult,
                     Validation)
from .registry import StepRegistry

log = logging.getLogger(__name__)

# Route decides which steps a run gets. All routes share the CV pipeline;
# email ends in a send handoff and records the application, while form
# routes prepare a form pack, pause at login when the platform needs it,
# wait for the submission, then record it too.
_CV_STEPS: tuple[str, ...] = (
    "fetch_jd",
    "extract_requirements",
    "tailor_cv",
    "ats_check",
    "write_cover_letter",
    # The documented gate: a person (in /apply) or the reviewer subagent
    # (in /jobhunt) must approve the CV before any form is prepared.
    "await_cv_review",
)
_FORM_STEPS: tuple[str, ...] = (
    *_CV_STEPS, "prepare_form_pack", "await_login", "await_form_submission",
    "record_application",
)
ROUTE_STEPS: dict[str, tuple[str, ...]] = {
    "email": (*_CV_STEPS, "draft_email", "await_email_sent",
              "record_application"),
    "ats": _FORM_STEPS,
    "portal": _FORM_STEPS,
}

# A posting hosted on one of these is a structured ATS form.
_ATS_HOSTS = ("greenhouse", "lever", "ashby", "workable", "smartrecruiters",
              "myworkdayjobs", "jobvite")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_EMAIL_HINT_RE = re.compile(r"\b(send|email|e-mail)\b", re.IGNORECASE)


class AgentError(Exception):
    """Base class for problems the API maps to an HTTP status."""


class NotFound(AgentError):
    """The run or the job does not exist."""


class PlanError(AgentError):
    """The requested plan is not valid (unknown step, bad decision, ...)."""


class HandoffPending(AgentError):
    """The run is waiting for a person; resume it with a decision."""

    def __init__(self, handoff: dict[str, Any] | None, detail: str = "") -> None:
        self.handoff = handoff
        self.detail = detail
        super().__init__(detail or "The run is waiting for you")


class RunFinished(AgentError):
    """The run is already completed, failed or cancelled."""


def classify_route(job: dict[str, Any]) -> str:
    """Pick how this posting is applied to: ats, email or portal.

    URL/source wins (an ATS link is an ATS link even if the description
    mentions an address); otherwise an address plus "send/email" in the
    description means email; everything else is a hand-filled portal.
    """
    origin = " ".join(str(job.get(k) or "") for k in ("url", "source")).lower()
    if any(host in origin for host in _ATS_HOSTS):
        return "ats"
    description = str(job.get("description") or "")
    if _EMAIL_RE.search(description) and _EMAIL_HINT_RE.search(description):
        return "email"
    return "portal"


def _current_step(steps: list[dict[str, Any]]) -> str | None:
    """The step a person should look at: a waiting handoff first, then the
    next step to run."""
    for step in steps:
        if step["status"] == "waiting_for_user":
            return step["name"]
    for step in steps:
        if step["status"] in ("pending", "running"):
            return step["name"]
    return None


class Orchestrator:
    """PEV loop over the ledger. One instance per API call is cheap."""

    def __init__(self, db_path: str, registry: StepRegistry,
                 artifacts_root: str | Path | None = None,
                 base_cv_path: str | Path | None = None) -> None:
        self.db_path = db_path
        self.registry = registry
        base = Path(db_path).parent
        self.artifacts_root = (Path(artifacts_root) if artifacts_root is not None
                               else base / "applications")
        self.base_cv_path = (Path(base_cv_path) if base_cv_path is not None
                             else base / "base_cv.yaml")

    # -- Plan ---------------------------------------------------------

    def create(self, job_id: int, steps: list[str] | None = None) -> dict[str, Any]:
        """Snapshot the job and store an ordered plan. Nothing runs yet."""
        from job_ingest.db import init_db
        from job_ingest.tracking import get_job

        init_db(self.db_path)
        job = get_job(self.db_path, job_id)
        if job is None:
            raise NotFound(f"No job with id {job_id}")
        route = classify_route(job)
        names = list(steps) if steps is not None else list(ROUTE_STEPS[route])
        if not names:
            raise PlanError("An application run needs at least one step")
        for name in names:
            if not self.registry.has(name):
                raise PlanError(
                    f"Unknown step {name!r}; registered: {self.registry.names()}")
        run_id = store.create_run(self.db_path, job_id, route, names,
                                  data={"job": dict(job)})
        self.artifacts_dir(run_id).mkdir(parents=True, exist_ok=True)
        store.add_event(self.db_path, run_id, "run_created",
                        f"route={route}, steps={names}")
        return self.get(run_id)

    # -- Read ---------------------------------------------------------

    def artifacts_dir(self, run_id: int) -> Path:
        """Per-run folder for CVs, drafts and screenshots (gitignored)."""
        return self.artifacts_root / f"run-{run_id}"

    def get(self, run_id: int) -> dict[str, Any]:
        run = store.get_run(self.db_path, run_id)
        if run is None:
            raise NotFound(f"No application run with id {run_id}")
        run["steps"] = store.get_steps(self.db_path, run_id)
        run["events"] = store.get_events(self.db_path, run_id)
        run["current_step"] = _current_step(run["steps"])
        return run

    def list(self, status: str | None = None, job_id: int | None = None,
             limit: int = 50, offset: int = 0) -> dict[str, Any]:
        runs, total = store.list_runs(self.db_path, status=status,
                                      job_id=job_id, limit=limit,
                                      offset=offset)
        for run in runs:
            steps = store.get_steps(self.db_path, run["id"])
            run["current_step"] = _current_step(steps)
        return {"total": total, "limit": limit, "offset": offset,
                "runs": runs}

    # -- Execute + Validate -------------------------------------------

    def advance(self, run_id: int,
                decision: str | None = None) -> dict[str, Any]:
        """Run and validate exactly one step, or resume a waiting handoff.

        decision is None for normal progress, "approved" to resume a
        handoff, or "rejected" to cancel the run at the handoff.
        """
        run = store.get_run(self.db_path, run_id)
        if run is None:
            raise NotFound(f"No application run with id {run_id}")
        if run["status"] in TERMINAL_RUN_STATUSES:
            raise RunFinished(f"Run {run_id} is already {run['status']}")

        waiting = store.waiting_step(self.db_path, run_id)
        if waiting is not None:
            return self._resume(run, waiting, decision)
        if decision is not None:
            raise PlanError("No step is waiting for a decision")

        step_row = store.first_pending_step(self.db_path, run_id)
        if step_row is None:
            # Every step is terminal but the run was never closed.
            store.set_run_status(self.db_path, run_id, "completed")
            return self.get(run_id)
        return self._run_step(run, step_row)

    def _run_step(self, run: dict[str, Any],
                  step_row: dict[str, Any]) -> dict[str, Any]:
        try:
            step = self.registry.get(step_row["name"])
        except KeyError as exc:
            store.finish_step(self.db_path, step_row["id"], "failed", str(exc))
            store.set_run_status(self.db_path, run["id"], "failed")
            store.add_event(self.db_path, run["id"], "step_failed", str(exc),
                            step_id=step_row["id"])
            return self.get(run["id"])

        ctx = StepContext(run_id=run["id"],
                          job=run["data"].get("job", {}),
                          artifacts_dir=str(self.artifacts_dir(run["id"])),
                          base_cv_path=str(self.base_cv_path),
                          db_path=self.db_path,
                          data=dict(run["data"]))
        store.set_run_status(self.db_path, run["id"], "running")
        store.start_step(self.db_path, step_row["id"])
        event = ("step_resumed" if step_row.get("status") == "running"
                 else "step_started")
        store.add_event(self.db_path, run["id"], event,
                        step_row["name"], step_id=step_row["id"])

        try:
            result = step.execute(ctx)
        except Exception as exc:  # noqa: BLE001  # a step crash is run state
            log.exception("Step %s crashed", step_row["name"])
            detail = f"{type(exc).__name__}: {exc}"
            store.finish_step(self.db_path, step_row["id"], "failed", detail)
            store.set_run_status(self.db_path, run["id"], "failed",
                                 data=ctx.data)
            store.add_event(self.db_path, run["id"], "step_failed", detail,
                            step_id=step_row["id"])
            return self.get(run["id"])

        if result.status == "failed":
            store.finish_step(self.db_path, step_row["id"], "failed",
                              result.detail)
            store.set_run_status(self.db_path, run["id"], "failed",
                                 data=ctx.data)
            store.add_event(self.db_path, run["id"], "step_failed",
                            result.detail, step_id=step_row["id"])
            return self.get(run["id"])

        if result.status == "waiting":
            handoff = result.handoff.to_dict() if result.handoff else None
            store.finish_step(self.db_path, step_row["id"], "waiting_for_user",
                              result.detail, handoff=handoff)
            store.set_run_status(self.db_path, run["id"], "waiting_for_user",
                                 data=ctx.data)
            kind = handoff["kind"] if handoff else "waiting"
            store.add_event(self.db_path, run["id"], "handoff",
                            f"{kind}: {result.detail}",
                            step_id=step_row["id"])
            return self.get(run["id"])

        validation = self._validate(step, ctx, result)
        if not validation.ok:
            detail = f"validation failed: {validation.detail}"
            store.finish_step(self.db_path, step_row["id"], "failed", detail)
            store.set_run_status(self.db_path, run["id"], "failed",
                                 data=ctx.data)
            store.add_event(self.db_path, run["id"], "step_failed", detail,
                            step_id=step_row["id"])
            return self.get(run["id"])

        store.finish_step(self.db_path, step_row["id"], "done", result.detail)
        store.set_run_status(self.db_path, run["id"], "running", data=ctx.data)
        store.add_event(self.db_path, run["id"], "step_done", result.detail,
                        step_id=step_row["id"])
        return self._after_step(run["id"])

    def _resume(self, run: dict[str, Any], step_row: dict[str, Any],
                decision: str | None) -> dict[str, Any]:
        if decision is None:
            raise HandoffPending(step_row.get("handoff"),
                                 step_row.get("detail") or "")
        if decision == "rejected":
            store.finish_step(self.db_path, step_row["id"], "skipped",
                              "Rejected by the person")
            store.skip_open_steps(self.db_path, run["id"])
            store.set_run_status(self.db_path, run["id"], "cancelled")
            store.add_event(self.db_path, run["id"], "run_cancelled",
                            "handoff rejected by the person",
                            step_id=step_row["id"])
            return self.get(run["id"])

        try:
            step = self.registry.get(step_row["name"])
        except KeyError as exc:
            store.finish_step(self.db_path, step_row["id"], "failed", str(exc))
            store.set_run_status(self.db_path, run["id"], "failed")
            return self.get(run["id"])

        ctx = StepContext(run_id=run["id"],
                          job=run["data"].get("job", {}),
                          artifacts_dir=str(self.artifacts_dir(run["id"])),
                          base_cv_path=str(self.base_cv_path),
                          db_path=self.db_path,
                          data={**run["data"], "decision": decision})
        result = StepResult(status="done", detail="approved by the person")
        validation = self._validate(step, ctx, result)
        if not validation.ok:
            detail = f"validation failed: {validation.detail}"
            store.finish_step(self.db_path, step_row["id"], "failed", detail)
            store.set_run_status(self.db_path, run["id"], "failed",
                                 data=ctx.data)
            store.add_event(self.db_path, run["id"], "step_failed", detail,
                            step_id=step_row["id"])
            return self.get(run["id"])

        store.finish_step(self.db_path, step_row["id"], "done",
                          f"{step_row.get('detail') or ''} "
                          f"({decision} by the person)".strip())
        store.set_run_status(self.db_path, run["id"], "running", data=ctx.data)
        store.add_event(self.db_path, run["id"], "handoff_resolved",
                        f"{decision} by the person", step_id=step_row["id"])
        return self._after_step(run["id"])

    def _validate(self, step: Any, ctx: StepContext,
                  result: StepResult) -> Validation:
        try:
            return step.validate(ctx, result)
        except Exception as exc:  # noqa: BLE001  # a validator crash is a fail
            log.exception("Validation of %s crashed", step.name)
            return Validation(False, f"{type(exc).__name__}: {exc}")

    def _after_step(self, run_id: int) -> dict[str, Any]:
        """Close the run when nothing is left, otherwise keep it running."""
        if store.first_pending_step(self.db_path, run_id) is None:
            store.set_run_status(self.db_path, run_id, "completed")
            store.add_event(self.db_path, run_id, "run_completed",
                            "all steps validated")
        else:
            store.set_run_status(self.db_path, run_id, "running")
        return self.get(run_id)

    def cancel(self, run_id: int) -> dict[str, Any]:
        run = store.get_run(self.db_path, run_id)
        if run is None:
            raise NotFound(f"No application run with id {run_id}")
        if run["status"] in TERMINAL_RUN_STATUSES:
            raise RunFinished(f"Run {run_id} is already {run['status']}")
        skipped = store.skip_open_steps(self.db_path, run_id)
        store.set_run_status(self.db_path, run_id, "cancelled")
        store.add_event(self.db_path, run_id, "run_cancelled",
                        f"cancelled by the person ({skipped} step(s) skipped)")
        return self.get(run_id)
