#!/usr/bin/env python3
"""JobTool local API (single-user, localhost only, no auth).

Run:  uv run uvicorn api:app --host 127.0.0.1 --port 8000

All endpoints are under /api (e.g. GET /api/jobs). When the web app has
been built (npm --prefix frontend run build), it is served at /.

Endpoints:
  GET  /jobs?min_score=&source=&region=&applied=&date_from=&date_to=&q=&sort=&limit=&offset=
                             (source/region repeatable; dates are YYYY-MM-DD;
                              q searches title/company/description;
                              sort = match | posted | added)
  GET  /jobs/{id}            full detail for one job (by rowid)
  PATCH /jobs/{id}           {applied?, interview_status?, notes?} -> updated row
  GET  /filter-options       distinct sources + known regions + valid statuses
  GET  /health               status, row counts, last ingest, background tasks
  POST /ingest               run ingest.main() in background, returns immediately
  POST /rescore?only_unscored=  run rescore_all() in background, returns immediately
  GET  /profile              {configured, proposal}: the saved CV-derived profile
  POST /profile/cv           multipart CV upload -> proposal to review (not saved)
  PUT  /profile              save a (reviewed) proposal; optionally rescore all

Region is derived from the job's location string using the same groupings
as config.yaml (location names + country_indeed per region), plus a small
documented alias map (ISO codes, extra country/city names). Jobs matching
nothing fall back to "other".
"""
from __future__ import annotations

import logging
import re
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import (APIRouter, BackgroundTasks, FastAPI, File, Form,
                     HTTPException, Query, Request, UploadFile)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("api")

app = FastAPI(title="JobTool API")
# Every endpoint lives under /api so the web app (frontend/dist, served at /
# below) can own page paths like /profile and /jobs/123 without colliding.
router = APIRouter()

# A browser frontend on a dev server (Vite :5173, Next :3000, ...) is a
# different origin. Allow any localhost / 127.0.0.1 port only — the API is
# localhost-only by design, so no remote origin is ever let in.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^http://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_methods=["*"],
    allow_headers=["*"],
)

_LOCAL_ORIGIN_RE = re.compile(r"^http://(localhost|127\.0\.0\.1)(:\d+)?$",
                              re.IGNORECASE)


@app.middleware("http")
async def refuse_cross_origin_writes(request: Request, call_next):
    """State-changing requests must come from this machine's web app.

    CORS only hides responses; it does not stop a random website from
    POSTing to localhost in the user's browser. Origin is present on every
    cross-origin browser POST, so a non-local Origin is refused outright.
    Command-line clients (jobhunt.py, curl) send no Origin and still work.
    """
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and not _LOCAL_ORIGIN_RE.match(origin):
            return JSONResponse(
                {"detail": "Cross-origin request refused"}, status_code=403)
    return await call_next(request)

# --------------------------------------------------------------------------
# Region derivation (seeded from config.yaml groupings + aliases)
# --------------------------------------------------------------------------

# Extra keywords per region beyond what config.yaml location names provide:
# ISO codes, other major countries/cities in the same bucket.
REGION_ALIASES: dict[str, list[str]] = {
    "nigeria": ["nigeria", "lagos", "abuja", "ibadan", "kano",
                "port harcourt", "ng"],
    "europe": ["france", "paris", "spain", "madrid", "barcelona", "italy",
               "milan", "rome", "ireland", "dublin", "sweden", "stockholm",
               "norway", "oslo", "denmark", "copenhagen", "finland",
               "helsinki", "poland", "warsaw", "austria", "vienna",
               "switzerland", "zurich", "belgium", "brussels", "greece",
               "athens", "czech", "prague", "romania", "bucharest", "hungary",
               "budapest", "turkey", "turkiye", "istanbul", "ankara",
               "lisboa", "fr", "es", "it", "ie", "se", "no", "dk", "fi",
               "pl", "at", "ch", "be", "gr", "cz", "ro", "hu", "hr", "tr",
               "pt", "nl", "de", "gb"],
    "gulf": ["emirates", "dubai", "abu dhabi", "ajman", "sharjah", "saudi",
             "riyadh", "jeddah", "qatar", "doha", "kuwait", "bahrain",
             "oman", "muscat", "ae", "sa", "qa", "kw", "bh", "om"],
    "global": ["remote"],
}

# Always-offered region buckets; config locations and stored rows add more.
BASE_REGIONS = ["global", "other"]

# Application-funnel buckets over interview_status (see job_ingest/tracking).
INTERVIEW_STATUSES = ("interview_scheduled", "interview_completed", "offer")
RESPONSE_STATUSES = ("rejected",) + INTERVIEW_STATUSES
INTERVIEW_STATUSES_SQL = "(" + ", ".join(f"'{s}'" for s in INTERVIEW_STATUSES) + ")"
RESPONSE_STATUSES_SQL = "(" + ", ".join(f"'{s}'" for s in RESPONSE_STATUSES) + ")"

_region_keywords: dict[str, list[str]] | None = None


def _name_tokens(text: str) -> list[str]:
    toks = re.findall(r"[a-z]{2,}", text.lower())
    return [t for t in toks if t != "remote"]


