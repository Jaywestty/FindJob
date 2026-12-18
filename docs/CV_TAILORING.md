# CV tailoring: one base CV, many honest applications

The agent prepares a CV per job: it reads the posting, keeps the strongest
of your real achievements, puts the job's language first and checks the
result the way an ATS would. It never invents experience - that is enforced
in code, not just asked for in a prompt.

Everything here is deterministic and local. The only LLM-shaped input is an
optional draft file you (or the OpenCode agent) write into the run folder;
the pipeline validates it against your base CV before using it.

## The pipeline

```
base_cv.yaml ──┐
               ├─► requirements.json ──► tailoring_brief.md ──► [tailored_cv.yaml]
job posting ───┘                                                   │
                                                                   ▼
                              tailored_cv.json ◄── truthfulness guard
                                     │
              ┌──────────────────────┼───────────────────────┐
              ▼                      ▼                       ▼
          <your name> CV.md / .txt   <your name> CV.docx   ats_report.json
                                                              │
                                                      <your name> Cover Letter.txt/.docx
```

Steps are registered in `job_agent/steps.py` and run in this order for
every route:

`fetch_jd` → `extract_requirements` → `tailor_cv` → `ats_check` →
`write_cover_letter` → `await_cv_review` (human gate)

## Your base CV

Copy `base_cv.example.yaml` to `base_cv.yaml` (gitignored) and replace the
facts. It is the single source of truth:

```yaml
contact: {name, email, phone, location, links}
headline: Backend Engineer
summary: One or two sentences.
experience:
  - title: Senior Backend Engineer
    company: Acme Analytics
    location: Remote
    start: "2023-01"
    end: present            # or "2024-06"
    bullets:
      - Rebuilt the ingestion pipeline in Python, cutting a 40 minute job to 6 minutes.
skills:
  - {group: Languages, items: [Python, SQL]}
education:
  - {school: Example University, degree: BSc Computer Science, start: "2016", end: "2020"}
projects:
  - {name: Open Ledger, bullets: [Built a double-entry accounting library in Python.]}
certifications: [AWS Certified Solutions Architect]
```

Required: `contact.name` and at least one experience entry with title,
company and a bullet. Bullets get stable ids (`exp0-b0`, `exp0-b1`, ...,
`proj0-b0`) that drafts refer to.

## The truthfulness guard

A draft may change *presentation*, never *facts*:

| Rule | What it catches |
| --- | --- |
| Roles, employers, dates, education come from the base CV | A draft cannot add a job or change a date: the renderer only knows base entries |
| A rewritten bullet's numbers must exist in its source bullet | "cut a 40 minute job to 6 minutes" cannot become "... to 2 minutes" |
| Mentioned skills must already exist in the base CV (skills section *or* bullets, aliases included) | "Rebuilt it in Spring Boot" when Spring Boot is nowhere in your CV |
| A rewrite must stay similar to its source (difflib ratio ≥ 0.5) | An unrelated claim pasted under a real bullet id |
| Summary/headline numbers and skills must exist in the base CV | "10 years of experience" invented in the summary |
| Every referenced role/bullet id must exist, belong together and appear once | Copy-paste mistakes and duplicated bullets |

A rejected draft stops the run with the violations listed in the step
detail. The final `await_cv_review` gate is still there: a person reads the
CV before it is used.

Limits, honestly: the guard cannot recognize a made-up *employer name*
typed into a free-text summary, and it does not judge writing quality. That
is what the human review gate is for.

## The optional LLM draft

`tailoring_brief.md` in the run folder contains the posting's requirements,
your bullet inventory with ids, the draft schema and the rules. An agent
(or you) writes `tailored_cv.yaml` from it:

```yaml
headline: Backend Engineer
summary: Two sentences with the same facts as your base CV.
experience:
  - role: exp0
    bullets:
      - source: exp0-b0
        text: Optional rewrite of exp0-b0, same facts.
skills_priority: [Python, FastAPI]
```

Re-run the run (`advance`) and the draft is validated and merged. Delete the
file to fall back to the deterministic result. `cover_letter.md` works the
same way for the letter.

## ATS check

`ats_report.json` records every check with its severity:

- **Errors** stop the run: no name/email, an experience entry without
  dates, over ~1200 words, a DOCX containing tables or images (checked by
  reopening the written file, not by trusting the renderer).
- **Warnings** are advice: missing phone/location/links, short bullets,
  clichés ("team player"), over 900 words, missing education section.
- **Keyword coverage** compares the posting's terms (with skill aliases,
  so "Postgres" counts for "PostgreSQL") against the CV text. A gap is a
  warning, not a failure: the honest fix is learning the skill, not
  keyword-stuffing.

The report also has a 0-100 score (`100 - 10·errors - 2·warnings`) for the
UI and for comparing drafts.

## Files written per run

In `applications/run-<id>/` (gitignored):

| File | Written by |
| --- | --- |
| `jd.md` | fetch_jd |
| `requirements.json` | extract_requirements |
| `tailoring_brief.md` | tailor_cv |
| `tailored_cv.yaml` | *optional, by the agent or you* |
| `tailored_cv.json`, `<your name> CV.md`, `.txt`, `.docx` | tailor_cv |
| `ats_report.json` | ats_check |
| `cover_letter.md` (optional), `<your name> Cover Letter.txt`, `.docx` | write_cover_letter |

PDF is intentionally not generated yet: the browser can print the DOCX/HTML
preview in a later phase without adding a converter dependency.

## Tests

`tests/test_cv_base.py`, `test_cv_requirements.py`, `test_cv_tailor.py`,
`test_cv_ats.py`, `test_cv_render.py` cover each module, and
`test_agent_cv_flow.py` runs a tracked job through the real registered
steps end to end. All network-free.
