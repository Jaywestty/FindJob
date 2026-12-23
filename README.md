# JobTool

**Give it your CV. It finds the jobs worth applying to.**

JobTool is a local-first job search engine. It reads your CV, searches 20+
job boards for roles that fit you, throws away the ones you can't or won't
apply to, and ranks the rest by how well they match your experience, using
semantic embeddings rather than keyword counting. A web app lets you browse
the ranked list, track applications from first click to offer, and see how
your search is going.

Everything runs on your own machine: CV parsing, storage and matching are
local. A tailored CV or cover letter only leaves it when you approve sending
an application.

![The ranked jobs list](docs/screenshots/jobs.jpeg)

![The dashboard](docs/screenshots/dashboard.jpeg)

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## Why it exists

Job boards are noisy. A search for "backend engineer" returns senior roles
when you have three years' experience, "remote" jobs that only hire in one
country, postings that require German, and the same job listed five times.
Sorting that by hand every day is the real work of job hunting.

JobTool does that sorting for you, the same way every day, and shows you
only what's left, best match first.

## Features

- **Set up from your CV in two minutes.** Upload a PDF, Word or text CV.
  JobTool works out your role families, skills, years of experience, spoken
  languages and location, then shows you what it found to confirm or edit.
  No config files to write.
- **20+ job boards.** LinkedIn, Indeed and Glassdoor for each of your
  locations; company career boards on Greenhouse, Lever and Ashby;
  remote-job APIs (RemoteOK, Remotive, Himalayas, Jobicy, We Work Remotely,
  Working Nomads, Arbeitnow, Python.org, Hacker News "Who is hiring");
  country boards (Jobberman, MyJobMag and HotNigerianJobs for Nigeria,
  NordicTechJobs and EnglishJobs for Sweden), offered during onboarding for
  where you live.
