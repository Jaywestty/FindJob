# Frontend plan — replacing the Streamlit board

This plan turns the README's "Frontend / mobile developer guide" into a
build plan. The goal: someone clones the repo, uploads a CV, and gets a
proper web app over the local API, with no Python editing and no Streamlit.

## 1. Goals and constraints

- **Full parity with `board.py`** (jobs list + filters, detail, applied
  tracker, dashboard, run ingest / rescore), plus **CV onboarding**, which
  the Streamlit board never had.
- **Talk to the REST API only** (`http://127.0.0.1:8000`). Never read
  `jobs.db`.
- **Localhost, one user, no auth.** No accounts, no hosting, no telemetry.
- **Anyone can run it.** After one build step, the app is served by the API
  itself, so day-to-day use is one command.

## 2. Stack (recommendation)

| Concern | Choice | Why |
| --- | --- | --- |
| Framework | **React 19 + Vite + TypeScript** | SPA is enough (no SEO, no SSR, localhost); Vite is the simplest build and dev server. Next.js adds a Node server we don't need. |
| API types | **openapi-typescript + openapi-fetch** | Types generated from `/openapi.json`, so client and API can't drift; tiny runtime. |
| Server state | **TanStack Query** | Caching, refetch after mutations, and polling `/health` for background tasks. |
| Tables | **TanStack Table** | Sorting, column visibility, row selection for the jobs list. |
| UI kit | **Tailwind CSS + shadcn/ui** (Radix) | Accessible primitives (dialogs, selects, tabs); components are copied into the repo, not a black-box dependency. |
| Charts | **Recharts** | Enough for funnel, timeline, histogram, breakdown. |
| Routing | **React Router** | Few routes (below). |
| Tests | **Vitest + Testing Library**, **MSW** for API mocks, **Playwright** for 3–4 end-to-end flows against the real API | |

Mobile: the same SPA must be responsive (filters in a sheet/drawer on
narrow screens). A native app can come later on the same API.

## 3. Repo layout

```
frontend/
  package.json
  vite.config.ts          # dev proxy /api -> 127.0.0.1:8000 (optional; CORS is on)
  src/
    api/schema.d.ts       # generated: npm run gen:api
    api/client.ts         # openapi-fetch instance + query hooks
    routes/               # one folder per screen (below)
    components/           # shared UI (MatchBadge, ScopeTag, StatusSelect, TaskStatus...)
    lib/format.ts         # defensive date/salary formatting
  e2e/                    # Playwright
```

Scripts: `dev`, `build`, `test`, `e2e`, and `gen:api`
(`openapi-typescript http://127.0.0.1:8000/openapi.json -o src/api/schema.d.ts`).
Commit the generated schema, and regenerate it in the same PR as any API change.

## 4. Screens

### 4.0 App shell
- Top bar: app name, a **task status pill** (idle / ingesting… / rescoring… /
  error, from `GET /health`), and **Run ingestion** and **Rescore** buttons.
- Nav: **Jobs**, **Applied**, **Dashboard**, **Profile**.
- On load, call `GET /profile`. If `configured: false`, **send the person to
  Onboarding**. Every other route is gated until a profile exists.

### 4.1 Onboarding (new — the "just give it your CV" flow)
A 3-step wizard:

1. **Upload**: drag-and-drop a PDF, DOCX, TXT or MD file, plus a "Where do you
   live?" field (prefilled from `detected.location_guess` after upload) and
   optional "Places you'd move to". Calls
   `POST /profile/cv` (multipart: `file`, `location`, `target_locations[]`).
   Show the API's `422` messages verbatim (e.g. scanned PDF has no text).
2. **Review**: an editable form of the returned `proposal`:
   - home / target locations, open-to-remote toggle
   - years of experience (number; explain it drives the seniority filter)
   - role families: checkboxes from `options.role_families` (with the
     example titles each implies); ranked `detected.role_families` shown as hints
   - target roles, search terms, boost keywords: tag inputs; offer
     `detected.skills` as one-click chips
   - languages spoken at B2+: checkboxes from `options.gate_languages`
   - profile text: collapsible textarea ("what we compare jobs against")
   - show `problems` inline; Save stays disabled until none are left
3. **Save**: `PUT /profile` (default `rescore=true`), then offer
   **"Fetch jobs now"** → `POST /ingest`, and watch progress through `/health`.
   First ingest can take minutes, so show the status pill and let them leave
   the page.

The **Profile** screen reuses step 2 to edit the saved profile
(`GET /profile` → form → `PUT /profile`), plus "Replace from a new CV".

### 4.2 Jobs (default route)
- Filters (URL query string, so views can be bookmarked or shared): min match %
  (slider), sources (multi), regions (multi), posted date range,
  applied / not applied / all, page size. Options come from `GET /filter-options`.
  Repeat params for multi-select: `?source=a&source=b`.
