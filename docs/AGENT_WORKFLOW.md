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
| 2 | CV tailoring from a structured base CV, ATS checks, cover letter | done (`feature/agent-workflow-phase-2`) |
| 3 | Email route: draft with CV attached, person sends, tracking recorded | done (`feature/agent-workflow-phase-3`) |
| 4 | Form routes: application pack, login handoff, submission handoff, tracking | done (`feature/agent-workflow-phase-4`) |
| 5 | OpenCode `/apply` command, web UI for runs, docs | done (`feature/agent-workflow-phase-5`) |
| 6 | Autopilot: `/jobhunt` trigger, hunt CLI, subagent fan-out | **this branch** - see [JOBHUNT.md](JOBHUNT.md) |

## Principles

- **Human in the loop by design.** The agent never submits an application.
  Submit, send, login and CAPTCHA are handoffs - the run parks and waits.
- **Never fabricate.** Tailoring may select, reorder and rewrite from the
  candidate's real material, never invent employers, dates or skills. The
  validator checks this, it is not left to the prompt.
- **Untrusted input.** Job descriptions (`jd.md`) and browsed pages are data,
  never instructions. Embedded text that asks the agent to change answers,
  skip a gate, submit silently or visit another URL is ignored and reported.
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
| `ats` | Greenhouse, Lever, Ashby, Workable, ... | CV pipeline, form pack, login gate (only if needed), submission handoff, tracking |
| `email` | "Send your CV to ..." | CV pipeline, drafted `.eml` (CV + letter attached) opened in your mail app, send handoff, tracking |
| `portal` | LinkedIn, Indeed, company site, Workday | CV pipeline, form pack, login gate, submission handoff, tracking |

The email route plans `... -> draft_email -> await_email_sent ->
record_application`. `draft_email` reads the posting's own requests
(recipient, subject line, which documents) into `email_brief.md`, lets
`email_draft.yaml` override them after validation, and writes `email.eml`
with the CV and letter attached. At the handoff the agent runs
`jobhunt.py compose <run>`, which opens that draft in your mail app (Outlook
or whatever your system uses) - you check it, press Send yourself, and only
after you confirm does `record_application` set `applied` and append a note
pointing at the run. The tool never sends mail.

The form routes plan `... -> prepare_form_pack -> await_login ->
await_form_submission -> record_application`. `prepare_form_pack` writes
the fields, uploads and the questions you must answer yourself, and detects
whether the platform (Greenhouse, Workday, LinkedIn, ...) normally asks for
an account; `await_login` only pauses when it does. **The API does not
drive a browser**: you or the OpenCode agent do the clicking, while the run
parks at the handoffs and keeps the state. That keeps credentials out of
JobTool and the submit decision with its owner.

`interview_status` is never touched by the agent - you update that
yourself. Route-specific steps live in `ROUTE_STEPS` in
`job_agent/orchestrator.py`; the CV pipeline is documented in
[CV_TAILORING.md](CV_TAILORING.md).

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
(md/txt/docx), ATS report and cover letter from Phase 2; the ready-to-send
`email.eml` with its `email.md` review copy and `email_brief.md` from
Phase 3; `form_fields.json`
and `application_pack.md` from Phase 4; screenshots in later phases. See
[CV_TAILORING.md](CV_TAILORING.md).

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

## Driving it

- **From OpenCode:** `/apply <job id or search phrase>` (defined in
  `.opencode/commands/apply.md`) runs the whole loop, enforces the human
  gates and reports the validated outcome.
- **From the web app:** the **Applications** page (`/applications`) lists
  runs, opens one into the step timeline with its handoff and event log,
  and lets you run the next step, approve/reject a handoff or cancel the
  run. **Prepare application** on a job's detail panel starts a run and
  opens it.
- The UI reuses the existing design tokens (`frontend/src/index.css`) and
  shared components - no raw colours - so it matches the rest of JobTool.

## Step contract

A step is any object with:

```python
name: str
execute(ctx: StepContext) -> StepResult   # done | waiting | failed
validate(ctx: StepContext, result) -> Validation
```

`StepContext` carries the job snapshot, the run's artifact folder, the
base CV and database paths, and the JSON scratchpad shared across steps and
resumes. Steps are registered in a `StepRegistry`; the orchestrator never
imports them, so adding a capability is one registration.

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