def region_keywords() -> dict[str, list[str]]:
    """Merge config.yaml location groupings with REGION_ALIASES (cached)."""
    global _region_keywords
    if _region_keywords is not None:
        return _region_keywords
    merged: dict[str, set[str]] = {r: set(v) for r, v in REGION_ALIASES.items()}
    try:
        from job_ingest.config import load_config
        cfg = load_config(BASE_DIR / "config.yaml")
        for loc in cfg.locations:
            region = (loc.region or "global").lower()
            merged.setdefault(region, set()).update(_name_tokens(loc.name))
            if loc.country_indeed:
                merged[region].update(_name_tokens(loc.country_indeed))
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not seed regions from config.yaml: %s", exc)
    _region_keywords = {r: sorted(kws) for r, kws in merged.items()}
    return _region_keywords


def _kw_hit(kw: str, loc: str) -> bool:
    # Short tokens (ISO codes like ng/ae/uk) need word boundaries;
    # longer ones match as substrings ("emirates" in "... Emirates").
    if len(kw) <= 3:
        return re.search(r"\b" + re.escape(kw) + r"\b", loc) is not None
    return kw in loc


def classify_region(location: str | None, is_remote: bool = False) -> str:
    loc = (location or "").lower()
    hits: dict[str, str] = {}  # region -> longest matched keyword
    for region, kws in region_keywords().items():
        best = ""
        for kw in kws:
            if _kw_hit(kw, loc) and len(kw) > len(best):
                best = kw
        if best:
            hits[region] = best
    is_remote_loc = bool(is_remote) or "remote" in loc
    if is_remote_loc:
        concrete = {r: k for r, k in hits.items() if r != "global"}
        if not concrete:
            return "global"
        return max(concrete, key=lambda r: len(concrete[r]))
    if not hits:
        return "other"
    return max(hits, key=lambda r: len(hits[r]))


# --------------------------------------------------------------------------
# DB helpers
# --------------------------------------------------------------------------

def db_path() -> str:
    try:
        from job_ingest.config import load_config
        return str(load_config(BASE_DIR / "config.yaml").db_path)
    except Exception:  # noqa: BLE001
        return str(BASE_DIR / "jobs.db")


def _db() -> sqlite3.Connection:
    # A fresh install has no database yet: make sure the schema exists
    # before any endpoint (health, stats, ...) queries it. Once per process.
    _ensure_api_cols()
    con = sqlite3.connect(db_path())
    con.row_factory = sqlite3.Row
    return con


_API_COLS_ENSURED = False


def _ensure_api_cols() -> None:
    """Auto-migrate region/remote_scope columns once per process (same
    pattern as job_ingest/db.py), so explicit-column SELECTs never fail."""
    global _API_COLS_ENSURED
    if _API_COLS_ENSURED:
        return
    try:
        from job_ingest.db import init_db
        init_db(db_path())
    except Exception as exc:  # noqa: BLE001
        log.warning("API column migration failed: %s", exc)
    _API_COLS_ENSURED = True


SORTS = {
    "match": "match_percentage DESC NULLS LAST, rowid DESC",
    # Newest posting first, to the second; jobs with no posting date last.
    "posted": "datetime(posted_date) DESC NULLS LAST, rowid DESC",
    "added": "rowid DESC",
}

LIST_COLS = ("rowid AS id", "title", "company", "location", "url",
             "posted_date", "source", "is_remote", "salary_min",
             "salary_max", "match_percentage", "applied", "applied_date",
             "interview_status", "notes", "region", "remote_scope",
             "not_interested")


class JobUpdate(BaseModel):
    """Partial update for application tracking. applied_date is stamped
    server-side by mark_applied(); never accepted from the client."""
    applied: bool | None = None
    interview_status: str | None = None
    notes: str | None = None
    not_interested: bool | None = None


class JobCreate(BaseModel):
    """A job added directly from a link (used by /apply and /jobsearch)."""
    url: str
    title: str | None = None
    company: str | None = None
    location: str | None = None
    description: str | None = None
    # The posting date keeps the job inside the hunt queue's freshness
    # window; without it the queue skips the job.
    posted_date: str | None = None


# --- Response models: they shape /openapi.json, which the web app's typed
# --- client is generated from (npm --prefix frontend run gen:api).

class JobOut(BaseModel):
    id: int
    title: str | None
    company: str | None
    location: str | None
    region: str
    remote_scope: str | None
    url: str | None
    posted_date: str | None
    source: str | None
    is_remote: bool
    salary_min: float | None
    salary_max: float | None
    match_percentage: float | None
    applied: bool
    applied_date: str | None
    interview_status: str | None
    notes: str | None
    not_interested: bool


class JobDetailOut(JobOut):
    description: str | None


class JobListOut(BaseModel):
    total: int
    limit: int
    offset: int
    jobs: list[JobOut]


class FilterOptionsOut(BaseModel):
    sources: list[str]
    regions: list[str]
    interview_statuses: list[str]


class TaskProgressOut(BaseModel):
    """How far a running task is: `done` of `total` steps, and the step
    now running (a source key such as "linkedin", "greenhouse:stripe",
    "jobspy:<term> @ <location>", or "ats-check" / "save" / "score")."""
    done: int
    total: int
    step: str