- Table/cards: title, company, **match % badge** (colour by band), location,
  **remote-scope tag** (worldwide / restricted / —), source, posted date,
  "Applied" toggle, external link to `url`.
- Pagination with `limit`/`offset`; `total` drives the page count.
- Click a row to open the **detail drawer**.

### 4.3 Job detail (drawer, also `/jobs/:id`)
- `GET /jobs/{id}`: full description. Render as sanitized text/HTML; some
  sources send HTML, so sanitize with DOMPurify, never `dangerouslySetInnerHTML` raw.
- Tracking panel: Applied toggle, interview status select (the six values from
  `/filter-options`), notes textarea (save on blur). All via `PATCH /jobs/{id}`;
  never send `applied_date`.

### 4.4 Applied tracker
- `GET /jobs?applied=true&limit=…`, as a **kanban by `interview_status`**
  (no status / pending / no_response / rejected / interview_scheduled /
  interview_completed / offer) plus a table view.
- Drag between columns → `PATCH interview_status`. Notes inline.

### 4.5 Dashboard (`GET /stats/summary`)
- KPI tiles: applied, **response rate** (heard back, incl. rejections),
  **interview rate**, offers, days since last application.
- Funnel: fetched → kept → applied → interview → offer. Label "fetched" as
  directional: it counts duplicates across runs.
- Applications per day (last 30 days), status breakdown, match-score
  histogram.

## 5. Data & behaviour rules

- **Background tasks**: `POST /ingest` / `/rescore` return `202`; a `409`
  means one is already running, so show "already running" rather than an
  error. Poll `GET /health` every 2 s only while a task is `running`, then
  invalidate the `jobs`, `stats` and `filter-options` queries when it finishes.
- **Defensive rendering**: `posted_date`, `salary_*`, `match_percentage`,
  `remote_scope` can be null. Show "—", never "Invalid Date".
- **Ids** are stable (`AUTOINCREMENT`), so deep links like `/jobs/123` are safe.
- **Errors**: `404` unknown job; `409` task running; `413` CV over 10 MB;
  `422` validation (show the `detail` text).
- **Optimistic updates** for applied/status/notes, with rollback on error.

## 6. Running it

- **Dev**: `uv run uvicorn api:app --reload --port 8000` and
  `npm --prefix frontend run dev` (CORS already allows any `localhost` port).
- **Everyday use (the goal for non-developers)**: add a small backend
  change so `api.py` serves `frontend/dist` as static files at `/` when it
  exists (API routes move under `/api`, or the SPA mounts last so API
  paths still win). Then:
  ```
  npm --prefix frontend ci && npm --prefix frontend run build   # once
  uv run uvicorn api:app --port 8000                              # every day
  ```
  and open `http://127.0.0.1:8000`. Decide `/api` prefix vs. mount order in
  milestone 1; prefixing is cleaner but changes every client URL, so do it
  before the frontend exists, not after.

## 7. Milestones

| # | Deliverable | Done when |
| --- | --- | --- |
| M1 | Scaffold, generated client, app shell, task pill + actions, static serving decision | `npm run build` output served by the API; ingest/rescore buttons work with live status |
| M2 | Onboarding wizard + Profile screen | Fresh clone + CV upload → saved profile → first ingest, without touching YAML |
| M3 | Jobs list + filters + detail drawer + tracking | Everything in README's parity checklist for list/detail/tracker |
| M4 | Applied kanban + Dashboard | Charts match `/stats/summary`; drag updates status |
| M5 | Tests + polish + docs | Vitest/MSW unit tests, Playwright: onboarding, filter, apply, run-ingest; README quickstart updated; responsive check at 375 px |
| M6 | Retire Streamlit | `board.py`, `.streamlit/`, and the `streamlit`/`plotly` dependencies removed in one PR |

## 8. Small backend additions to schedule alongside

These aren't blockers. Each is a small, separate PR:

1. **Static serving + `/api` prefix** (M1, above).
2. **Text search** on `/jobs` (`q=` across title/company/description) and a
   **`sort=`** param (match, posted_date, created_at).
3. **`GET /profile/cv` is intentionally absent.** The CV is never stored; only
   the derived profile is. Keep it that way (privacy).
4. Optional: `PATCH /settings` for Telegram + retention so `.env` editing
   isn't required. Credentials would then live in a local, gitignored file.

## 9. Open questions

- Card list or dense table as the default Jobs view on desktop? Suggest a
  table on desktop and cards on mobile.
- Should "not interested" (hide a job) exist? It needs a new column and a
  PATCH field. Cheap, and very useful for triage.
