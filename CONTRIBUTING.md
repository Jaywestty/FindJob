# Contributing to JobTool

Thanks for your interest! Bug reports, ideas, new job sources and pull
requests are all welcome. This guide gets you from clone to pull request.

## Ways to help

- **Report a bug or suggest a feature**: open an issue using one of the
  templates. Include what you expected, what happened and the steps to
  reproduce it.
- **Add a job board** for your country or field (see below). It's the most
  useful contribution and needs no knowledge of the rest of the code.
- **Pick something from the [roadmap](README.md#roadmap)**. Comment on or
  open an issue first so work isn't duplicated.

## Development setup

You need Python 3.12, [uv](https://docs.astral.sh/uv/) and Node.js 20+.

```bash
git clone https://github.com/Jaywestty/FindJob.git
cd FindJob
uv sync
npm --prefix frontend ci

# terminal 1: API with auto-reload
uv run uvicorn api:app --reload --port 8000

# terminal 2: web app with hot reload at http://localhost:5173
npm --prefix frontend run dev
```

Set up with your own CV in the web app, or use any CV-like text file. Your
`profile.yaml`, `config.local.yaml`, `.env` and `jobs.db` are gitignored;
never commit them.

## Before opening a pull request

```bash
uv run python -m unittest discover -s tests -v   # backend tests
npm --prefix frontend test                        # frontend tests
npm --prefix frontend run build                   # type-check + build
npm --prefix frontend run lint
```

All of these must pass. Tests never touch the network: mock or patch
sources, and keep real-network checks as ad-hoc scripts outside `tests/`.

## Conventions

**Python**
- Python 3.12 only. Dependencies are managed by uv: `uv add <package>`,
  and commit the updated `uv.lock`.
- `from __future__ import annotations`, full type hints, and a module
  docstring explaining *why* the module exists.
- A failing source, network call or optional feature must be logged and
  skipped, never crash a run.
- Prefer a YAML setting in `config.yaml` over a hard-coded constant.

**API**
- The API is the only thing that touches the database. Add an endpoint
  rather than reading SQLite from anywhere else.
- Every endpoint has a Pydantic `response_model`. After changing the API,
  run `npm --prefix frontend run gen:api` (with the API running) and commit
  the regenerated `frontend/src/api/schema.d.ts` in the same pull request.
- Schema changes migrate automatically on startup: follow the
  `PRAGMA table_info` / `ALTER TABLE` pattern in `job_ingest/db.py`.

**Frontend**
- Server data goes through the hooks in `src/api/hooks.ts` (TanStack
  Query). Don't call `fetch` from components.
- Use the design tokens in `src/index.css` (Tailwind theme) rather than raw
  colours.
- Interactive elements need accessible names; tests find them by role and
  label.

**Scope**
- JobTool is single-user and localhost-only by design. Please don't add
  accounts, auth or remote hosting; open an issue first if you think it's
  needed.

## Adding a job source

1. Create `job_ingest/sources/<name>.py` with a
   `fetch_<name>_jobs(...) -> list[Job]` function returning the shared
   `Job` model from `job_ingest/models.py`.
2. If it crawls HTML pages, use `job_ingest/crawler.py`: it honours
   robots.txt and `Crawl-delay` and caps detail-page fetches per run. Prefer
   an official API or feed when one exists.
3. Register it in the `extra_fetchers` table in `ingest.py` and add an
   `extra_sources` entry in `config.yaml`.
4. If it's for one country, add it to `REGIONAL_SOURCES` in
   `job_profile/vocab.py` so onboarding turns it on for people who live
   there.
5. Add a network-free test that parses a saved sample response (see
   `tests/test_nordictechjobs.py`).
6. Add a display name to `SOURCE_LABELS` in `frontend/src/lib/format.ts`.

## Other common changes

- **New filter or scoring rule:** filters are in `job_ingest/filters.py`,
  gates in `job_ingest/language.py` and `job_ingest/remote_scope.py`,
  scoring rules in `job_match/rules.py`, all driven by YAML.
- **New role family, skill or country for onboarding:**
  `job_profile/vocab.py` (`ROLE_FAMILIES`, `SKILLS`, `COUNTRY_GROUPS`,
  `REGIONAL_SOURCES`).

## Pull requests

- Branch from `main`, one feature or fix per pull request.
- Describe the change in behaviour and any new settings, and include a
  screenshot for UI changes.
- Keep commits focused, with messages that say what changed and why.
