"""Queue and drive fully automated application runs.

The hunt is a client of the API (the API owns the database), so every
function here takes a small client object with the handful of calls the
loop needs: list jobs and runs, create a run, advance it, update a job.
tests/test_hunt.py uses a fake; jobhunt.py wires the real HTTP client.

The 3-day freshness window, the exclusions (already applied, an active run,
already parked as "needs you") and the stop conditions live here once, so
the CLI and the subagents driving it cannot drift.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Protocol

from job_profile.vocab import COUNTRY_GROUPS

# A run in one of these states means the job is already being worked on.
ACTIVE_RUN_STATUSES = ("planned", "running", "waiting_for_user")
# advance_until stops here: waiting on a person/agent, or finished.
SETTLED_RUN_STATUSES = ("waiting_for_user", "completed", "failed", "cancelled")

# Jobs parked for the person carry this in their notes.
NEEDS_YOU_MARK = "[needs you]"


class HuntClient(Protocol):
    """The API calls the hunt needs. jobhunt.ApiClient implements them."""

    def jobs(self, params: dict[str, Any]) -> dict[str, Any]: ...
    def job(self, job_id: int) -> dict[str, Any]: ...
    def runs(self, params: dict[str, Any]) -> dict[str, Any]: ...
    def create_run(self, job_id: int) -> dict[str, Any]: ...
    def run(self, run_id: int) -> dict[str, Any]: ...
    def advance(self, run_id: int,
                decision: str | None = None) -> dict[str, Any]: ...
    def patch_job(self, job_id: int, patch: dict[str, Any]) -> dict[str, Any]: ...


# --------------------------------------------------------------------------
# Queue
# --------------------------------------------------------------------------

def posted_day(job: dict[str, Any]) -> date | None:
    """The posting's calendar day, or None when the source gave no date."""
    raw = str(job.get("posted_date") or "")
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def active_run_job_ids(client: HuntClient) -> set[int]:
    runs = client.runs({"limit": 500}).get("runs", [])
    return {int(r["job_id"]) for r in runs
            if r.get("status") in ACTIVE_RUN_STATUSES}


def is_needs_you(job: dict[str, Any]) -> bool:
    return NEEDS_YOU_MARK in str(job.get("notes") or "")


def location_countries(location: str | None) -> set[str]:
    """Country names mentioned in a job location ("Berlin, Germany")."""
    text = f" {str(location or '').lower()} "
    return {c for c in COUNTRY_GROUPS
            if re.search(r"(?<![a-z])" + re.escape(c) + r"(?![a-z])", text)}


def is_foreign(job: dict[str, Any], home_country: str) -> bool:
    """The posting is tied to a country that is not the applicant's.

    A worldwide-remote posting is open to anyone, so it is never foreign.
    A location with no recognizable country is not foreign either: there is
    nothing to prove it.
    """
    if str(job.get("remote_scope") or "").strip().lower() == "worldwide":
        return False
    countries = location_countries(job.get("location"))
    if not countries:
        return False
    return home_country.strip().lower() not in countries


def eligible_jobs(client: HuntClient, days: int = 3,
                  today: date | None = None,
                  limit: int = 50,
                  min_match: float = 0.0,
                  home_country: str = "") -> list[dict[str, Any]]:
    """Fresh, unapplied jobs with no active run and no "needs you" mark,
    best match first.

    "Within N days" is inclusive: on Dec 14 a job posted Dec 11 still
    counts, Dec 10 does not. Jobs with no posting date are skipped - there
    is no way to know they are fresh.

    Jobs below ``min_match``, remote postings classified as restricted
    (not open to the applicant's location) and postings tied to a country
    other than ``home_country`` (unless worldwide remote) are not worth an
    application, so they never enter the queue.
    """
    today = today or date.today()
    cutoff = today - timedelta(days=days)
    busy = active_run_job_ids(client)
    data = client.jobs({"applied": False, "sort": "match", "limit": 2000})
    found: list[dict[str, Any]] = []
    for job in data.get("jobs", []):
        if (job.get("applied") or job.get("not_interested")
                or int(job["id"]) in busy or is_needs_you(job)):
            continue
        if float(job.get("match_percentage") or 0) < float(min_match):
            continue
        if str(job.get("remote_scope") or "").strip().lower() == "restricted":
            continue
        if home_country and is_foreign(job, home_country):
            continue
        posted = posted_day(job)
        if posted is None or posted < cutoff:
            continue
        found.append(job)
    found.sort(key=lambda j: (-(j.get("match_percentage") or 0), j["id"]))
    return found[:limit]


# --------------------------------------------------------------------------
# Driving one application
# --------------------------------------------------------------------------

