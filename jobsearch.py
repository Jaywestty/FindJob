#!/usr/bin/env python3
"""Discover fresh jobs with boolean searches and feed them to the boards.

The /jobsearch OpenCode command uses this script for the deterministic
parts: building the per-platform search plan from your profile and the
boolean config, and storing what the browser found (24-hour window guard,
idempotent on the URL, then a rescore). The browser work stays with the
agent; this CLI never opens a page.

Every command talks to the running API over HTTP and never reads the
database directly; job_agent/search.py holds the logic.

Examples:
  uv run python jobsearch.py plan
  uv run python jobsearch.py plan --platform linkedin --json
  uv run python jobsearch.py store --from-json applications/found.json
  uv run python jobsearch.py store --url https://... --title "Backend Engineer" --posted 2026-12-23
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

from job_agent import search

BASE_DIR = Path(__file__).resolve().parent
API_BASE = os.environ.get("JOBTOOL_API", "http://127.0.0.1:8000")


# --------------------------------------------------------------------------
# Personal inputs (config + profile)
# --------------------------------------------------------------------------

def load_section() -> dict[str, Any]:
    """The merged ``jobsearch`` section of config.yaml / config.local.yaml."""
    from job_ingest.config import load_config
    return load_config(BASE_DIR / "config.yaml").section("jobsearch")


def _profile() -> dict[str, Any]:
    path = BASE_DIR / "profile.yaml"
    if not path.is_file():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def profile_roles() -> list[str]:
    """Target roles for the boolean query: profile target_roles, else the
    role families onboarding found in the CV."""
    roles = [str(r).strip() for r in (_profile().get("target_roles") or [])
             if str(r).strip()]
    if roles:
        return roles
    from job_ingest.config import load_config
    cfg = load_config(BASE_DIR / "config.yaml")
    return [c.id for c in cfg.role_categories if c.id]


def home_location() -> str:
    data = _profile()
    return str((data.get("onboarding") or {}).get("home_location")
               or data.get("home_location") or "")


# --------------------------------------------------------------------------
# API client (the API owns the database)
# --------------------------------------------------------------------------

class ApiClient:
    """The two API calls the search needs, over requests."""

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

    def create_job(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._call("POST", "/api/jobs", json=payload)

    def rescore(self) -> dict[str, Any]:
        return self._call("POST", "/api/rescore")


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def cmd_plan(args: argparse.Namespace, _client: ApiClient) -> int:
    plan = search.search_plan(
        profile_roles(), location=home_location(), section=load_section(),
        platforms=[args.platform] if args.platform else None)
    if args.json:
        print(json.dumps([q.to_dict() for q in plan], indent=2,
                         ensure_ascii=False))
    else:
        for q in plan:
            print(f"[{q.platform}] window={q.window_hours}h")
            print(f"  query: {q.query}")
            print(f"  url:   {q.url}")
    return 0


def cmd_store(args: argparse.Namespace, client: ApiClient) -> int:
    window = int(load_section().get("window_hours",
                                    search.DEFAULT_WINDOW_HOURS))
    if args.from_json:
        raw = json.loads(Path(args.from_json).read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw = raw.get("jobs") or []
        found = [search.FoundJob.from_dict(item) for item in raw]
    else:
        if not args.url:
            print("error: --url or --from-json is required")
            return 2
        description = ""
        if args.description_file:
            description = Path(args.description_file).read_text(
                encoding="utf-8")
        found = [search.FoundJob(url=args.url, title=args.title or "",
                                 company=args.company or "",
                                 location=args.location or "",
                                 description=description,
                                 posted_date=args.posted)]
    report = search.store_found(client, found, window_hours=window,
                                force=args.force,
                                rescore=not args.no_rescore)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        for row in report["results"]:
            detail = row.get("job_id") or row.get("reason") or ""
            print(f"  {row['status']:<10} {str(detail):<40} {row['url']}")
        print(f"stored={report['stored']} duplicate={report['duplicate']} "
              f"rejected={report['rejected']} rescored={report['rescored']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Discover fresh jobs with boolean searches "
                    "(see docs/JOBSEARCH.md).")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("plan",
                       help="boolean queries and URLs to open in the browser")
    p.add_argument("--platform", choices=list(search.PLATFORMS))
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_plan)

    s = sub.add_parser("store",
                       help="store what the browser found on the job boards")
    s.add_argument("--from-json", help="found.json: a list of found postings")
    s.add_argument("--url")
    s.add_argument("--title")
    s.add_argument("--company")
    s.add_argument("--location")
    s.add_argument("--posted",
                   help="ISO date/datetime or a label like '3 hours ago'")
    s.add_argument("--description-file")
    s.add_argument("--force", action="store_true",
                   help="store even outside the freshness window")
    s.add_argument("--no-rescore", action="store_true",
                   help="do not trigger a rescore after storing")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_store)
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
