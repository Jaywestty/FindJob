# Agent workflow: from ranked jobs to prepared applications

JobTool already finds and ranks jobs. This workflow closes the next gap:
the repetitive work between "this job looks good" and "my application is
out the door" - reading the posting, aligning the CV, filling the same
fields again, and remembering what was sent where.

The agent is **assisted, not autonomous**. It does the preparation and the
mechanical parts; the person keeps every decision that carries risk or
identity: logging in, approving the tailored CV, sending the email and
submitting the form.

## Status

| Phase | Scope | State |
| --- | --- | --- |
| 1 | PEV engine, run ledger, API endpoints, built-in `fetch_jd` + `await_plan_review` | done (`feature/agent-workflow-phase-1`) |
| 2 | CV tailoring from a structured base CV, ATS checks, cover letter | **this branch** |
| 3 | Email route: draft with CV attached, person sends | next |
| 4 | Browser form route (ATS first), login/CAPTCHA handoff | planned |
| 5 | OpenCode command wrapper, web UI, demo and docs | planned |

## Principles

- **Human in the loop by design.** The agent never submits an application.
  Submit, send, login and CAPTCHA are handoffs - the run parks and waits.
- **Never fabricate.** Tailoring may select, reorder and rewrite from the
  candidate's real material, never invent employers, dates or skills. The
  validator checks this, it is not left to the prompt.
- **Resumable.** Every run is persisted. A handoff can wait days and the
  run continues from the same step with its scratch data intact.
- **Local-first.** Runs, CVs, drafts and screenshots stay on the machine.
  No credentials are ever stored; the browser session stays the user's.
- **Validated, not assumed.** A step is done only when its own check
  passes. The ledger records both the attempt and the verdict.

## The loop

Every step is one PEV cycle, and the run is a sequence of them:

```
plan      snapshot the job, detect the route, store ordered steps
  |
execute   run exactly one step ----------------------+
  |                                                 |
  +-- waiting (handoff) -> run parks ---------------+--> person acts
  |                                                 |    -> advance(decision)
  +-- failed  -> run stops                         |
  |                                                 |
validate  step.check() passes?                      |
  |                                                 |
  +-- no  -> run stops, detail recorded             |
  +-- yes -> persist done, next step ---------------+
             |
        no steps left -> run completed
```

`advance` runs **one step per call**. HTTP requests never block on long
work, the caller stays in control, and a crash mid-run loses at most one
step. The run status machine:

```
planned -> running -> waiting_for_user -> running -> completed
                 \-> failed            \-> cancelled
```

## Routes

The application route decides which steps a run gets. It is detected from
the posting's URL/source first (an ATS link is an ATS link), then from the
description (an address plus "send/email"), otherwise it is a portal.

| Route | How applications happen | Pipeline |
| --- | --- | --- |
| `ats` | Greenhouse, Lever, Ashby, Workable, ... | fetch JD, requirements, tailor CV, ATS check, cover letter, review. Phase 4 adds form fill + submit handoff |
| `email` | "Send your CV to ..." | the same pipeline. Phase 3 adds the email draft + attachment and send handoff |
| `portal` | LinkedIn, Indeed, company site, Workday | the same pipeline. Phase 4 adds login handoff + form fill |

Phase 2 plans `fetch_jd -> extract_requirements -> tailor_cv -> ats_check ->
write_cover_letter -> await_cv_review` for every route; route-specific
steps are appended in `ROUTE_STEPS` in `job_agent/orchestrator.py`. The CV
pipeline itself is documented in [CV_TAILORING.md](CV_TAILORING.md).

## Data model

Three tables in the same SQLite database, created on demand by
`job_agent/store.py` (the API remains the only DB owner):

- `application_runs` - one per attempt: `job_id`, `route`, `status`,
  `data_json` (job snapshot + step scratchpad), timestamps.
- `application_steps` - ordered plan: `name`, `position`, `status`,
  `detail`, `handoff_json`, timestamps.
- `application_events` - append-only audit trail: `run_created`,
  `step_started`, `step_done`, `step_failed`, `handoff`, `handoff_resolved`,
  `run_completed`, `run_cancelled`.

Per-run artifacts live in `applications/run-<id>/` next to the database
(gitignored): the JD snapshot, requirements, tailoring brief, tailored CV
(md/txt/docx), ATS report and cover letter from Phase 2; email drafts and
screenshots in later phases. See [CV_TAILORING.md](CV_TAILORING.md).

The job is **snapshotted into the run** when it is planned, so the daily
purge deleting the posting cannot break an in-flight application.

## API

All under `/api` (see [API.md](API.md)):

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/applications` | Plan a run for a job (`job_id`, optional explicit `steps`) |
| `GET` | `/applications` | List runs, filter by `status` / `job_id` |
| `GET` | `/applications/{id}` | One run with steps and event log |
| `POST` | `/applications/{id}/advance` | Run the next step; `{"decision": "approved"}` resumes a handoff |
| `POST` | `/applications/{id}/cancel` | Stop a run, skip open steps |

A waiting run answers `409` with the handoff (`kind`, `message`, `url`).

## Step contract

A step is any object with:

```python
name: str
execute(ctx: StepContext) -> StepResult   # done | waiting | failed
validate(ctx: StepContext, result) -> Validation
```

`StepContext` carries the job snapshot, the run's artifact folder and the
JSON scratchpad shared across steps and resumes. Steps are registered in a
`StepRegistry`; the orchestrator never imports them, so adding a capability
is one registration.

Validation is deliberately separate from execution: `execute` writes the
CV, `validate` re-reads it and checks it. Phase 2's ATS validator will
check, among other things, that every employer, title and date in the
tailored CV exists in the base CV, that the file is single-column text
(not tables or text boxes), and that the posting's must-have keywords are
covered.

## Testing

Network-free, like the rest of the repo:

- `tests/test_agent_orchestrator.py` - the PEV contract with fake steps:
  one step per advance, validation gates, handoffs, resume with preserved
  data, rejection, crash handling, event order, cancellation, and runs
  surviving a purged posting.
- `tests/test_agent_api.py` - the HTTP contract with a temp database and
  artifact folder: create/list/detail/advance/resume/cancel, error codes,
  and the `jd.md` artifact actually written.

## Open questions

- Should an in-progress run protect its job from the daily purge (today the
  snapshot makes the run survive, but the job row can still be deleted)?
- Do we want one active run per job, or many attempts?
- Should a failed run be resumable after you fix the base CV or the draft,
  or is creating a new run the intended retry?
