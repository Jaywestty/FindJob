---
name: jobsearch
description: Boolean job search across LinkedIn/X/Google within a 24-hour window, then auto-apply through the JobTool hunt. Use when the person wants fresh jobs discovered from the web in their own signed-in browser and applied to in one run.
---

Run the boolean job search, store what it finds and apply. Optional platforms or cap for this run come from the request.

Read `docs/JOBSEARCH.md` and `docs/JOBHUNT.md` before acting, and `agent_defaults.yaml` once it exists.

## 0. Locate the JobTool checkout

This skill can be invoked from any folder, but the workflow always runs in a JobTool checkout:

1. Find the checkout: use the current folder if it contains `jobsearch.py` and `api.py`; otherwise use `~/.jobtool/FindJob` (`%USERPROFILE%\.jobtool\FindJob` on Windows) if it exists; otherwise clone it: `git clone https://github.com/Jaywestty/FindJob.git ~/.jobtool/FindJob` (create the parent folder first). If the person gave another path or repository link, use that instead.
2. Run every command below from that folder - pass it as the shell's working directory, or `cd` into it once at the start. Never create project files in the folder the session was started from. All paths below are relative to it.
3. Dependencies, once per checkout: `uv sync`, and `npm --prefix frontend ci` (the commands rebuild the web UI themselves). If `uv` or Node.js 20+ is missing, stop and give the person the official install link - do not install toolchains without asking.
4. Personal files (`profile.yaml`, `config.local.yaml`, `agent_defaults.yaml`, `base_cv.yaml`, `.env`, `jobs.db`, `applications/`) live in that checkout and are gitignored, so `git pull` upgrades the code without touching them.

## 1. Bring everything up

1. Check the API: `GET http://127.0.0.1:8000/api/health`. If it fails, start `uv run uvicorn api:app --host 127.0.0.1 --port 8000` in the background and wait until health answers.
2. `npm --prefix frontend run build`, then open `http://127.0.0.1:8000` in the browser (browse tools, keep the tab open) so the person watches the boards fill up.
3. First run only: if the app or the personal files are not set up yet, follow the "First run" section of the `jobhunt` skill before going further.

## 2. Discover (boolean search in the browser)

1. `uv run python jobsearch.py plan --json` - it prints one entry per search: the boolean `query`, the `url`, the `location` (LinkedIn) and the `window_hours`.
2. Work through the entries **one at a time, in order** - finish one search (read, verify, collect) before opening the next - and open each `url` with the browse tools in the person's real browser (their logins):
   - **linkedin**: one entry per location - your home location first, then `jobsearch.locations` (e.g. European Union, Africa, APAC). Each URL already filters "Past 24 hours" and sorts by date. Read the result cards; for each posting that fits, open it and capture title, company, location, the posted label, the URL and a short description.
   - **x**: Latest results since yesterday. Scan for hiring posts; prefer the linked posting URL, and when there is none store the tweet itself with the tweet text as description (it lands on the portal/email route).
   - **x_home** (when planned): scroll the signed-in home timeline and treat hiring posts the same way.
   - **google** (when enabled): only follow results that are actual postings, and store the final posting URL, never a redirect.
3. Keep only postings whose label is minutes/hours ago (a "1 day ago" right at the boundary is fine). Skip reposts, staffing-agency spam, cards with no readable description, and anything older than the window. The same posting found in several regions is stored once - dedupe on the URL before writing `found.json`.
4. Cap at `jobsearch.max_found` from config (default 30). Write `applications/found.json` (gitignored):
   `[{"platform": "linkedin", "url": "...", "title": "...", "company": "...", "location": "...", "posted_date": "2026-12-23", "description": "..."}]`
   (`posted_date` is the ISO date when the card shows one, otherwise the label verbatim - `store` understands both.)

## 3. Store and rank

1. `uv run python jobsearch.py store --from-json applications/found.json` - it rejects anything outside the 24h window (or undated), is idempotent on the URL and triggers a rescore when it stored something.
2. Poll `GET /api/health` until `tasks.rescore.state` is not `running`.
3. If something stored is not a real job, park it: `uv run python jobhunt.py needs-you --job <id> --reason "not a real posting"`.

## 4. Auto-apply

Follow the "Apply in batches" section of the `jobhunt` skill exactly - same subagent prompt, same reviewer PASS gate, same submit/finish, same stops (login/2FA, CAPTCHA, missing answers park the job, email Send is handed to the person) - with the queue built on the 24h window:

`uv run python jobhunt.py queue --days 1 --limit <jobsearch.apply.cap from config, default 6>`

When `jobsearch.apply.easy_apply` is false, never click LinkedIn Easy Apply: if Easy Apply is the only route the posting offers, park the job with `needs-you --reason "easy apply disabled"` instead.

## 5. Report

Final table: platform, job id, company, run id, submitted (yes/no), email drafts handed over, and the parked reason. Never claim a submission without its confirmation page, and never claim an email was sent - you only open it for the person to send.
