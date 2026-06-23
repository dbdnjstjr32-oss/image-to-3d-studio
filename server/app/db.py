"""SQLite-backed job store. WAL mode so the API thread, the queue thread and
worker subprocesses can read concurrently without locking each other out."""

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Optional

from .config import settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          TEXT PRIMARY KEY,
    model_id    TEXT NOT NULL,
    status      TEXT NOT NULL,           -- queued|running|completed|failed|canceling|canceled
    stage       TEXT DEFAULT '',
    progress    REAL DEFAULT 0.0,
    message     TEXT DEFAULT '',
    error       TEXT DEFAULT '',
    params      TEXT DEFAULT '{}',       -- JSON GenerationParams
    images      TEXT DEFAULT '[]',       -- JSON list of input file names
    created_at  REAL NOT NULL,
    started_at  REAL,
    finished_at REAL
);
"""


def _connect() -> sqlite3.Connection:
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(settings.db_path, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=15000")
    return con


def init_db() -> None:
    with _connect() as con:
        con.executescript(_SCHEMA)


def _row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["params"] = json.loads(d.get("params") or "{}")
    d["images"] = json.loads(d.get("images") or "[]")
    return d


def create_job(job_id: str, model_id: str, params: dict, images: list[str]) -> dict:
    with _connect() as con:
        con.execute(
            "INSERT INTO jobs (id, model_id, status, params, images, created_at)"
            " VALUES (?, ?, 'queued', ?, ?, ?)",
            (job_id, model_id, json.dumps(params), json.dumps(images), time.time()),
        )
    return get_job(job_id)  # type: ignore[return-value]


def get_job(job_id: str) -> Optional[dict]:
    with _connect() as con:
        row = con.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _row_to_dict(row) if row else None


def list_jobs(limit: int = 200) -> list[dict]:
    with _connect() as con:
        rows = con.execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [_row_to_dict(r) for r in rows]


def next_queued_job() -> Optional[dict]:
    with _connect() as con:
        row = con.execute(
            "SELECT * FROM jobs WHERE status = 'queued' ORDER BY created_at LIMIT 1"
        ).fetchone()
    return _row_to_dict(row) if row else None


def update_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k} = ?" for k in fields)
    with _connect() as con:
        con.execute(f"UPDATE jobs SET {cols} WHERE id = ?", (*fields.values(), job_id))


def delete_job(job_id: str) -> None:
    with _connect() as con:
        con.execute("DELETE FROM jobs WHERE id = ?", (job_id,))


def job_dir(job_id: str) -> Path:
    return settings.jobs_dir / job_id
