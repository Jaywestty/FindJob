"""SQLite persistence for application runs, their steps and their events.

This module is the agent's ledger. It is called by the orchestrator, which
the API owns, so the project rule "only the API touches the database" still
holds. Tables are created on demand with CREATE TABLE IF NOT EXISTS (the
same migration-friendly pattern as job_ingest/tracking.py) and JSON fields
are stored as text, so a run can be inspected with plain sqlite3 when
something goes wrong.

Every state change is also appended to application_events: the event log is
the audit trail of what the agent did, what it validated and where it
waited for a person, and it is what makes a PEV run explainable after the
fact.
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from .models import TERMINAL_RUN_STATUSES

SCHEMA = """
CREATE TABLE IF NOT EXISTS application_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    route TEXT,
    status TEXT NOT NULL DEFAULT 'planned',
    data_json TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS application_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    position INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    detail TEXT,
    handoff_json TEXT,
    started_at TIMESTAMP,
    finished_at TIMESTAMP,
    UNIQUE (run_id, position)
);
CREATE TABLE IF NOT EXISTS application_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    step_id INTEGER,
    event TEXT NOT NULL,
    detail TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_runs_job ON application_runs(job_id);
CREATE INDEX IF NOT EXISTS idx_runs_status ON application_runs(status);
CREATE INDEX IF NOT EXISTS idx_steps_run ON application_steps(run_id, position);
CREATE INDEX IF NOT EXISTS idx_events_run ON application_events(run_id);
"""


def ensure_agent_tables(db_path: str) -> None:
    """Create the ledger tables if they are missing. Safe on every call."""
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)
        conn.executescript(INDEXES)


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _loads(value: str | None) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return None


def _dumps(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False)


def _run_row(row: sqlite3.Row) -> dict[str, Any]:
    run = dict(row)
    run["data"] = _loads(run.pop("data_json", None)) or {}
    return run


def _step_row(row: sqlite3.Row) -> dict[str, Any]:
    step = dict(row)
    step["handoff"] = _loads(step.pop("handoff_json", None))
    return step


# --------------------------------------------------------------------------
# Writes
# --------------------------------------------------------------------------

def create_run(db_path: str, job_id: int, route: str | None,
               steps: list[str], data: dict[str, Any] | None = None) -> int:
    """Insert one run and its ordered steps. Returns the new run id."""
    ensure_agent_tables(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO application_runs (job_id, route, data_json) "
            "VALUES (?, ?, ?)",
            (job_id, route, _dumps(data or {})))
        run_id = int(cur.lastrowid)
        conn.executemany(
            "INSERT INTO application_steps (run_id, name, position) "
            "VALUES (?, ?, ?)",
            [(run_id, name, pos) for pos, name in enumerate(steps)])
        conn.commit()
        return run_id


def start_step(db_path: str, step_id: int) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE application_steps SET status = 'running', "
            "started_at = CURRENT_TIMESTAMP WHERE id = ?", (step_id,))
        conn.commit()


def finish_step(db_path: str, step_id: int, status: str, detail: str = "",
                handoff: dict[str, Any] | None = None) -> None:
    """Move a step to a new status. Terminal statuses stamp finished_at;
    waiting_for_user deliberately does not, so it stays visibly open."""
    terminal = status in ("done", "failed", "skipped")
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE application_steps SET status = ?, detail = ?, "
            "handoff_json = ?, finished_at = CASE WHEN ? THEN "
            "CURRENT_TIMESTAMP ELSE finished_at END WHERE id = ?",
            (status, detail or None, _dumps(handoff), int(terminal), step_id))
        conn.commit()


def skip_open_steps(db_path: str, run_id: int) -> int:
    """Mark pending/running/waiting steps skipped (used on cancellation)."""
    with _connect(db_path) as conn:
        cur = conn.execute(
            "UPDATE application_steps SET status = 'skipped', "
            "finished_at = CURRENT_TIMESTAMP WHERE run_id = ? "
            "AND status IN ('pending', 'running', 'waiting_for_user')",
            (run_id,))
        conn.commit()
        return cur.rowcount


def set_run_status(db_path: str, run_id: int, status: str,
                   data: dict[str, Any] | None = None) -> None:
    """Update a run's status (and optionally its scratch data). Terminal
    statuses stamp finished_at once; later updates keep it."""
    finished = status in TERMINAL_RUN_STATUSES
    with _connect(db_path) as conn:
        if data is None:
            conn.execute(
                "UPDATE application_runs SET status = ?, "
                "updated_at = CURRENT_TIMESTAMP, finished_at = CASE WHEN ? "
                "THEN COALESCE(finished_at, CURRENT_TIMESTAMP) ELSE finished_at "
                "END WHERE id = ?", (status, int(finished), run_id))
        else:
            conn.execute(
                "UPDATE application_runs SET status = ?, data_json = ?, "
                "updated_at = CURRENT_TIMESTAMP, finished_at = CASE WHEN ? "
                "THEN COALESCE(finished_at, CURRENT_TIMESTAMP) ELSE finished_at "
                "END WHERE id = ?",
                (status, _dumps(data), int(finished), run_id))
        conn.commit()


def add_event(db_path: str, run_id: int, event: str, detail: str = "",
              step_id: int | None = None) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            "INSERT INTO application_events (run_id, step_id, event, detail) "
            "VALUES (?, ?, ?, ?)",
            (run_id, step_id, event, detail or None))
        conn.commit()


# --------------------------------------------------------------------------
# Reads
# --------------------------------------------------------------------------

def get_run(db_path: str, run_id: int) -> dict[str, Any] | None:
    """One run with its job's title/company. The JOIN is LEFT so a run stays
    readable even after its posting was purged."""
    ensure_agent_tables(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT r.*, j.title AS job_title, j.company AS job_company "
            "FROM application_runs r LEFT JOIN jobs j ON j.id = r.job_id "
            "WHERE r.id = ?", (run_id,)).fetchone()
    return _run_row(row) if row is not None else None


def list_runs(db_path: str, status: str | None = None,
              job_id: int | None = None, limit: int = 50,
              offset: int = 0) -> tuple[list[dict[str, Any]], int]:
    """(page of runs, total matching). Newest run first."""
    ensure_agent_tables(db_path)
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("r.status = ?")
        params.append(status)
    if job_id is not None:
        clauses.append("r.job_id = ?")
        params.append(job_id)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    with _connect(db_path) as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM application_runs r {where}",
            params).fetchone()[0]
        rows = conn.execute(
            "SELECT r.*, j.title AS job_title, j.company AS job_company "
            "FROM application_runs r LEFT JOIN jobs j ON j.id = r.job_id "
            f"{where} ORDER BY r.id DESC LIMIT ? OFFSET ?",
            [*params, limit, offset]).fetchall()
    return [_run_row(r) for r in rows], int(total)


def get_steps(db_path: str, run_id: int) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM application_steps WHERE run_id = ? "
            "ORDER BY position", (run_id,)).fetchall()
    return [_step_row(r) for r in rows]


def get_step(db_path: str, step_id: int) -> dict[str, Any] | None:
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM application_steps WHERE id = ?",
                           (step_id,)).fetchone()
    return _step_row(row) if row is not None else None


def first_open_step(db_path: str, run_id: int) -> dict[str, Any] | None:
    """The next step to execute: pending, or running after a crash.

    A process that dies between start_step() and finish_step() leaves a
    step in 'running'. It must be picked up again, otherwise advance()
    skips it and can mark the whole run completed without doing the work.
    """
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM application_steps WHERE run_id = ? "
            "AND status IN ('pending', 'running') ORDER BY position LIMIT 1",
            (run_id,)).fetchone()
    return _step_row(row) if row is not None else None


# Kept under the old name for callers and tests written before the fix.
first_pending_step = first_open_step


def waiting_step(db_path: str, run_id: int) -> dict[str, Any] | None:
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM application_steps WHERE run_id = ? "
            "AND status = 'waiting_for_user' ORDER BY position LIMIT 1",
            (run_id,)).fetchone()
    return _step_row(row) if row is not None else None


def get_events(db_path: str, run_id: int,
               limit: int = 500) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM application_events WHERE run_id = ? "
            "ORDER BY id LIMIT ?", (run_id, limit)).fetchall()
    return [dict(r) for r in rows]