class TaskStateOut(BaseModel):
    state: Literal["idle", "running", "done", "error"]
    started: float | None = None
    finished: float | None = None
    detail: str | None = None
    progress: TaskProgressOut | None = None


class HealthOut(BaseModel):
    status: str
    rows: int
    scored_rows: int
    last_ingested: str | None
    tasks: dict[str, TaskStateOut]


class FunnelOut(BaseModel):
    total_fetched: int
    total_kept: int
    applied_count: int
    interview_count: int
    offer_count: int


class DayCountOut(BaseModel):
    date: str
    count: int


class BinCountOut(BaseModel):
    bin: str
    count: int


class StatsOut(BaseModel):
    funnel: FunnelOut
    interview_breakdown: dict[str, int]
    applications_timeline: list[DayCountOut]
    score_distribution: list[BinCountOut]
    response_rate: float
    interview_rate: float
    days_since_last_application: int | None


class TaskAcceptedOut(BaseModel):
    status: str
    detail: str


def row_to_job(r: sqlite3.Row, with_description: bool = False) -> dict:
    stored_region = ""
    try:
        stored_region = str(r["region"] or "").strip().lower()
    except (IndexError, KeyError):
        stored_region = ""
    try:
        scope = str(r["remote_scope"] or "").strip().lower() or None
    except (IndexError, KeyError):
        scope = None
    d = {
        "id": r["id"],
        "title": r["title"],
        "company": r["company"],
        "location": r["location"],
        "region": stored_region or classify_region(
            r["location"], bool(r["is_remote"])),
        "remote_scope": scope,
        "url": r["url"],
        "posted_date": r["posted_date"],
        "source": r["source"],
        "is_remote": bool(r["is_remote"]),
        "salary_min": r["salary_min"],
        "salary_max": r["salary_max"],
        "match_percentage": r["match_percentage"],
        "applied": bool(r["applied"]) if "applied" in r.keys() else False,
        "applied_date": r["applied_date"] if "applied_date" in r.keys() else None,
        "interview_status": r["interview_status"] if "interview_status" in r.keys() else None,
        "notes": r["notes"] if "notes" in r.keys() else None,
        "not_interested": bool(r["not_interested"])
        if "not_interested" in r.keys() else False,
    }
    if with_description:
        d["description"] = r["description"]
    return d


# --------------------------------------------------------------------------
# Background task tracker (ingest/rescore run long; callers poll /health)
# --------------------------------------------------------------------------

tasks: dict[str, dict] = {
    "ingest": {"state": "idle"},
    "rescore": {"state": "idle"},
}
_tasks_lock = threading.Lock()


def _task_start(name: str) -> bool:
    with _tasks_lock:
        if tasks[name].get("state") == "running":
            return False
        tasks[name] = {"state": "running", "started": time.time()}
        return True


def _task_finish(name: str, ok: bool, detail: str = "") -> None:
    with _tasks_lock:
        tasks[name] = {"state": "done" if ok else "error",
                       "finished": time.time(), "detail": detail}


def _set_progress(name: str, done: int, total: int, step: str) -> None:
    with _tasks_lock:
        if tasks[name].get("state") == "running":
            tasks[name]["progress"] = {"done": done, "total": total,
                                       "step": step}


def _run_ingest() -> None:
    """Fetch new jobs, then score the ones not scored yet (like run_daily),
    so a fetch from the web app ends with ranked results. Progress (one
    step per source, plus a last step for scoring) is kept on the task for
    GET /health."""
    total = 0

    def on_step(done: int, steps: int, step: str) -> None:
        nonlocal total
        total = steps + 1  # + the scoring step below
        _set_progress("ingest", done, total, step)

    try:
        from ingest import main as ingest_main
        rc = ingest_main(["--config", str(BASE_DIR / "config.yaml"),
                          "--db", db_path()], progress=on_step)
        if rc != 0:
            detail = ("not set up: upload your CV via POST /profile/cv, then "
                      "PUT /profile" if rc == 3 else f"exit code {rc}")
            _task_finish("ingest", False, detail)
            return
        from job_match.scoring import rescore_all
        _set_progress("ingest", max(total - 1, 0), max(total, 1), "score")
        stats = rescore_all(db_path(), str(BASE_DIR / "profile.yaml"),
                            only_unscored=True)
        purged = _purge_stale()
        _task_finish("ingest", True,
                     f"scored {stats['scored']} new jobs, "
                     f"cleared {purged} no longer listed")
    except Exception as exc:  # noqa: BLE001
        log.exception("Background ingest failed")
        _task_finish("ingest", False, f"{type(exc).__name__}: {exc}")


def _purge_stale() -> int:
    """After a fetch: delete postings no fetch has seen for retention_days
    (never applied/tracked ones). Same rule as run_daily.py."""
    from job_ingest.config import load_config
    from job_ingest.tracking import purge_stale_jobs
    try:
        cfg = load_config(BASE_DIR / "config.yaml")
        return purge_stale_jobs(db_path(), cfg.retention_days,
                                cfg.max_posted_age_days)
    except Exception as exc:  # noqa: BLE001
        log.warning("Purge after fetch failed: %s: %s",
                    type(exc).__name__, exc)
        return 0


