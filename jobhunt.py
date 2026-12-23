#!/usr/bin/env python3
"""Drive the fully automated job hunt from the command line.

The /jobhunt OpenCode command (and every subagent it spawns) uses this
script so the deterministic parts - the 3-day queue, driving a run to its
next handoff, finishing it, parking a job for the person - are tested code
instead of prose in a prompt. The reasoning (CV draft) and the browser work
stay with the agent; this CLI never opens a page.

Every command talks to the running API over HTTP and never reads the
database directly; job_agent/hunt.py holds the logic.

Examples:
  uv run python jobhunt.py queue
  uv run python jobhunt.py start --job 2613
  uv run python jobhunt.py check-draft 4
  uv run python jobhunt.py advance 4
  uv run python jobhunt.py compose 4
  uv run python jobhunt.py finish 4
  uv run python jobhunt.py needs-you --job 2613 --reason "email application"
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import requests
import yaml

from job_agent import hunt

BASE_DIR = Path(__file__).resolve().parent
DEFAULTS_FILE = BASE_DIR / "agent_defaults.yaml"
API_BASE = os.environ.get("JOBTOOL_API", "http://127.0.0.1:8000")


def db_path() -> str:
    try:
        from job_ingest.config import load_config
        return str(load_config(BASE_DIR / "config.yaml").db_path)
    except Exception:  # noqa: BLE001
        return str(BASE_DIR / "jobs.db")


def artifacts_root() -> Path:
    return Path(db_path()).parent / "applications"


def base_cv_path() -> Path:
    return Path(db_path()).parent / "base_cv.yaml"


def home_country() -> str:
    """The country part of the saved home location ("Lagos, Nigeria")."""
    try:
        data = yaml.safe_load(
            (BASE_DIR / "profile.yaml").read_text(encoding="utf-8")) or {}
        home = ((data.get("onboarding") or {}).get("home_location")
                or data.get("home_location") or "")
        return str(home).split(",")[-1].strip().lower()
    except Exception:  # noqa: BLE001
        return ""


def load_defaults() -> dict[str, Any]:
    if not DEFAULTS_FILE.is_file():
        return {}
    raw = yaml.safe_load(DEFAULTS_FILE.read_text(encoding="utf-8"))
    return raw if isinstance(raw, dict) else {}


class ApiClient:
    """The handful of API calls the hunt needs, over requests."""

    def __init__(self, base: str = API_BASE) -> None:
        self.base = base.rstrip("/")

    def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        response = requests.request(method, f"{self.base}{path}",
                                    timeout=60, **kwargs)
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail")
            except ValueError:
                detail = response.text[:300]
            raise RuntimeError(
                f"{method} {path} -> HTTP {response.status_code}: {detail}")
        return response.json()

    @staticmethod
    def _params(params: dict[str, Any]) -> dict[str, str]:
        return {k: (str(v).lower() if isinstance(v, bool) else str(v))
                for k, v in params.items() if v is not None}

    def jobs(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._call("GET", "/api/jobs", params=self._params(params))

    def job(self, job_id: int) -> dict[str, Any]:
        return self._call("GET", f"/api/jobs/{job_id}")

    def runs(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._call("GET", "/api/applications",
                          params=self._params(params))

    def create_run(self, job_id: int) -> dict[str, Any]:
        return self._call("POST", "/api/applications",
                          json={"job_id": job_id})

    def run(self, run_id: int) -> dict[str, Any]:
        return self._call("GET", f"/api/applications/{run_id}")

    def advance(self, run_id: int,
                decision: str | None = None) -> dict[str, Any]:
        body = {"decision": decision} if decision else {}
        return self._call("POST", f"/api/applications/{run_id}/advance",
                          json=body)

    def patch_job(self, job_id: int, patch: dict[str, Any]) -> dict[str, Any]:
        return self._call("PATCH", f"/api/jobs/{job_id}", json=patch)


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------

def print_run(run: dict[str, Any]) -> None:
    print(f"run={run.get('id')} job={run.get('job_id')} "
          f"status={run.get('status')} current={run.get('current_step')}")
    for step in run.get("steps") or []:
        detail = f" - {step['detail']}" if step.get("detail") else ""
        print(f"  [{step['status']:<16}] {step['name']}{detail}")
    waiting = next((s for s in run.get("steps") or []
                    if s.get("status") == "waiting_for_user"), None)
    if waiting and waiting.get("handoff"):
        handoff = waiting["handoff"]
        print(f"HANDOFF {handoff.get('kind')}: {handoff.get('message')}")
        if handoff.get("url"):
            print(f"  url={handoff['url']}")


def print_queue(jobs: list[dict[str, Any]]) -> None:
    print(f"eligible={len(jobs)}")
    for job in jobs:
        print(f"  {(job.get('match_percentage') or 0):5.1f}  "
              f"#{job['id']:<5} {job.get('title') or 'Untitled'} "
              f"- {job.get('company') or 'Unknown'} "
              f"[{job.get('location') or '-'}] "
              f"posted {str(job.get('posted_date') or '')[:10]}")


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def cmd_queue(args: argparse.Namespace, client: ApiClient) -> int:
    hunt_cfg = load_defaults().get("hunt") or {}
    days = args.days if args.days is not None else int(hunt_cfg.get("days", 3))
    min_match = float(hunt_cfg.get("min_match", 0))
    jobs = hunt.eligible_jobs(client, days=days, limit=args.limit,
                              min_match=min_match,
                              home_country=home_country())
    if args.json:
        print(json.dumps(jobs, indent=2, ensure_ascii=False))
    else:
        print_queue(jobs)
    return 0


def cmd_start(args: argparse.Namespace, client: ApiClient) -> int:
    result = hunt.start_application(client, args.job, artifacts_root(),
                                    base_cv_path())
    run = result["run"]
    print_run(run)
    if result["brief"] is None:
        print("start failed: the run did not reach extract_requirements")
        return 1
    folder = artifacts_root() / f"run-{run['id']}"
    print(f"brief={result['brief']}")
    print(f"draft={folder / 'tailored_cv.yaml'}")
    print(f"next: write the draft, run `check-draft {run['id']}`, "
          f"then `advance {run['id']}`")
    return 0


def cmd_check_draft(args: argparse.Namespace, _client: ApiClient) -> int:
    problems = hunt.check_draft(artifacts_root() / f"run-{args.run}",
                                base_cv_path())
    if problems:
        print("REJECTED")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("SAFE: the draft passes the truthfulness guard")
    return 0


def cmd_advance(args: argparse.Namespace, client: ApiClient) -> int:
    run = hunt.advance_until(client, args.run, decision=args.decision,
                             max_steps=args.max_steps)
    print_run(run)
    return 1 if run.get("status") == "failed" else 0


def cmd_compose(args: argparse.Namespace, client: ApiClient) -> int:
    """Open the drafted email in the mail app; the person still presses Send."""
    result = hunt.compose_email(client, args.run, artifacts_root())
    run = result["run"]
    print(f"run={run.get('id')} status={run.get('status')} "
          f"current={run.get('current_step')}")
    print(f"draft={result['eml']}")
    print(result["how"])
    print("Send is yours to click: check the draft, press Send, then record "
          f"it with `uv run python jobhunt.py finish {args.run}`.")
    return 0


def cmd_finish(args: argparse.Namespace, client: ApiClient) -> int:
    run = hunt.finish_application(client, args.run)
    print_run(run)
    job = client.job(int(run["job_id"]))
    print(f"tracking: applied={job.get('applied')} "
          f"date={job.get('applied_date')}")
    if job.get("notes"):
        print(f"notes: {job['notes']}")
    return 0 if run.get("status") == "completed" else 1


def cmd_needs_you(args: argparse.Namespace, client: ApiClient) -> int:
    job = hunt.park_job(client, args.job, args.reason)
    print(f"job={job['id']} parked")
    print(f"notes: {job.get('notes')}")
    return 0


def cmd_status(args: argparse.Namespace, client: ApiClient) -> int:
    data = client.runs({"limit": args.limit})
    print(f"total={data.get('total')}")
    for run in data.get("runs") or []:
        print(f"  #{run['id']:<4} job={run['job_id']:<5} "
              f"{run['status']:<16} {run.get('job_title') or ''} "
              f"({run.get('current_step') or 'no step'})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Drive the automated job hunt (see docs/JOBHUNT.md).")
    sub = parser.add_subparsers(dest="command", required=True)

    q = sub.add_parser("queue", help="jobs to apply to now")
    q.add_argument("--days", type=int, default=None)
    q.add_argument("--limit", type=int, default=10)
    q.add_argument("--json", action="store_true")
    q.set_defaults(func=cmd_queue)

    s = sub.add_parser("start", help="create a run and write the tailoring brief")
    s.add_argument("--job", type=int, required=True)
    s.set_defaults(func=cmd_start)

    b = sub.add_parser("check-draft", help="validate tailored_cv.yaml")
    b.add_argument("run", type=int)
    b.set_defaults(func=cmd_check_draft)

    a = sub.add_parser("advance", help="advance until the next handoff")
    a.add_argument("run", type=int)
    a.add_argument("--decision", choices=["approved", "rejected"])
    a.add_argument("--max-steps", type=int, default=15)
    a.set_defaults(func=cmd_advance)

    c = sub.add_parser("compose",
                       help="open the drafted email in your mail app")
    c.add_argument("run", type=int)
    c.set_defaults(func=cmd_compose)

    f = sub.add_parser("finish", help="record a submitted application")
    f.add_argument("run", type=int)
    f.set_defaults(func=cmd_finish)

    n = sub.add_parser("needs-you", help="park a job for the person")
    n.add_argument("--job", type=int, required=True)
    n.add_argument("--reason", required=True)
    n.set_defaults(func=cmd_needs_you)

    st = sub.add_parser("status", help="recent runs")
    st.add_argument("--limit", type=int, default=20)
    st.set_defaults(func=cmd_status)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    client = ApiClient()
    try:
        return int(args.func(args, client))
    except RuntimeError as exc:
        print(f"error: {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