- **Filters before anything is stored.** Postings are deduplicated and must
  pass a role filter, a seniority filter matched to your experience, a
  language gate (drops jobs requiring languages you don't speak) and a
  remote-eligibility check (worldwide vs. restricted to certain countries,
  judged from where *you* live).
- **Semantic ranking.** Each job description is embedded with
  `BAAI/bge-small-en-v1.5` and compared to your profile, then adjusted by
  transparent rules (title and skill boosts, experience and location
  penalties) into a 0–100 match score.
- **Application tracking.** Mark jobs as applied, move them across a
  Pending → Interview → Offer board by drag and drop, keep notes, and hide
  postings you're not interested in.
- **Dashboard.** Response and interview rates, your pipeline, how well
  jobs match you, and applications per day.
- **Freshest first.** New postings lead the list (sort by match with one
  click), and postings that are no longer listed are cleared out after
  every fetch - or all untracked postings older than a set window with
  `max_posted_age_days` - so the list stays current.
- **Live progress.** Fetching runs in the background with a real progress
  bar, the source being searched and an estimate of the time left.
- **Daily automation.** One command fetches, scores and sends a Telegram
  digest of the best new matches.
- **Agent-driven applications (optional).** `/apply` takes one job - by id,
  search phrase or direct link - through the full application workflow step
  by step; `/jobhunt` runs the loop
  unattended - queue matching jobs, tailor the CV per posting, fill the
  forms in your browser, review, submit and track - stopping only for what
  needs you: logins, 2FA, CAPTCHAs, and the Send click on email
  applications (the draft is opened in your mail app, ready to send).

## How it works

```
 Your CV ──► onboarding ──► profile.yaml + config.local.yaml (personal, gitignored)
                                   │
                                   ▼
 20+ boards ──► fetch ──► dedupe ──► role · seniority · language · remote gates
                                   │
                                   ▼
                         SQLite (jobs.db) ◄──── embeddings + rules ──► match %
                                   │
                                   ▼
                     FastAPI  (127.0.0.1:8000/api)  ◄── the only thing that touches the DB
                          │                  │
                          ▼                  ▼
                 React web app (/)     run_daily.py ──► Telegram digest
```

The API is the single contract between the data and every client: the web
app, the daily job, the agent workflow and anything you build. Its types are
generated straight from the API's OpenAPI schema, so the frontend can't
drift from the backend.

## Getting started

**You need:** [uv](https://docs.astral.sh/uv/getting-started/installation/)
and [Node.js 20+](https://nodejs.org/). uv installs the pinned Python 3.12
itself, so you don't need Python on your machine.

```bash
git clone https://github.com/Jaywestty/FindJob.git
cd FindJob

uv sync                                                       # Python dependencies
npm --prefix frontend ci && npm --prefix frontend run build   # build the web app (once)
uv run uvicorn api:app --host 127.0.0.1 --port 8000           # start JobTool
```

Open **http://127.0.0.1:8000** and:

1. Drop in your CV and say where you live (and anywhere you'd move to).
2. Check what JobTool found (job titles, skills, experience, languages)
   and fix anything that's off.
3. Press **Save and find jobs**. The first fetch takes a few minutes and
   the progress bar shows how far it has got. The embedding model
   downloads once, on the first run.

After that, **Fetch new jobs** searches again, scores the new postings
and clears out ones that are no longer listed. **Rescore** re-ranks
everything after you change your profile.

<details>
<summary><strong>Prefer the command line?</strong></summary>

```bash
uv run onboard.py path/to/cv.pdf --location "Lagos, Nigeria"
#   --target-location "Berlin, Germany"   places you'd move to (repeatable)
#   --years 4                             override detected experience
#   --roles "Backend Engineer, Data Engineer"
#   --no-remote   --yes                   skip remote jobs / don't ask before saving

uv run run_daily.py        # fetch → score → Telegram digest → purge stale rows
uv run score.py --rescore  # re-rank everything after editing your profile
uv run python jobhunt.py --help  # the automated hunt (queue, start, advance, compose, finish)
```

`onboard.py` shows what it found and asks before saving. Re-running it keeps
your previous files as `*.bak`.

</details>

### Daily automation (optional)

`uv run run_daily.py` fetches, scores only the new rows, sends a Telegram
digest of the run's best matches and clears out postings no fetch has seen
for `retention_days` (3 by default), or posted longer ago than
`max_posted_age_days` when set (off by default). Jobs you've applied to,
given a status or written notes on are never deleted. Schedule it with
cron or Windows Task Scheduler.

For the digest, set the bot token and chat id on the web app's
**Settings** page (it writes `.env` for you), or create a `.env` file
(gitignored) yourself and check it with `uv run setup_telegram.py`:

```env
TELEGRAM_BOT_TOKEN=123456:ABC-DEF...
TELEGRAM_CHAT_ID=123456789
```

Without it the daily run works the same; it just skips the message.

## Agent automation (optional)

The API also powers an agent workflow for the repetitive work between
"this job looks good" and "my application is out the door". It is plain
Markdown plus Agent Skills, so it is not tied to one agent; the
ready-made commands ship for [OpenCode](https://opencode.ai):

- `/apply <job id, search or link>` walks one application through Plan →
  Execute → Validate and stops at every human gate. A link you found
  anywhere (a tweet, a message) works even if no source has it: it is
  stored first, then applied to.
- `/jobhunt [cap]` is the autopilot: it brings the API and web UI up,
  fetches fresh jobs, queues the best matches and applies in parallel
  batches, with a reviewer subagent checking each application before
  submission.

`/apply` never submits on its own - it stops before the final submit and the
person does it. `/jobhunt` submits each application itself, but only after
its reviewer subagent passes it, and it still stops for logins, 2FA and
CAPTCHAs. Both commands require the review to come from a separate agent
spawned at review time - never the agent that prepared the application.

Email applications end the same way in both commands: the agent drafts the
mail the way the recruiter asked (recipient, CC, subject, attachments),
opens it in your mail app with `jobhunt.py compose <run>` (Outlook on
Windows, whatever handles `.eml` elsewhere) and hands it over - you check it
and click Send yourself. Nothing is recorded as applied until you confirm
it went out.

Every agent entry point follows the [Agent Skills](https://agentskills.io)
open standard: the canonical copies are in `.agents/skills/` (read by
OpenCode, Codex, Cursor, Gemini CLI, GitHub Copilot, ...) and mirrored in
`.claude/skills/` for Claude Code. That covers the `cv-builder` skill and
the `/jobhunt` and `/apply` commands, so a harness without OpenCode's
native commands still gets them as skills (`$jobhunt` in Codex,
`/jobhunt` in most others). `browse install` sets the browser tool up for
whichever harness you use.

### Install the skills from GitHub

The entry points are standard Agent Skills, so they install straight
from this repository with the [Skills CLI](https://skills.sh):

```bash
npx skills add Jaywestty/FindJob              # apply, cv-builder and jobhunt
npx skills add Jaywestty/FindJob --skill jobhunt
npx skills add Jaywestty/FindJob -g           # user-level: available in every folder
```

The workflow skills bootstrap themselves: on first use they find or
clone a JobTool checkout (`~/.jobtool/FindJob` by default), install the
dependencies and continue from there, so `/jobhunt` can be started from
any folder. `cv-builder` is self-contained and works anywhere.

The agent drives the browser through the browse tool and reads your
personal answers from `agent_defaults.yaml`. The CV is tailored only from
bullets in `base_cv.yaml`, so it cannot invent an employer or a date, and
each run keeps its artifacts under `applications/run-<id>/` (gitignored).

### First run

1. Clone the repo and install: `uv sync`, then
   `npm --prefix frontend ci && npm --prefix frontend run build`.
2. Start the API: `uv run uvicorn api:app --host 127.0.0.1 --port 8000`
   (the agent commands start it for you if it is not running).
3. Open http://127.0.0.1:8000, upload your CV and set your location as
   "City, Country" (e.g. "Lagos, Nigeria"). Review the roles, skills and
   years it found, fix anything that is off, and save - that writes
   `profile.yaml` and `config.local.yaml`.
4. Copy `agent_defaults.example.yaml` to `agent_defaults.yaml` and fill in
   your email, age, notice period, salary policy, eligibility answers and
   hunt limits. Put your master CV in `base_cv.yaml` (see
   `base_cv.example.yaml`).
5. Run `browse install` and add its extension to your browser. It drives
   your real browser profile, so your existing logins (Google, Indeed,
   ...) stay signed in.
6. In an agent session in the repo (OpenCode, Claude Code, ...), run
   `/jobhunt` or `/apply <job id, search or link>`. It queues matching jobs, tailors each
   CV, fills the forms and submits after a reviewer passes - stopping only
   for logins, 2FA, CAPTCHAs, and email drafts (opened in your mail app for
   you to press Send).

Personal files (`profile.yaml`, `config.local.yaml`,
`agent_defaults.yaml`, `base_cv.yaml`, `.env`, `jobs.db`, `applications/`)
are gitignored and created per machine: a clone contains only the code,
the examples and the skill. See **[docs/JOBHUNT.md](docs/JOBHUNT.md)** for
the walkthrough and **[docs/AGENT_WORKFLOW.md](docs/AGENT_WORKFLOW.md)**
for how the run engine works.

## Tech stack

| Layer | Choices |
| --- | --- |
| Backend | Python 3.12, FastAPI, Pydantic, SQLite, uv |
| Matching | fastembed (`bge-small-en-v1.5`, ONNX, CPU-only), NumPy |
| Ingestion | python-jobspy, requests, BeautifulSoup, robots.txt-aware crawler |
| CV reading | pypdf, python-docx |
| Frontend | React 19, TypeScript, Vite, React Router, TanStack Query, Tailwind CSS |
| Agent workflow | OpenCode commands + Agent Skills (`SKILL.md`), browse browser tool |
| API contract | OpenAPI → `openapi-typescript` generated types, `openapi-fetch` client |
| Testing | `unittest` (network-free), Vitest, Testing Library |
| CI | GitHub Actions: backend and frontend suites on every pull request |

## Engineering notes

A few decisions worth calling out:

- **Local-first and private by design.** One user, localhost only, no
  accounts, no cloud backend. The CV is read in memory and only a derived
  profile (contact details stripped) is saved. Job boards only ever see
  the search phrases and locations you approve.
- **One owner for the data.** The web app never opens SQLite directly:
  every screen goes through the API, which keeps validation, migrations and
  background tasks in one place. Batch scripts (`onboard.py`, `ingest.py`,
  `score.py`) share the same storage modules.
- **Typed end to end.** Pydantic response models define the OpenAPI
  schema; the frontend's types are generated from it (`npm run gen:api`),
  not written by hand.
- **Safe schema evolution.** The database migrates itself on startup.
  Older databases are rebuilt once, in a single transaction, onto stable
  `AUTOINCREMENT` ids, so links and bookmarks never point at the wrong job.
- **Polite crawling.** Crawled sources honour robots.txt and `Crawl-delay`,
  send an honest User-Agent and cap detail-page fetches per run. A failing
  source is logged and skipped and never stops the run.
- **Config over code.** Sources, filters, weights, location groups and
  retention live in YAML. Shared defaults (`config.yaml`) are committed;
  personal settings (`config.local.yaml`) are generated and deep-merged
  over them.
- **Fast, deterministic tests.** 293 Python tests and 30 frontend tests
  run in under a minute with no network access: filters, scoring rules, the
  API/DB contract and migrations, CV onboarding, fetch progress, the full
  application pipeline and the main UI flows. Both suites run in GitHub
  Actions on every pull request.

## Project structure

```
api.py                FastAPI app: REST API under /api, serves the web app at /
ingest.py             Fetch from every source, filter, store
score.py              Score or re-score jobs against your profile
run_daily.py          Daily pipeline: ingest → score → digest → purge
onboard.py            CV → personal profile and settings (CLI)
jobhunt.py            Automated hunt CLI: queue, start, advance, compose, finish, park
job_ingest/           Sources, config loading, DB, dedupe, filters, gates, crawler
job_match/            Embeddings, scoring rules, score storage
job_profile/          CV reading and analysis, proposal → settings files
job_agent/            Application agent: orchestrator, steps, CV tailoring,
                      cover letter, email, form packs
frontend/             React web app (see frontend/README.md)
tests/                Network-free Python tests
config.yaml           Shared defaults (sources, gates, crawler policy, retention)
profile.example.yaml  Annotated example of a generated profile
.opencode/commands/   /apply and /jobhunt for OpenCode
.agents/skills/       Agent Skills for every harness; .claude/ mirrors them
                      for Claude Code
.github/workflows/    CI: both test suites on every pull request
docs/                 API, configuration, agent workflow, CV tailoring, job
                      hunt and frontend docs
```

## Documentation

- **[API reference](docs/API.md)**: every endpoint, parameters, payloads and status codes.
- **[Configuration](docs/CONFIGURATION.md)**: every setting, the language and remote gates, and how scoring works.
- **[Job hunt autopilot](docs/JOBHUNT.md)**: the `/jobhunt` agent workflow, its setup and its safety rails.
- **[Agent workflow](docs/AGENT_WORKFLOW.md)**: the Plan → Execute → Validate run engine behind `/apply` and `/jobhunt`.
- **[CV tailoring](docs/CV_TAILORING.md)**: how a CV is aligned to a posting and checked for invented facts.
- **[Frontend design notes](docs/FRONTEND_PLAN.md)**: screens, data rules and decisions behind the web app.
- **[Contributing](CONTRIBUTING.md)**: development setup, conventions and how to add a job source.

Interactive API docs are served by the running app at
http://127.0.0.1:8000/docs.

## Development

```bash
# backend
uv run uvicorn api:app --reload --port 8000
uv run python -m unittest discover -s tests -v

# frontend (in another terminal)
cd frontend
npm ci
npm run dev        # http://localhost:5173, proxies /api to the backend
npm test
npm run gen:api    # regenerate API types after changing the API
```

## Roadmap

The roadmap is complete: continuous integration on every pull request,
"Not interested", the settings page, rescore progress, country-selected
regional job boards, and the screenshots above all shipped.

Ideas and pull requests are still welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Released under the [MIT License](LICENSE).

## Author

Built by **[Jaywestty](https://github.com/Jaywestty)**. Questions,
feedback or opportunities: open an issue or reach out through my GitHub
profile.
