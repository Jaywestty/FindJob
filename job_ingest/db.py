"""SQLite persistence. Skips rows that already exist by URL.

Job ids: ``jobs.id`` is ``INTEGER PRIMARY KEY AUTOINCREMENT`` (and so also
the rowid). AUTOINCREMENT matters because the daily purge deletes rows: a
plain rowid table hands the highest deleted id to the next insert, so a
client still holding that id could PATCH a different job. Databases created
before this (``url TEXT PRIMARY KEY``, implicit rowid) are rebuilt once on
startup, keeping every existing id.

posted_date is stored as ISO-8601 UTC (or NULL when unparseable) so the
API can filter it by date; older rows are normalized by the same migration
pass.
"""
from __future__ import annotations

import logging
import sqlite3

from .dedup import dedup_hash
from .models import Job
from .timeutil import normalize_timestamp
from .tracking import ensure_tracking_columns

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT UNIQUE,
    title TEXT,
    company TEXT,
    description TEXT,
    location TEXT,
    posted_date TEXT,
    source TEXT,
    is_remote INTEGER,
    salary_min REAL,
    salary_max REAL,
    dedup_hash TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_seen_at TIMESTAMP,
    applied INTEGER DEFAULT 0,
    applied_date TIMESTAMP,
    interview_status TEXT,
    notes TEXT,
    seniority TEXT,
    region TEXT,
    remote_scope TEXT,
    match_percentage REAL
);
CREATE TABLE IF NOT EXISTS ingestion_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    total_fetched INTEGER DEFAULT 0,
    total_kept INTEGER DEFAULT 0
);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_jobs_dedup_hash ON jobs(dedup_hash);
CREATE INDEX IF NOT EXISTS idx_jobs_source ON jobs(source);
CREATE INDEX IF NOT EXISTS idx_jobs_applied ON jobs(applied);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at);
CREATE INDEX IF NOT EXISTS idx_jobs_match ON jobs(match_percentage);
"""

# Columns added over time; old DBs gain them via ALTER TABLE.
_LATE_COLUMNS = {
    "seniority": "TEXT",
    "region": "TEXT",
    "remote_scope": "TEXT",
    "match_percentage": "REAL",
}


def record_ingestion_run(db_path: str, total_fetched: int,
                         total_kept: int) -> int:
    """Append one row per ingest run. Returns the new run id."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO ingestion_runs (total_fetched, total_kept) "
            "VALUES (?, ?)", (int(total_fetched), int(total_kept)))
        conn.commit()
        return cur.lastrowid


def _columns(conn: sqlite3.Connection) -> list[tuple]:
    return conn.execute("PRAGMA table_info(jobs)").fetchall()


def _rebuild_with_stable_ids(db_path: str) -> None:
    """One-time rebuild: url-keyed table -> id INTEGER PRIMARY KEY
    AUTOINCREMENT, copying rowid into id so every existing id survives.
    Runs in one transaction: it either fully happens or not at all."""
    conn = sqlite3.connect(db_path, isolation_level=None)
    try:
        cols = [c for c in _columns(conn) if c[1] not in ("id", "url")]
        defs = ["id INTEGER PRIMARY KEY AUTOINCREMENT", "url TEXT UNIQUE"]
        for _cid, name, ctype, _notnull, default, _pk in cols:
            d = f'"{name}" {ctype or ""}'.rstrip()
            if default is not None:
                d += f" DEFAULT {default}"
            defs.append(d)
        names = ", ".join(['url'] + [f'"{c[1]}"' for c in cols])
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(f"CREATE TABLE jobs_new ({', '.join(defs)})")
        conn.execute(f"INSERT INTO jobs_new (id, {names}) "
                     f"SELECT rowid, {names} FROM jobs")
        conn.execute("DROP TABLE jobs")
        conn.execute("ALTER TABLE jobs_new RENAME TO jobs")
        conn.execute("COMMIT")
        log.info("Migrated jobs table to stable AUTOINCREMENT ids")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def _normalize_posted_dates(conn: sqlite3.Connection) -> None:
    """Rewrite posted_date values SQLite's date() can't read (raw source
    strings, epochs) to ISO-8601 UTC, or NULL when unparseable."""
    rows = conn.execute(
        "SELECT id, posted_date FROM jobs WHERE posted_date IS NOT NULL "
        "AND date(posted_date) IS NULL").fetchall()
    if rows:
        conn.executemany("UPDATE jobs SET posted_date = ? WHERE id = ?",
                         [(normalize_timestamp(v), i) for i, v in rows])
        log.info("Normalized %d legacy posted_date value(s)", len(rows))


def init_db(db_path: str) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)
        has_id = any(c[1] == "id" for c in _columns(conn))
    if not has_id:
        _rebuild_with_stable_ids(db_path)
    # Migrate pre-existing DBs that predate the tracking columns.
    ensure_tracking_columns(db_path)
    with sqlite3.connect(db_path) as conn:
        cols = {c[1] for c in _columns(conn)}
        for name, ctype in _LATE_COLUMNS.items():
            if name not in cols:
                conn.execute(f"ALTER TABLE jobs ADD COLUMN {name} {ctype}")
        conn.executescript(INDEXES)
        _normalize_posted_dates(conn)
        conn.commit()


def save_jobs(jobs: list[Job], db_path: str) -> tuple[int, int]:
    """Insert new jobs; for URLs already stored, only mark them as seen
    again (last_seen_at), so still-listed postings survive the purge.

    Cross-board duplicates are caught by dedup_hash even when their URLs
    differ: the first row wins and later copies only refresh its
    last_seen_at. Returns (inserted, skipped)."""
    if not jobs:
        return 0, 0
    init_db(db_path)
    inserted = 0
    skipped = 0
    rows = [
        (
            j.url, j.title, j.company, j.description, j.location,
            normalize_timestamp(j.posted_date), j.source,
            int(bool(j.is_remote)),
            j.salary_min, j.salary_max, dedup_hash(j), j.seniority,
            (j.region or "").strip().lower() or None,
            (j.remote_scope or "").strip().lower() or None,
        )
        for j in jobs
        if j.url  # URL is the natural key; drop rows without one
    ]
    skipped += len(jobs) - len(rows)
    with sqlite3.connect(db_path) as conn:
        for row in rows:
            try:
                existing = conn.execute(
                    "SELECT id FROM jobs WHERE url = ? OR dedup_hash = ? "
                    "ORDER BY id LIMIT 1", (row[0], row[10])).fetchone()
                if existing is not None:
                    conn.execute(
                        "UPDATE jobs SET last_seen_at = CURRENT_TIMESTAMP "
                        "WHERE id = ?", (existing[0],))
                    skipped += 1
                    continue
                cur = conn.execute(
                    """INSERT OR IGNORE INTO jobs
                       (url, title, company, description, location, posted_date,
                        source, is_remote, salary_min, salary_max, dedup_hash,
                        seniority, region, remote_scope, created_at,
                        last_seen_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                               CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)""",
                    row,
                )
                if cur.rowcount and cur.rowcount > 0:
                    inserted += 1
                else:
                    conn.execute("UPDATE jobs SET last_seen_at = "
                                 "CURRENT_TIMESTAMP WHERE url = ?", (row[0],))
                    skipped += 1
            except Exception as exc:  # noqa: BLE001
                log.warning("Skipping row %s: %s", row[0], exc)
                skipped += 1
        conn.commit()
    return inserted, skipped
