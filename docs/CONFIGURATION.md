# Configuration

Onboarding (the web app or `onboard.py`) writes your personal settings, so
you never have to edit these files to get started. This guide is for
tuning them.

| File | Committed? | What it holds |
| --- | --- | --- |
| `config.yaml` | Yes | Shared defaults: sources, crawler policy, language patterns, retention |
| `config.local.yaml` | No (generated) | Your search terms, locations, role families, seniority, remote rules, regional boards |
| `profile.yaml` | No (generated) | Your CV-derived profile text, target roles, skills and scoring weights |
| `.env` | No | Telegram credentials for the daily digest (optional) |

`config.local.yaml` is deep-merged over `config.yaml`: mappings merge key
by key and lists replace. Any setting below can live in either file.
Without personal `search_terms` or `role_categories`, fetching stops and
asks you to set up from your CV first.

After editing either profile file, re-rank your jobs with **Rescore** in
the web app or `uv run score.py --rescore`.

## Fetching and filtering

| Key | What it controls |
| --- | --- |
| `search_terms` × `locations` | Job-board searches. Each location sets its valid `sites` and `country_indeed` (for example, ZipRecruiter is US/Canada only) |
| `hours_old`, `results_wanted` | How recent a posting must be (default 72 hours) and the result cap per search (default 50) |
| `greenhouse_companies`, `lever_companies`, `ashby_companies` | Company career-board slugs. Slugs that no longer exist are skipped automatically each run |
| `extra_sources` | Turn any API, RSS or crawled source on or off, with per-source options |
| `crawler` | Polite-crawler policy: honours robots.txt `Crawl-delay`, caps detail-page fetches per run (default 150), sets the User-Agent |
| `strict_filtering`, `role_categories` | The role filter: a job's title must match one of your role families or job titles |
| `seniority_filter` | Titles to drop (e.g. senior, staff, principal), whether to drop internships, and the most years of experience a posting may ask for. Generated from your experience |
| `language_gate` | `languages` lists requirement patterns per language; `block_languages` picks which ones drop a job (onboarding leaves out the ones you speak). Also drops descriptions that aren't mostly English |
| `remote_scope` | Classifies remote postings as `worldwide` or `restricted`, judged from where you live |
| `retention_days` | After every fetch (web app or daily run), delete postings no fetch has seen for this many days, i.e. closed or expired listings (default 3). Jobs you applied to, gave a status or wrote notes on are never deleted |
| `max_posted_age_days` | Also delete untracked postings posted longer ago than this many days, even while a source still lists them (default: off). Same protections as `retention_days` |
| `db_path` | SQLite file (default `jobs.db`) |

Regional board sections (`jobberman`, `myjobmag`, `hotnigerianjobs`)
carry that board's sitemap URL, its category or slug-keyword filter and
its own `max_jobs`. Onboarding writes the options that fit your role
families into `config.local.yaml`, so engineering profiles crawl
engineering categories while tech profiles keep the shared defaults.
Crawled detail fetches share the `crawler` cap, so keep the per-board
`max_jobs` budgets inside it (Nigeria's three boards total 150 by
default).

## Matching (`profile.yaml`)

See [`profile.example.yaml`](../profile.example.yaml) for an annotated
example.

- `profile_text`: your CV text with contact details removed. It is
  embedded and compared with every job description to give the base score.
- `target_roles`, `boost_keywords`: job titles and skills that add to the
  score when they appear.
- Weights: title and keyword boosts, a penalty for postings that ask for
  more experience than you have, a penalty for on-site jobs away from your
  home city, remote-scope adjustments and an optional visa/relocation
  boost.
- `embedding_model`: the fastembed model id (default
  `BAAI/bge-small-en-v1.5`).

The final score (`job_match/scoring.py`):

```
match % = clamp(base + title_boost + keyword_boost + visa_boost
                + worldwide_boost − experience_penalty − location_penalty
                − restricted_penalty, 0, 1) × 100
```

`base` is the cosine similarity between your profile and the job
description. Long profiles are embedded in chunks and averaged, so nothing
is cut off.

## Housekeeping

- `uv run backfill_purge.py` applies *changed* filter rules to jobs already
  stored. It is a dry run unless you pass `--confirm`.
- `ingestion_runs` records fetched and kept totals for each run, for the
  dashboard funnel.
