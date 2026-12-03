#!/usr/bin/env python3
"""Set JobTool up for you from your CV — the only setup step.

  uv run onboard.py path/to/cv.pdf --location "Lagos, Nigeria"

Reads the CV locally (PDF, DOCX, TXT or MD; nothing leaves your machine),
works out your role families, skills, years of experience and languages,
shows the proposal, and on confirmation writes your personal (gitignored)
profile.yaml and config.local.yaml. Then run:

  uv run run_daily.py            # ingest -> score -> (Telegram) -> purge

Options:
  --location "City, Country"     where you live (asked if not given/found)
  --target-location "City, C"    a place you'd move to; repeatable
  --years N                      override the detected years of experience
  --roles "A, B"                 override the detected target roles
  --no-remote                    don't search global remote jobs
  --yes                          don't ask for confirmation
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from job_profile import (CVReadError, analyze_cv, is_onboarded, propose,
                         read_cv, save_proposal, validate_proposal)
from job_profile.vocab import ROLE_FAMILIES

BASE_DIR = Path(__file__).resolve().parent


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Create your JobTool profile from a CV.")
    p.add_argument("cv", help="Path to your CV (.pdf, .docx, .txt, .md)")
    p.add_argument("--location", help='Where you live, e.g. "Lagos, Nigeria"')
    p.add_argument("--target-location", action="append", default=[],
                   help="A place you would relocate to (repeatable)")
    p.add_argument("--years", type=float, help="Years of experience")
    p.add_argument("--roles", help="Comma-separated target roles")
    p.add_argument("--no-remote", action="store_true",
                   help="Do not search global remote jobs")
    p.add_argument("--yes", action="store_true", help="Skip confirmation")
    p.add_argument("--dir", default=str(BASE_DIR),
                   help="Where to write profile.yaml / config.local.yaml")
    return p.parse_args(argv)


def _ask(prompt: str) -> str:
    if not sys.stdin.isatty():
        return ""
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def describe(p: dict) -> str:
    fams = ", ".join(f"{f}" for f in p["role_families"]) or "(none found)"
    years = p["years_experience"]
    lines = [
        f"  Home location     {p['home_location'] or '(missing)'}",
        f"  Relocation        {', '.join(p['target_locations']) or 'no'}",
        f"  Remote jobs       {'yes' if p['open_to_remote'] else 'no'}",
        f"  Experience        {'unknown (assuming 2)' if years is None else f'{years} years'}",
        f"  Role families     {fams}",
        f"  Target roles      {', '.join(p['target_roles'])}",
        f"  Search terms      {', '.join(p['search_terms'])}",
        f"  Boost keywords    {', '.join(p['boost_keywords'])}",
        f"  Languages (B2+)   {', '.join(p['spoken_languages']) or 'English only'}",
        f"  Profile text      {len(p['profile_text'])} characters from your CV",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        text = read_cv(args.cv)
    except CVReadError as exc:
        print(f"Could not use that CV: {exc}", file=sys.stderr)
        return 2

    analysis = analyze_cv(text)
    proposal = propose(analysis, args.location, args.target_location)
    if args.years is not None:
        proposal["years_experience"] = args.years
    if args.roles:
        proposal["target_roles"] = [r.strip() for r in args.roles.split(",")
                                    if r.strip()]
        # Searching for the roles you named beats the generic family terms.
        proposal["search_terms"] = [r.lower() for r in
                                    proposal["target_roles"]][:4]
    proposal["open_to_remote"] = not args.no_remote

    if not proposal["home_location"]:
        proposal["home_location"] = _ask(
            'Where do you live? (e.g. "Lagos, Nigeria"): ')
    if not proposal["role_families"]:
        print("Could not tell which kind of roles your CV targets. Pass "
              "--roles, e.g. --roles \"Backend Engineer, Data Engineer\". "
              f"Known families: {', '.join(ROLE_FAMILIES)}", file=sys.stderr)

    print("\nProposed JobTool profile from your CV:\n")
    print(describe(proposal))
    problems = validate_proposal(proposal)
    if problems:
        print("\nCannot save yet:\n  - " + "\n  - ".join(problems),
              file=sys.stderr)
        return 2

    if not args.yes:
        note = (" This replaces your current profile (a .bak copy is kept)."
                if is_onboarded(args.dir) else "")
        answer = _ask(f"\nSave this?{note} [y/N]: ").lower()
        if answer not in ("y", "yes"):
            print("Not saved. Re-run with options to adjust, or --yes to "
                  "save without asking.")
            return 1

    paths = save_proposal(proposal, args.dir)
    print("\nSaved:")
    for name, path in paths.items():
        print(f"  {path}")
    print("\nNext:\n  uv run run_daily.py      # fetch, filter and score jobs"
          "\n  uv run score.py --rescore  # re-score existing jobs only")
    return 0


if __name__ == "__main__":
    sys.exit(main())