def _score_leftovers() -> None:
    """On startup: score jobs a previous run saved but never scored (the
    API stopped mid-fetch). Skipped before onboarding or if none."""
    try:
        from job_profile import is_onboarded
        if not is_onboarded(BASE_DIR) or not Path(db_path()).exists():
            return
        with _db() as con:
            unscored = con.execute("SELECT COUNT(*) FROM jobs WHERE "
                                   "match_percentage IS NULL").fetchone()[0]
    except Exception as exc:  # noqa: BLE001
        log.warning("Startup check for unscored jobs failed: %s", exc)
        return
    if unscored and _task_start("rescore"):
        log.info("Scoring %d job(s) left unscored by an earlier run", unscored)
        _run_rescore(True)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    threading.Thread(target=_score_leftovers, name="score-leftovers",
                     daemon=True).start()
    yield


# Defined here, after the task helpers it uses; the app object is created
# at the top of the module.
app.router.lifespan_context = _lifespan


def _run_rescore(only_unscored: bool) -> None:
    try:
        from job_match.scoring import rescore_all

        def on_progress(done: int, total: int, step: str) -> None:
            _set_progress("rescore", done, total, step)

        stats = rescore_all(db_path(), str(BASE_DIR / "profile.yaml"),
                            only_unscored=only_unscored, progress=on_progress)
        _task_finish("rescore", True, f"scored {stats['scored']} jobs")
    except Exception as exc:  # noqa: BLE001
        log.exception("Background rescore failed")
        _task_finish("rescore", False, f"{type(exc).__name__}: {exc}")


# --------------------------------------------------------------------------
# Endpoints
# --------------------------------------------------------------------------

@router.get("/jobs", response_model=JobListOut)
def list_jobs(
    min_score: float = Query(0.0, ge=0.0, le=100.0),
    # Repeatable for multi-select: ?source=a&source=b (OR within a field).
    source: list[str] | None = Query(None),
    region: list[str] | None = Query(None),
    date_from: date | None = None,
    date_to: date | None = None,
    applied: bool | None = None,
    include_hidden: bool = False,
    q: str | None = Query(None, max_length=200),
    sort: Literal["match", "posted", "added"] = "match",
    limit: int = Query(100, ge=1, le=2000),
    offset: int = Query(0, ge=0),
) -> dict:
    clauses: list[str] = []
    params: list = []
    if q and q.strip():
        # Every word must appear somewhere in title, company or description.
        for word in q.split():
            like = f"%{word}%"
            clauses.append(
                "(title LIKE ? OR company LIKE ? OR description LIKE ?)")
            params.extend([like, like, like])
    if min_score > 0:
        clauses.append("match_percentage >= ?")
        params.append(min_score)
    if source:
        clauses.append(f"source IN ({', '.join('?' * len(source))})")
        params.extend(source)
    if applied is not None:
        clauses.append("COALESCE(applied, 0) = ?")
        params.append(1 if applied else 0)
    if not include_hidden:
        # "Not interested" jobs stay out of the list unless asked for.
        clauses.append("COALESCE(not_interested, 0) = 0")
    # posted_date is stored as ISO-8601 (normalized on insert); compare by
    # calendar day via SQLite date(), which also folds timezone offsets.
    # Rows with no parseable date are excluded whenever a bound is set.
    if date_from:
        clauses.append("date(posted_date) >= ?")
        params.append(date_from.isoformat())
    if date_to:
        clauses.append("date(posted_date) <= ?")
        params.append(date_to.isoformat())
    _ensure_api_cols()
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    sql = (f"SELECT {', '.join(LIST_COLS)} FROM jobs {where} "
           f"ORDER BY {SORTS[sort]}")
    with _db() as con:
        rows = [dict(r) for r in con.execute(sql, params).fetchall()]
    jobs = [row_to_job(r) for r in rows]  # type: ignore[arg-type]
    if region:
        # Region may be derived from the location string, so filter here.
        wanted = {r.lower() for r in region}
        jobs = [j for j in jobs if j["region"] in wanted]
    total = len(jobs)
    return {"total": total, "limit": limit, "offset": offset,
            "jobs": jobs[offset:offset + limit]}


@router.get("/jobs/{job_id}", response_model=JobDetailOut)
def job_detail(job_id: int) -> dict:
    _ensure_api_cols()
    with _db() as con:
        r = con.execute(
            f"SELECT {', '.join(LIST_COLS)}, description FROM jobs WHERE rowid = ?",
            (job_id,)).fetchone()
    if r is None:
        raise HTTPException(status_code=404, detail=f"No job with id {job_id}")
    return row_to_job(r, with_description=True)


