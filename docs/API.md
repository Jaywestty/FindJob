# API reference

JobTool's FastAPI app is the only component that reads or writes the
database. The web app, the daily job and any client you build all use this
API.

- **Base URL:** `http://127.0.0.1:8000/api`. Every path below is under
  `/api`; `/` serves the web app.
- **Auth:** none. The API is for localhost only and must never be exposed
  beyond it.
- **CORS:** any `http://localhost:<port>` or `http://127.0.0.1:<port>`
  origin, and nothing else.
- **Schema:** `GET /openapi.json`; interactive docs at `/docs`. Generate
  client types from the schema rather than writing them by hand (the web app
  uses `openapi-typescript`; `npm run gen:api` in `frontend/`).

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/jobs` | List and search jobs (best match first by default) |
| `GET` | `/jobs/{id}` | One job, including the full `description` |
| `PATCH` | `/jobs/{id}` | Update application tracking |
| `GET` | `/filter-options` | Distinct `sources`, valid `regions` and `interview_statuses` |
| `GET` | `/health` | Row counts, last fetch and background-task states (with progress while a fetch runs) |
| `GET` | `/stats/summary` | Dashboard data: funnel, timeline, score distribution, rates |
| `POST` | `/ingest` | Fetch new jobs, score the unscored ones and clear postings no longer listed, in the background |
| `POST` | `/rescore?only_unscored=` | Re-score jobs in the background |
| `GET` | `/profile` | `{configured, proposal, options}`; `configured: false` means onboarding is needed |
| `POST` | `/profile/cv` | Analyse an uploaded CV and return a proposal to review; nothing is saved |
| `PUT` | `/profile?rescore=true` | Save a reviewed proposal; optionally re-rank every job in the background |
| `GET` | `/settings` | Telegram token state (masked) and retention days |
| `PUT` | `/settings` | Update the Telegram credentials and/or retention days |
| `POST` | `/applications` | Plan an application-agent run for a job |
| `POST` | `/jobs` | Store one job from a direct link (idempotent on the URL), for `/apply` |
| `GET` | `/applications` | List runs, newest first |
| `GET` | `/applications/{id}` | One run with its steps and event log |
| `POST` | `/applications/{id}/advance` | Execute and validate the next step; resume a handoff with a decision |
| `POST` | `/applications/{id}/cancel` | Cancel a run |

## Jobs

### `GET /jobs`

Query parameters, all optional:

| Parameter | Meaning |
| --- | --- |
| `min_score` | Minimum match percentage, 0–100 |
| `source`, `region` | Repeatable for multi-select: `?source=lever:acme&source=remoteok` |
| `applied` | `true` / `false` |
| `include_hidden` | `true` also returns jobs marked "not interested" (they are hidden by default) |
| `date_from`, `date_to` | `YYYY-MM-DD`, compared to the posting's calendar day. Jobs with no known posting date are excluded when either is set |
| `q` | Up to 200 characters. Every word must appear in the title, company or description |
| `sort` | `match` (default), `posted` (newest first by posting time; jobs with no posting date last) or `added` (most recently fetched first). The web app defaults to `posted` |
| `limit`, `offset` | Paging; `limit` 1–2000, default 100 |

```json
{
  "total": 412, "limit": 100, "offset": 0,
  "jobs": [
    {
      "id": 107,
      "title": "Backend Engineer",
      "company": "Stripe",
      "location": "Remote",
      "region": "global",
      "remote_scope": "worldwide",
      "url": "https://boards.greenhouse.io/stripe/jobs/4001",
      "posted_date": "2026-11-01T08:00:00+00:00",
      "source": "greenhouse:stripe",
      "is_remote": true,
      "salary_min": null,
      "salary_max": null,
      "match_percentage": 86.3,
      "applied": false,
      "applied_date": null,
      "interview_status": null,
      "notes": null,
      "not_interested": false
    }
  ]
}
```

- `id` is a stable `INTEGER PRIMARY KEY AUTOINCREMENT`. It is never reused
  after purges, so it is safe in links and bookmarks.
- `region` is derived from your configured locations plus `global` and
  `other`; `GET /filter-options` returns the valid values.
- `remote_scope` is `worldwide`, `restricted`, `unknown` or `null` (not a
  remote posting).
- `match_percentage` is `null` until scored. `salary_min` / `salary_max`
  are often `null`. `posted_date` is ISO-8601 UTC, or `null` when the source
  gave no usable date.

### `PATCH /jobs/{id}`

Send only the fields you change:

```json
{ "applied": true, "interview_status": "interview_scheduled", "notes": "Referred by Ada" }
```

- `not_interested: true` hides the job from `GET /jobs` (see `include_hidden`)
  and from the hunt queue; `false` brings it back.

- `applied_date` is set by the server when `applied` becomes `true`; never
  send it.
- `interview_status` is one of `pending`, `no_response`, `rejected`,
  `interview_scheduled`, `interview_completed`, `offer`, or `null` to clear.
- Returns the updated job, including `description`.

## Background tasks

`POST /ingest` and `POST /rescore` return `202` straight away and run in the
background; a second request while one is running gets `409`. Poll
`GET /health` to follow them:

```json
{
  "status": "ok",
  "rows": 412,
  "scored_rows": 410,
  "last_ingested": "2026-12-03 09:15:02",
  "tasks": {
    "ingest": {
      "state": "running",
      "started": 1796308484.2,
      "progress": { "done": 9, "total": 24, "step": "greenhouse:stripe" }
    },
    "rescore": { "state": "idle" }
  }
}
```

- `state` is `idle`, `running`, `done` or `error`; `detail` explains the
  outcome (`"scored 37 new jobs, cleared 12 no longer listed"`, or the
  error).
- On startup the API scores any jobs an interrupted run left unscored,
  shown as a `rescore` task.
- `progress` is present while a fetch runs: `done` of `total` steps, and the
  step now running. A step is a source key (`linkedin`,
  `greenhouse:stripe`, `jobspy:<search term> @ <location>`) or one of
  `ats-check`, `save` and `score`.

## Dashboard

### `GET /stats/summary`

```json
{
  "funnel": { "total_fetched": 5200, "total_kept": 412, "applied_count": 38,
               "interview_count": 5, "offer_count": 1 },
  "interview_breakdown": { "not_applied": 374, "no_status": 3, "rejected": 10, "no_response": 22, "pending": 3 },
  "applications_timeline": [{ "date": "2026-10-04", "count": 2 }],
  "score_distribution": [{ "bin": "80-89", "count": 14 }],
  "response_rate": 42.1,
  "interview_rate": 13.2,
  "days_since_last_application": 2
}
```

- `interview_count` counts `interview_scheduled`, `interview_completed` and
  `offer`. `response_rate` is the share of applications that heard back at
  all (those plus `rejected`); `interview_rate` is interview count ÷
  applications.
- `total_fetched` adds up every run, including duplicates across runs, so
  fetched → kept is a direction, not an exact conversion rate.
- `applications_timeline` covers the last 30 days; `score_distribution` has
  ten bins, `0-9` to `90-100`.

## Profile (onboarding)

1. `GET /profile`. If `configured` is `false`, start onboarding.
2. `POST /profile/cv` as `multipart/form-data`: `file` (PDF, DOCX, TXT or
   MD, up to 10 MB), optional `location` (`"City, Country"`) and repeatable
   `target_locations`. Returns `{proposal, problems, detected, options}`:
   the draft profile, anything missing, what was found in the CV (role
   families and skills with counts, a location guess) and the valid choices.
   Nothing is saved.
3. `PUT /profile` with the reviewed proposal. This writes `profile.yaml` and
   `config.local.yaml`. With `rescore=true` (the default) every stored job is
   re-scored in the background.

## Application agent

A run is a Plan → Execute → Validate workflow over one job. The full
design is in [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md).

1. `POST /applications` with `{"job_id": 107}`. The job is snapshotted,
   the route (`ats`, `email` or `portal`) is detected and the ordered steps
   are stored. `steps` may override the route template (for example
   `{"job_id": 107, "steps": ["fetch_jd"]}`). Nothing runs yet.
2. `POST /applications/{id}/advance` runs **one** step and validates it.
3. If a step needs you, the run becomes `waiting_for_user` and the step
   carries a `handoff`. Advance again with `{"decision": "approved"}` to
   resume (or `"rejected"` to cancel).

```json
{
  "id": 1, "job_id": 107, "job_title": "Backend Engineer",
  "job_company": "Stripe", "route": "ats", "status": "waiting_for_user",
  "current_step": "await_plan_review",
  "created_at": "2026-12-14 10:00:00", "updated_at": "2026-12-14 10:00:02",
  "finished_at": null,
  "steps": [
    { "id": 1, "name": "fetch_jd", "position": 0, "status": "done",
      "detail": "captured 4200 characters of the job description",
      "handoff": null, "started_at": "2026-12-14 10:00:01",
      "finished_at": "2026-12-14 10:00:01" },
    { "id": 2, "name": "await_plan_review", "position": 1,
      "status": "waiting_for_user", "detail": "Waiting for you to review...",
      "handoff": { "kind": "review_plan", "message": "Review the job description...", "url": "https://..." },
      "started_at": "2026-12-14 10:00:02", "finished_at": null }
  ],
  "events": [
    { "id": 1, "step_id": null, "event": "run_created", "detail": "route=ats, steps=['fetch_jd', 'await_plan_review']", "created_at": "2026-12-14 10:00:00" }
  ]
}
```

- Run statuses: `planned`, `running`, `waiting_for_user`, `completed`,
  `failed`, `cancelled`. Step statuses: `pending`, `running`, `done`,
  `failed`, `waiting_for_user`, `skipped`.
- A run is only `completed` when every step passed its own validation.
- `GET /applications` accepts `status`, `job_id`, `limit` (1–500) and
  `offset`.
- Artifacts for a run (in Phase 1, `jd.md`) are written to
  `applications/run-<id>/` next to the database.

## Status codes

| Code | Meaning |
| --- | --- |
| `202` | Background task accepted; follow it with `GET /health` |
| `404` | No job or application run with that `id` |
| `409` | That background task is already running; or the run is waiting for you (resume with a decision); or it is already finished |
| `413` | CV upload over 10 MB |
| `422` | Validation error: bad `interview_status` or date, unreadable CV, incomplete profile. `detail` says what's wrong |
