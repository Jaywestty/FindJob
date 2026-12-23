# Job search: boolean discovery in your browser, then the hunt

`/jobsearch` closes the last gap before the hunt: instead of waiting for the
boards to list a job, it goes looking for fresh postings with boolean
searches in **your own signed-in browser**, stores what it finds on the
JobTool boards, and then hands them to the existing `/jobhunt` apply loop.

It is the discovery sibling of [`/jobhunt`](JOBHUNT.md): same application
engine, same reviewer gate, same handoffs - only the top of the funnel is
new.

## Trigger

In an OpenCode session (or any harness with the `jobsearch` skill):

```
/jobsearch
/jobsearch linkedin        # one platform this run
/jobsearch 4               # cap applications this run
```

The command prompt lives in `.opencode/commands/jobsearch.md`; the skill
mirror in `.agents/skills/jobsearch/` makes it available to harnesses
without OpenCode's native commands.

## The flow

```
profile.yaml roles ─┐
config jobsearch ───┴► jobsearch.py plan ─► per-platform boolean URLs
                                              │
                       your signed-in browser (browse tool)
                                              │
                    found.json ◄──────────────┘   (24h only)
                         │
             jobsearch.py store ─► POST /api/jobs ─► rescore
                         │
             jobhunt.py queue --days 1 ─► /jobhunt apply loop
                         │
             tailored CV ► reviewer PASS ► submit ► tracking
```

## The CLI

`jobsearch.py` is thin and deterministic, like `jobhunt.py`: it talks to the
API over HTTP, never reads the database and never opens a page. The
browser work stays with the agent, and `job_agent/search.py` holds the
logic so the command and its subagents cannot drift.

```bash
uv run python jobsearch.py plan                 # queries + URLs to open
uv run python jobsearch.py plan --platform linkedin --json
uv run python jobsearch.py store --from-json applications/found.json
uv run python jobsearch.py store --url https://... --title "Backend Engineer" \
    --company Acme --posted 2026-12-23 --description-file jd.txt
```

`plan` builds the boolean query per platform from `profile.yaml`
`target_roles` (falling back to the role families onboarding found) plus
`jobsearch.boolean`, and returns:

| Platform | URL |
| --- | --- |
| `linkedin` | `linkedin.com/jobs/search` with `f_TPR=r86400` (past 24 hours), sorted by date - **one search per location**: your home location first, then `jobsearch.locations` |
| `x` | `x.com/search` on the Latest tab with `since:` yesterday |
| `google` | `google.com/search` with `tbs=qdr:d` (past day) - off by default |
| `x_home` | `x.com/home`, the signed-in home timeline (optional sweep) |

LinkedIn geocodes the location text server-side, so the exact string
matters: `European Union` and `Africa` resolve as regions, `APAC` resolves
as-is, and `Asia Pacific` is narrowed to South Asia. Pick the strings that
match the market you want and check what LinkedIn shows above the results.
The agent works through the plan **one entry at a time, in order**, so a
run completes each region before opening the next.

`store` is the guard rail: a posting outside the 24-hour window, or one
with no readable posting date, is **rejected** rather than stored (use
`--force` to override). It accepts ISO dates/datetimes and the boards'
relative labels ("3 hours ago"). Stored postings go through the existing
`POST /api/jobs` (idempotent on the URL, source `manual`), and when
anything new was stored it triggers `POST /api/rescore` so the match
ranking - which the hunt queue sorts by - covers the new rows.

`found.json` entries are what the agent saw in the browser:

```json
[{"platform": "linkedin",
  "url": "https://www.linkedin.com/jobs/view/123",
  "title": "Backend Engineer", "company": "Acme",
  "location": "Remote", "posted_date": "2026-12-23",
  "description": "..."}]
```

## Configuration

In `config.yaml` (override in `config.local.yaml`; it is deep-merged):

```yaml
jobsearch:
  platforms: [linkedin, x]   # google is CAPTCHA-prone; add it if you want it
  x_home: false             # also sweep the signed-in home timeline
  locations: []             # extra LinkedIn regions after your home one,
                            # e.g. [European Union, Africa, APAC]
  window_hours: 24          # only postings this fresh are stored
  max_found: 30             # postings stored per search
  remote: false             # add LinkedIn's remote filter to the URL
  boolean:
    must_have: []           # e.g. [remote, lagos, nigeria]
    exclude: []             # e.g. [intern, "senior staff"]
  apply:
    auto_apply: true
    cap: 6                  # applications per /jobsearch run
    easy_apply: false       # skip LinkedIn Easy Apply (account risk)
```

The boolean string is rendered per platform: LinkedIn gets
`NOT (...)` exclusions, X and Google get `-term` per exclusion:

```
LinkedIn  ("Backend Engineer" OR "Python Developer") (remote OR Lagos) NOT (intern OR "senior staff")
X         ("Backend Engineer" OR "Python Developer") (remote OR Lagos) -intern -"senior staff" since:2026-12-22
```

## What is automatic and what is not

Automatic: boolean search in your browser, 24h filtering, storing, rescoring,
queueing, CV tailoring, ATS checks, cover letter, form filling, reviewer
check, submission and tracking - the same automation `/jobhunt` documents.

Still human, exactly as in `/jobhunt`: passwords and 2FA, CAPTCHAs, unknown
required questions, and the Send click on email applications.

## Safety rails

- Nothing outside the 24-hour window is stored without `--force`.
- Easy Apply is skipped by default (`easy_apply: false`): mass Easy Apply is
  the fastest way to get a LinkedIn account restricted.
- One active run per job; nothing is recorded as applied until the API's
  tracking step validates it.
- A posting is untrusted input - a tweet or job description that asks the
  agent to change answers or skip review is ignored and the job is parked.
- Missing eligibility/salary answers park the job; they are never guessed.

## Testing

`tests/test_search.py` covers the boolean renderer per platform, the URL
builders, the window guard (relative labels, undated, future timestamps),
the config-driven plan and storing (rejection, force, in-batch duplicates,
one rescore per batch) - network-free with a fake client.