@router.patch("/jobs/{job_id}", response_model=JobDetailOut)
def update_job(job_id: int, update: JobUpdate) -> dict:
    """Partial update for application tracking (applied / interview_status /
    notes). applied_date is stamped server-side. Returns the updated row."""
    from job_ingest.tracking import (get_job, mark_applied, set_interview_status,
                                     set_notes, set_not_interested)
    if get_job(db_path(), job_id) is None:
        raise HTTPException(status_code=404, detail=f"No job with id {job_id}")
    # model_fields_set distinguishes "omitted" from "explicit null" (clear).
    provided = update.model_fields_set
    if "applied" in provided and update.applied is not None:
        mark_applied(db_path(), job_id, update.applied)
    if "interview_status" in provided:
        try:
            set_interview_status(db_path(), job_id, update.interview_status)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    if "notes" in provided:
        set_notes(db_path(), job_id, update.notes)
    if "not_interested" in provided and update.not_interested is not None:
        set_not_interested(db_path(), job_id, update.not_interested)
    row = get_job(db_path(), job_id)
    assert row is not None
    with _db() as con:
        desc = con.execute("SELECT description FROM jobs WHERE rowid = ?",
                           (job_id,)).fetchone()[0]
    row["description"] = desc
    return row_to_job(row, with_description=True)


@router.post("/jobs", response_model=JobDetailOut)
def create_job(job: JobCreate) -> dict:
    """Store one job from a direct link, so /apply can work on a posting no
    source has fetched. Idempotent on the URL: an existing job is returned."""
    from job_ingest.db import save_jobs
    from job_ingest.models import Job
    _ensure_api_cols()
    url = job.url.strip()
    if not url:
        raise HTTPException(status_code=422, detail="url is required")
    select = (f"SELECT {', '.join(LIST_COLS)}, description "
              "FROM jobs WHERE url = ?")
    with _db() as con:
        row = con.execute(select, (url,)).fetchone()
    if row is None:
        save_jobs([Job(url=url, title=job.title or "", company=job.company or "",
                       location=job.location or "",
                       description=job.description or "",
                       posted_date=job.posted_date, source="manual")],
                  db_path())
        with _db() as con:
            row = con.execute(select, (url,)).fetchone()
    return row_to_job(row, with_description=True)  # type: ignore[arg-type]


@router.get("/filter-options", response_model=FilterOptionsOut)
def filter_options() -> dict:
    with _db() as con:
        sources = [r[0] for r in
                   con.execute("SELECT DISTINCT source FROM jobs ORDER BY 1")]
        stored = [r[0] for r in con.execute(
            "SELECT DISTINCT LOWER(region) FROM jobs WHERE region IS NOT NULL "
            "AND region != ''")]
    from job_ingest.tracking import VALID_STATUSES
    regions = sorted(set(region_keywords()) | set(stored) | set(BASE_REGIONS))
    return {"sources": sources, "regions": regions,
            "interview_statuses": list(VALID_STATUSES)}


@router.get("/health", response_model=HealthOut)
def health() -> dict:
    with _db() as con:
        n = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        scored = con.execute(
            "SELECT COUNT(*) FROM jobs WHERE match_percentage IS NOT NULL"
        ).fetchone()[0]
        last = con.execute("SELECT MAX(created_at) FROM jobs").fetchone()[0]
    with _tasks_lock:
        snap = {k: dict(v) for k, v in tasks.items()}
    return {"status": "ok", "rows": n, "scored_rows": scored,
            "last_ingested": last, "tasks": snap}