def generate_brief(artifacts_dir: str | Path,
                   base_cv_path: str | Path) -> Path:
    """Write tailoring_brief.md from requirements.json + the base CV.

    tailor_cv would write the same brief, but it consumes the optional draft
    at the same moment, so the agent needs the brief *before* advancing.
    """
    from .cv.base import load_base_cv
    from .cv.requirements import Requirements
    from .cv.tailor import write_brief

    folder = Path(artifacts_dir)
    reqs_path = folder / "requirements.json"
    if not reqs_path.is_file():
        raise FileNotFoundError(
            f"{reqs_path} is missing; advance the run past extract_requirements")
    base = load_base_cv(base_cv_path)
    reqs = Requirements.from_dict(
        json.loads(reqs_path.read_text(encoding="utf-8")))
    return write_brief(base, reqs, folder / "tailoring_brief.md")


def check_draft(artifacts_dir: str | Path,
                base_cv_path: str | Path) -> list[str]:
    """The truthfulness guard on the agent's draft, before it is consumed.

    Empty list means safe to advance. Running tailor_cv with a bad draft
    fails the run permanently, so this is the cheap check first.
    """
    from .cv.base import load_base_cv
    from .cv.tailor import load_draft, validate_draft

    folder = Path(artifacts_dir)
    base = load_base_cv(base_cv_path)
    try:
        draft = load_draft(folder / "tailored_cv.yaml")
    except Exception as exc:  # noqa: BLE001  # DraftRejected or YAML trouble
        return [str(exc)]
    if draft is None:
        return [f"{folder / 'tailored_cv.yaml'} is missing"]
    return validate_draft(base, draft)


def start_application(client: HuntClient, job_id: int, artifacts_root: str | Path,
                      base_cv_path: str | Path) -> dict[str, Any]:
    """Create the run, capture the JD, extract requirements, write the brief.

    Returns {"run": ..., "brief": path or None}. The caller writes
    tailored_cv.yaml next, checks it, then advances.
    """
    run = client.create_run(job_id)
    run_id = int(run["id"])
    for _ in range(2):  # fetch_jd, extract_requirements
        if run.get("status") in ("failed", "cancelled"):
            return {"run": run, "brief": None}
        run = client.advance(run_id)
    brief = generate_brief(Path(artifacts_root) / f"run-{run_id}", base_cv_path)
    return {"run": run, "brief": brief}


def advance_until(client: HuntClient, run_id: int, decision: str | None = None,
                  max_steps: int = 15) -> dict[str, Any]:
    """Advance one step at a time until the run waits, finishes or fails.

    With decision ("approved"/"rejected") the first call resumes a handoff;
    without it, a waiting run is returned untouched instead of raising 409.
    """
    run = client.run(run_id)
    if decision is not None:
        run = client.advance(run_id, decision)
    for _ in range(max_steps):
        if run.get("status") in SETTLED_RUN_STATUSES:
            return run
        run = client.advance(run_id)
    return run


def finish_application(client: HuntClient, run_id: int,
                       max_handoffs: int = 6) -> dict[str, Any]:
    """After the application was actually sent/submitted: approve every
    remaining handoff and let record_application update tracking.

    A run may pause at more than one gate (CV review, then login, then the
    final submission), so approving only the first one left the run waiting
    and never recorded the application.
    """
    run = client.run(run_id)
    for _ in range(max_handoffs):
        if run.get("status") != "waiting_for_user":
            break
        run = client.advance(run_id, "approved")
    return advance_until(client, run_id)


def compose_email(client: HuntClient, run_id: int,
                  artifacts_root: str | Path, opener=None) -> dict[str, Any]:
    """Open the run's drafted email in the person's mail app; never send it.

    The draft already carries the recipient, subject and attachments, so this
    is the handover point: the person checks the mail and presses Send
    themselves, then approves the send handoff. ``opener`` is injected by
    tests so the suite never launches a mail client.
    """
    from .apply.email import open_in_mail_app

    run = client.run(run_id)
    data = run.get("data") or {}
    eml = Path(str(data.get("email_eml") or ""))
    if not eml.is_file():
        candidate = Path(artifacts_root) / f"run-{run_id}" / "email.eml"
        if candidate.is_file():
            eml = candidate
    if not eml.is_file():
        raise FileNotFoundError(
            f"run {run_id} has no drafted email yet; advance it to "
            "draft_email first")
    how = open_in_mail_app(eml, opener=opener)
    return {"run": run, "eml": str(eml), "how": how}


def park_job(client: HuntClient, job_id: int,
             reason: str) -> dict[str, Any]:
    """Mark a job as needing the person, keeping any existing notes."""
    job = client.job(job_id)
    existing = str(job.get("notes") or "").strip()
    if NEEDS_YOU_MARK in existing:
        return job
    line = f"{NEEDS_YOU_MARK} {reason.strip()}".strip()
    return client.patch_job(job_id,
                            {"notes": (existing + "\n" + line).strip()})
