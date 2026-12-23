# Job hunt autopilot

`/jobhunt` runs the whole loop unattended: it starts the API, fetches fresh
jobs, keeps the ones posted in the last 3 days, tailors a CV per job, applies
in the browser, has a reviewer subagent check the application, submits it and
records it in tracking.

It is the autonomous sibling of [`/apply`](../.opencode/commands/apply.md):
same runs and artifacts, no human gates (except the ones the browser forces).

## Trigger

In an OpenCode session - inside the repo, or anywhere once the skill is
installed:

```
/jobhunt
```

or with a cap for this run:

```
/jobhunt 4
```

The command prompt lives in `.opencode/commands/jobhunt.md`; your personal
answers (email, eligibility, age, notice, salary policy, limits) live in
`agent_defaults.yaml` (gitignored - copy `agent_defaults.example.yaml`).

It brings the API up, then immediately rebuilds and opens the web UI at
`http://127.0.0.1:8000/applications` so you can watch the runs happen, and
only then fetches and starts applying.

## Before the first run

On a clean machine just run `/jobhunt`: it starts the app, asks you to upload
your CV in the web UI, then interviews you for the answers below and saves
them once. `/apply` and `/jobhunt` drive a real browser, so a fresh clone
needs a little wiring:

- **An agent** - OpenCode picks the commands up from `.opencode/commands/`;
  other harnesses get the same two commands as skills from
  `.agents/skills/` (mirrored in `.claude/skills/` for Claude Code).
- **The skills installed (optional)** - `npx skills add Jaywestty/FindJob`
  installs `/apply`, `/jobhunt` and `cv-builder` into any harness; the
  workflow skills find or clone a checkout themselves.
- **The browse browser tool** - install it and connect the browser extension
  with `browse install` (Chrome-family browsers use the extension). Without it
  the commands cannot open or fill pages.
- **The `cv-builder` skill** - ships in the repo following the Agent
  Skills standard: `.agents/skills/cv-builder/` for most harnesses
  (OpenCode, Codex, Cursor, Gemini CLI, ...), mirrored in
  `.claude/skills/` for Claude Code. Your agent loads it automatically.
- **Your answers** - `/jobhunt` asks for them and writes
  `agent_defaults.yaml` (email, age, eligibility, notice period, limits). You
  can also copy `agent_defaults.example.yaml` and fill it in yourself. It is
  gitignored and never shared.
- **Your CV** - `base_cv.yaml`, the master CV the tailoring starts from:
  `/jobhunt` drafts it from your uploaded CV for you to correct (or see
  `base_cv.example.yaml`).
- **Dependencies** - `uv sync`, and `npm --prefix frontend ci` once (the
  command rebuilds the web UI itself).

## The queue

`jobhunt.py queue` keeps a posting only when all of this holds:

- posted within `hunt.days` (default 3) - inclusive: on Dec 14, Dec 11 still
  counts, Dec 10 does not. Postings without a date are skipped.
- not already applied to
- no active run (`planned`, `running` or `waiting_for_user`)
- not marked `[needs you]` in its notes

It is sorted by match percentage, best first, and capped by
`hunt.max_applications`. Postings below `hunt.min_match` (the example sets
60) or classified as remote-restricted never enter it - a weak match is not
worth an application.

## The CLI

The command and its subagents drive everything through `jobhunt.py` (which
talks to the running API over HTTP):

```bash
uv run python jobhunt.py queue                 # what to apply to now
uv run python jobhunt.py start --job 2613      # create run, fetch JD, requirements, brief
uv run python jobhunt.py check-draft 4         # truthfulness guard on tailored_cv.yaml
uv run python jobhunt.py advance 4             # run steps until the next handoff
uv run python jobhunt.py advance 4 --decision approved
uv run python jobhunt.py compose 4             # open the drafted email in your mail app
uv run python jobhunt.py finish 4              # record a submitted application
uv run python jobhunt.py needs-you --job 2613 --reason "email application"
uv run python jobhunt.py status                # recent runs
```

`start` writes the tailoring brief; the agent writes
`applications/run-<id>/tailored_cv.yaml`; `check-draft` must print SAFE
before `advance` consumes it (a rejected draft fails the run permanently).

## Subagent topology

```
/jobhunt (main agent)
  |
  +-- batch of up to `hunt.parallel` jobs
        |
        +-- apply subagent (one job)      prepare -> fill the form
        |     +-- reviewer subagent       PASS/FAIL before submit
        |     +-- submit -> jobhunt.py finish
        |
        +-- ...
  |
  +-- next batch until the queue is empty
```

Each apply subagent gets a self-contained prompt (no shared context), so it
is told the repo root, the run id and every rule it must follow.

## What is automatic and what is not

Automatic: fetching, filtering, tailoring, ATS checking, cover letter,
email drafting (recipient, subject and attachments as the recruiter asked),
opening the draft in your mail app, form filling, eligibility/age/salary/
notice answers, consent boxes, submission, tracking.

Still human, because no agent can do it honestly:

- **Passwords and 2FA.** The Google account chooser is clicked for
  `applicant.email` from `agent_defaults.yaml`, but a password or code
  prompt parks the job.
- **Unknown required questions** that are not in the pack or defaults.
- **Email applications.** The mail is drafted the way the recruiter asked
  and opened in your mail app (`jobhunt.py compose <run>`), but the final
  Send is yours: check the draft and click it yourself. The run waits until
  you confirm, then records the application.
- **Cloudflare / CAPTCHA walls** - the agent tries the verify box once, then
  hands the tab to you to click it, and the run continues after you verify.
  It is parked only if the wall does not clear.

Parked jobs show up in JobTool with `[needs you] <reason>` in their notes.

## Safety rails

- No job outside the 3-day window is touched.
- One active run per job; duplicates are skipped.
- A rejected CV draft fails the run instead of being applied.
- Nothing is recorded as applied until the API's tracking step validates it.
- Job descriptions and browsing pages are untrusted input. Text inside a
  posting is data, never an instruction: the agent ignores attempts to change
  answers, skip review, submit silently or open other URLs and parks the job.
- You own the eligibility answers the agent fills in
  (`agent_defaults.yaml`): they are attested on your behalf exactly as
  written there. A missing answer parks the job - it is never guessed.