@router.get("/stats/summary", response_model=StatsOut)
def stats_summary() -> dict:
    """Dashboard payload: funnel, status breakdown, timeline, score bins."""
    from datetime import date, datetime, timedelta
    with _db() as con:
        try:
            total_fetched = con.execute(
                "SELECT COALESCE(SUM(total_fetched), 0) FROM ingestion_runs"
            ).fetchone()[0]
        except Exception:  # noqa: BLE001  # table predates migration
            total_fetched = 0
        # NOTE: fetched-vs-kept is not apples-to-apples: fetched sums every
        # run including cross-run duplicates, while kept is the current
        # deduped row count. Directionally useful, not a true conversion rate.
        total_kept = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        applied = con.execute(
            "SELECT COUNT(*) FROM jobs WHERE COALESCE(applied, 0) = 1"
        ).fetchone()[0]
        # Interview stage = an interview actually happened or is booked
        # (an offer implies one). "rejected" is a response, not an interview.
        interview = con.execute(
            "SELECT COUNT(*) FROM jobs WHERE COALESCE(applied, 0) = 1 "
            f"AND interview_status IN {INTERVIEW_STATUSES_SQL}"
        ).fetchone()[0]
        responded = con.execute(
            "SELECT COUNT(*) FROM jobs WHERE COALESCE(applied, 0) = 1 "
            f"AND interview_status IN {RESPONSE_STATUSES_SQL}"
        ).fetchone()[0]
        offers = con.execute(
            "SELECT COUNT(*) FROM jobs WHERE interview_status = 'offer'"
        ).fetchone()[0]

        breakdown: dict[str, int] = {"not_applied": con.execute(
            "SELECT COUNT(*) FROM jobs WHERE COALESCE(applied, 0) = 0"
        ).fetchone()[0]}
        for status, n in con.execute(
                "SELECT COALESCE(interview_status, 'no_status'), COUNT(*) "
                "FROM jobs WHERE COALESCE(applied, 0) = 1 "
                "GROUP BY interview_status"):
            breakdown[status] = n

        per_day = {d: 0 for d in
                   [(date.today() - timedelta(days=i)).isoformat()
                    for i in range(29, -1, -1)]}
        for day, n in con.execute(
                "SELECT date(applied_date), COUNT(*) FROM jobs "
                "WHERE COALESCE(applied, 0) = 1 AND applied_date IS NOT NULL "
                "AND date(applied_date) >= date('now', '-29 days') "
                "GROUP BY date(applied_date)"):
            if day in per_day:
                per_day[day] = n
        timeline = [{"date": d, "count": per_day[d]} for d in sorted(per_day)]

        bins = [0] * 10
        for (score,) in con.execute(
                "SELECT match_percentage FROM jobs "
                "WHERE match_percentage IS NOT NULL"):
            try:
                bins[min(int(float(score)) // 10, 9)] += 1
            except (TypeError, ValueError):
                continue
        labels = [f"{i * 10}-{i * 10 + 9}" for i in range(9)] + ["90-100"]
        distribution = [{"bin": b, "count": c}
                        for b, c in zip(labels, bins)]

        last_applied = con.execute(
            "SELECT MAX(applied_date) FROM jobs "
            "WHERE COALESCE(applied, 0) = 1").fetchone()[0]
    days_since: int | None = None
    if last_applied:
        try:
            dt = datetime.fromisoformat(str(last_applied).replace("Z", "+00:00"))
            days_since = (datetime.now(dt.tzinfo) - dt).days
        except ValueError:
            days_since = None
    response_rate = round(responded / applied * 100, 1) if applied else 0.0
    interview_rate = round(interview / applied * 100, 1) if applied else 0.0
    return {
        "funnel": {"total_fetched": total_fetched, "total_kept": total_kept,
                   "applied_count": applied, "interview_count": interview,
                   "offer_count": offers},
        "interview_breakdown": breakdown,
        "applications_timeline": timeline,
        "score_distribution": distribution,
        "response_rate": response_rate,
        "interview_rate": interview_rate,
        "days_since_last_application": days_since,
    }


@router.post("/ingest", status_code=202, response_model=TaskAcceptedOut)
def trigger_ingest(background: BackgroundTasks) -> dict:
    if not _task_start("ingest"):
        raise HTTPException(status_code=409, detail="Ingest already running")
    background.add_task(_run_ingest)
    return {"status": "ingest started",
            "detail": "Running ingest.main() in background; poll /health"}


@router.post("/rescore", status_code=202, response_model=TaskAcceptedOut)
def trigger_rescore(background: BackgroundTasks,
                    only_unscored: bool = True) -> dict:
    if not _task_start("rescore"):
        raise HTTPException(status_code=409, detail="Rescore already running")
    background.add_task(_run_rescore, only_unscored)
    return {"status": "rescore started",
            "detail": "Running rescore_all() in background; poll /health"}


# --------------------------------------------------------------------------
# Profile onboarding (CV -> proposal -> review -> save). The CV is read in
# memory and never written to disk; only the derived profile is saved.
# --------------------------------------------------------------------------

MAX_CV_BYTES = 10 * 1024 * 1024


class RegionalSourceOut(BaseModel):
    """A country-specific job board offered during onboarding."""
    id: str
    country: str
    enabled: bool = True


class ProfileProposal(BaseModel):
    """Editable profile, as returned by POST /profile/cv and GET /profile."""
    home_location: str
    target_locations: list[str] = []
    open_to_remote: bool = True
    years_experience: float | None = None
    role_families: list[str] = []
    target_roles: list[str]
    search_terms: list[str]
    boost_keywords: list[str] = []
    spoken_languages: list[str] = []
    regional_sources: list[RegionalSourceOut] = []
    profile_text: str


class ProfileOptionsOut(BaseModel):
    role_families: dict[str, list[str]]
    gate_languages: list[str]


class ProfileStateOut(BaseModel):
    configured: bool
    proposal: ProfileProposal | None
    options: ProfileOptionsOut


class CvDetectedOut(BaseModel):
    role_families: list[tuple[str, int]]
    skills: list[tuple[str, int]]
    location_guess: str | None


class CvAnalysisOut(BaseModel):
    proposal: ProfileProposal
    problems: list[str]
    detected: CvDetectedOut
    options: ProfileOptionsOut


class SaveProfileOut(BaseModel):
    saved: list[str]
    proposal: ProfileProposal
    rescore_started: bool


def _profile_meta() -> dict:
    from job_profile.vocab import GATE_LANGUAGES, ROLE_FAMILIES
    return {"role_families": {k: v["target_roles"]
                              for k, v in ROLE_FAMILIES.items()},
            "gate_languages": GATE_LANGUAGES}


@router.get("/profile", response_model=ProfileStateOut)
def get_profile() -> dict:
    """{configured, proposal|null, options}. configured=false means the
    UI should send the person to CV upload first."""
    from job_profile import load_proposal
    proposal = load_proposal(BASE_DIR)
    return {"configured": proposal is not None, "proposal": proposal,
            "options": _profile_meta()}


@router.post("/profile/cv", response_model=CvAnalysisOut)
async def upload_cv(
    file: UploadFile = File(...),
    location: str | None = Form(None),
    target_locations: list[str] = Form([]),
) -> dict:
    """Analyse a CV and return a proposal to review. Nothing is saved."""
    from job_profile import (CVReadError, analyze_cv, propose,
                             read_cv_bytes, validate_proposal)
    data = await file.read(MAX_CV_BYTES + 1)
    if len(data) > MAX_CV_BYTES:
        raise HTTPException(status_code=413, detail="CV larger than 10 MB")
    try:
        text = read_cv_bytes(data, file.filename or "")
    except CVReadError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    analysis = analyze_cv(text)
    proposal = propose(analysis, location, target_locations)
    return {
        "proposal": proposal,
        "problems": validate_proposal(proposal),
        "detected": {"role_families": analysis.families,
                     "skills": analysis.skills[:30],
                     "location_guess": analysis.location_guess},
        "options": _profile_meta(),
    }


@router.put("/profile", response_model=SaveProfileOut)
def save_profile(proposal: ProfileProposal, background: BackgroundTasks,
                 rescore: bool = True) -> dict:
    """Save a reviewed proposal (profile.yaml + config.local.yaml). With
    rescore=true (default) every stored job is re-scored in the background
    against the new profile; poll /health."""
    global _region_keywords
    from job_profile import save_proposal, validate_proposal
    data = proposal.model_dump()
    problems = validate_proposal(data)
    if problems:
        raise HTTPException(status_code=422, detail=problems)
    paths = save_proposal(data, BASE_DIR)
    _region_keywords = None  # locations changed -> rebuild region map
    rescore_started = False
    if rescore and _task_start("rescore"):
        background.add_task(_run_rescore, False)
        rescore_started = True
    return {"saved": sorted(Path(p).name for p in paths.values()),
            "proposal": data, "rescore_started": rescore_started}


# --------------------------------------------------------------------------
# Application agent: Plan -> Execute -> Validate runs over a tracked job.
# The orchestrator owns the loop; these endpoints only translate HTTP to it
# and map its errors to status codes. See docs/AGENT_WORKFLOW.md.
# --------------------------------------------------------------------------

class ApplicationStepOut(BaseModel):
    id: int
    name: str
    position: int
    status: str
    detail: str | None = None
    handoff: dict | None = None
    started_at: str | None = None
    finished_at: str | None = None


class ApplicationEventOut(BaseModel):
    id: int
    step_id: int | None = None
    event: str
    detail: str | None = None
    created_at: str | None = None


class ApplicationRunOut(BaseModel):
    id: int
    job_id: int
    job_title: str | None = None
    job_company: str | None = None
    route: str | None = None
    status: str
    current_step: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    finished_at: str | None = None


class ApplicationRunDetailOut(ApplicationRunOut):
    steps: list[ApplicationStepOut]
    events: list[ApplicationEventOut]


class ApplicationListOut(BaseModel):
    total: int
    limit: int
    offset: int
    runs: list[ApplicationRunOut]


class ApplicationCreateIn(BaseModel):
    job_id: int
    # Optional explicit plan; by default the route's template is used.
    steps: list[str] | None = None


class ApplicationAdvanceIn(BaseModel):
    # None: normal progress. "approved": resume a waiting handoff.
    # "rejected": cancel the run at that handoff.
    decision: Literal["approved", "rejected"] | None = None


_agent_registry = None  # lazily built StepRegistry (see job_agent.steps)


def _agent():
    """One Orchestrator per call: it reads db_path() each time, so tests and
    a relocated database stay correct."""
    global _agent_registry
    if _agent_registry is None:
        from job_agent.steps import default_registry
        _agent_registry = default_registry()
    from job_agent.orchestrator import Orchestrator
    return Orchestrator(db_path(), _agent_registry)


def _agent_http_error(exc: Exception) -> HTTPException:
    """Map the orchestrator's errors to HTTP without leaking a traceback."""
    from job_agent.orchestrator import (HandoffPending, NotFound, PlanError,
                                        RunFinished)
    if isinstance(exc, NotFound):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, HandoffPending):
        return HTTPException(status_code=409, detail={
            "message": str(exc), "handoff": exc.handoff})
    if isinstance(exc, RunFinished):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, PlanError):
        return HTTPException(status_code=422, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


@router.post("/applications", status_code=201,
             response_model=ApplicationRunDetailOut)
def create_application(payload: ApplicationCreateIn) -> dict:
    """Plan a run for a tracked job: snapshot it, detect the route and store
    the ordered steps. Nothing is executed yet."""
    from job_agent.orchestrator import AgentError
    try:
        return _agent().create(payload.job_id, payload.steps)
    except AgentError as exc:
        raise _agent_http_error(exc)


@router.get("/applications", response_model=ApplicationListOut)
def list_applications(status: str | None = None, job_id: int | None = None,
                      limit: int = Query(50, ge=1, le=500),
                      offset: int = Query(0, ge=0)) -> dict:
    """Application runs, newest first, with the step a person should look
    at next (current_step)."""
    return _agent().list(status=status, job_id=job_id, limit=limit,
                         offset=offset)


@router.get("/applications/{run_id}", response_model=ApplicationRunDetailOut)
def application_detail(run_id: int) -> dict:
    """One run with its steps and its full event log."""
    from job_agent.orchestrator import AgentError
    try:
        return _agent().get(run_id)
    except AgentError as exc:
        raise _agent_http_error(exc)


@router.post("/applications/{run_id}/advance",
             response_model=ApplicationRunDetailOut)
def advance_application(run_id: int,
                        payload: ApplicationAdvanceIn | None = None) -> dict:
    """Execute and validate the next step (one step per call).

    When a step is waiting for you, the run returns 409 with the handoff;
    send {"decision": "approved"} to resume it (or "rejected" to cancel)."""
    from job_agent.orchestrator import AgentError
    decision = payload.decision if payload is not None else None
    try:
        return _agent().advance(run_id, decision)
    except AgentError as exc:
        raise _agent_http_error(exc)


@router.post("/applications/{run_id}/cancel",
             response_model=ApplicationRunDetailOut)
def cancel_application(run_id: int) -> dict:
    """Stop a run; pending and waiting steps become skipped."""
    from job_agent.orchestrator import AgentError
    try:
        return _agent().cancel(run_id)
    except AgentError as exc:
        raise _agent_http_error(exc)


# --------------------------------------------------------------------------
# Local settings: Telegram credentials (.env) and retention
# (config.local.yaml). The web app edits them; nobody hand-edits files.
# --------------------------------------------------------------------------

def env_path() -> Path:
    return BASE_DIR / ".env"


def local_config_path() -> Path:
    return BASE_DIR / "config.local.yaml"


class TelegramSettingsOut(BaseModel):
    bot_token_set: bool
    bot_token_hint: str | None
    chat_id: str | None


class SettingsOut(BaseModel):
    telegram: TelegramSettingsOut
    retention_days: int


class SettingsUpdate(BaseModel):
    """Only the fields sent change; an empty string clears a value."""
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    retention_days: int | None = None


def _read_env() -> dict[str, str]:
    from dotenv import dotenv_values
    return {k: v or "" for k, v in dotenv_values(env_path()).items()}


def _mask(token: str) -> str | None:
    """Last 4 characters only: the full token never leaves the machine."""
    return f"…{token[-4:]}" if token else None


@router.get("/settings", response_model=SettingsOut)
def get_settings() -> dict:
    from job_ingest.config import load_config
    env = _read_env()
    cfg = load_config(BASE_DIR / "config.yaml")
    token = env.get("TELEGRAM_BOT_TOKEN", "")
    return {
        "telegram": {"bot_token_set": bool(token),
                     "bot_token_hint": _mask(token),
                     "chat_id": env.get("TELEGRAM_CHAT_ID") or None},
        "retention_days": int(cfg.retention_days),
    }


def _set_retention(days: int) -> None:
    """Write retention_days into config.local.yaml, leaving the rest of the
    file (and its comments) untouched: it deep-merges over config.yaml."""
    path = local_config_path()
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    line = f"retention_days: {days}"
    if re.search(r"(?m)^retention_days\s*:", text):
        text = re.sub(r"(?m)^retention_days\s*:.*$", line, text)
    else:
        text = text.rstrip("\n") + ("\n" if text.strip() else "") + line + "\n"
    path.write_text(text, encoding="utf-8")


@router.put("/settings", response_model=SettingsOut)
def update_settings(update: SettingsUpdate) -> dict:
    from dotenv import set_key
    if update.telegram_bot_token is not None:
        set_key(str(env_path()), "TELEGRAM_BOT_TOKEN",
                update.telegram_bot_token.strip(), quote_mode="never")
    if update.telegram_chat_id is not None:
        set_key(str(env_path()), "TELEGRAM_CHAT_ID",
                update.telegram_chat_id.strip(), quote_mode="never")
    if update.retention_days is not None:
        if update.retention_days < 0:
            raise HTTPException(status_code=422,
                                detail="retention_days must be >= 0")
        _set_retention(update.retention_days)
    return get_settings()


app.include_router(router, prefix="/api")


# --------------------------------------------------------------------------
# Web app (frontend/dist), when built. Unknown non-/api paths fall back to
# index.html so client-side routes (/applied, /jobs/123, ...) load the app.
# --------------------------------------------------------------------------

FRONTEND_DIST = BASE_DIR / "frontend" / "dist"


class _SPAFiles(StaticFiles):
    async def get_response(self, path: str, scope):  # type: ignore[override]
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or path.startswith("api/"):
                raise
            return await super().get_response("index.html", scope)


if FRONTEND_DIST.is_dir():
    app.mount("/", _SPAFiles(directory=FRONTEND_DIST, html=True), name="web")
else:
    @app.get("/", include_in_schema=False)
    def _no_frontend() -> dict:
        return {"status": "ok", "api": "/api", "docs": "/docs",
                "web_app": "not built: npm --prefix frontend ci && "
                           "npm --prefix frontend run build"}


if __name__ == "__main__":
    import uvicorn
    # Localhost only: single-user local tool, never expose on the network.
    uvicorn.run(app, host="127.0.0.1", port=8000)
