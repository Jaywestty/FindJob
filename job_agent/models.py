"""Shared vocabulary for the application agent: steps, results, handoffs.

The agent works in a Plan -> Execute -> Validate loop (see
docs/AGENT_WORKFLOW.md). A step's execute() reports what happened;
validate() decides whether the outcome is trustworthy enough to persist as
done. These dataclasses are the contract between the loop, the step
registry, the stored run and the API, so none of those modules needs to
import each other.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

# Lifecycle values persisted in application_steps.status.
StepStatus = Literal["pending", "running", "done", "failed",
                     "waiting_for_user", "skipped"]
# Lifecycle values persisted in application_runs.status.
RunStatus = Literal["planned", "running", "waiting_for_user", "completed",
                    "failed", "cancelled"]

TERMINAL_RUN_STATUSES: frozenset[str] = frozenset(
    {"completed", "failed", "cancelled"})


@dataclass(frozen=True)
class Handoff:
    """A human action the agent cannot (or must not) take itself.

    kind is the UI hint (login, captcha, review_plan, review_cv, send_email,
    submit_form); message says what to do in plain language and url is
    where to do it. Handoffs are persisted with the step, so a run can pause
    for days and resume exactly where it stopped.
    """
    kind: str
    message: str
    url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "message": self.message, "url": self.url}


@dataclass
class StepContext:
    """State one step may read and write during a single Execute pass.

    job is the snapshot taken when the run was planned (so purging the
    posting cannot break an in-flight application), artifacts_dir is where
    files for this run live, and data is the run's JSON scratchpad: it is
    carried across steps and resumes, which is what lets a step stop at a
    login wall and continue later without redoing its work.
    """
    run_id: int
    job: dict[str, Any]
    artifacts_dir: str
    base_cv_path: str = ""
    db_path: str = ""
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class StepResult:
    """What execute() returns: an outcome, a human-readable detail and,
    when the run is pausing, the handoff that explains what you must do."""
    status: Literal["done", "waiting", "failed"]
    detail: str = ""
    handoff: Handoff | None = None
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class Validation:
    """What validate() returns: is this step's outcome trustworthy?
    ok=False stops the run as failed and detail is shown to the person."""
    ok: bool
    detail: str = ""
