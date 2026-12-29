"""SQLite persistence for experiment runs and live sessions metadata."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = Path(os.environ.get("TRUSTCHAIN_RESULTS_DIR", ROOT / "results"))
API_DIR = RESULTS_DIR / "api"
RUNS_DIR = API_DIR / "runs"
DB_PATH = Path(os.environ.get("TRUSTCHAIN_DB", API_DIR / "trustchain.db"))

_LOCK = threading.RLock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    scenario TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    config_json TEXT NOT NULL,
    seeds_json TEXT,
    software_version TEXT,
    total_runs INTEGER DEFAULT 0,
    completed_runs INTEGER DEFAULT 0,
    progress REAL DEFAULT 0,
    results_csv TEXT,
    results_json TEXT,
    metadata_json TEXT,
    log_path TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS live_sessions (
    id TEXT PRIMARY KEY,
    scenario TEXT NOT NULL,
    created_at TEXT NOT NULL,
    config_json TEXT NOT NULL,
    status TEXT
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _LOCK:
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        with _connect() as conn:
            conn.executescript(_SCHEMA)
            conn.commit()


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    for k in ("config_json", "seeds_json", "metadata_json"):
        if d.get(k):
            try:
                d[k[:-5]] = json.loads(d[k])
            except Exception:
                d[k[:-5]] = d[k]
    return d


def create_run(
    run_id: str,
    scenario: str,
    config: dict,
    seeds: list[int],
    total_runs: int,
    software_version: str,
    log_path: str | None = None,
) -> dict:
    init_db()
    now = utc_now()
    with _LOCK, _connect() as conn:
        conn.execute(
            """INSERT INTO runs(id, scenario, status, created_at, config_json, seeds_json,
                   software_version, total_runs, completed_runs, progress, log_path)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, scenario, "queued", now, json.dumps(config), json.dumps(seeds),
             software_version, int(total_runs), 0, 0.0, log_path),
        )
        conn.commit()
    return get_run(run_id)  # type: ignore[return-value]


_ALLOWED_UPDATE = {
    "status", "started_at", "finished_at", "completed_runs", "progress",
    "results_csv", "results_json", "metadata_json", "error", "log_path", "total_runs",
}


def update_run(run_id: str, **fields) -> None:
    clean = {k: v for k, v in fields.items() if k in _ALLOWED_UPDATE}
    if not clean:
        return
    for k in ("metadata_json",):
        if k in clean and not isinstance(clean[k], (str, type(None))):
            clean[k] = json.dumps(clean[k])
    cols = ", ".join(f"{k} = ?" for k in clean)
    vals = list(clean.values()) + [run_id]
    with _LOCK, _connect() as conn:
        conn.execute(f"UPDATE runs SET {cols} WHERE id = ?", vals)
        conn.commit()


def get_run(run_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    return _row_to_dict(row)


def list_runs(
    scenario: str | None = None,
    status: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if scenario:
        clauses.append("scenario = ?")
        params.append(scenario)
    if status:
        clauses.append("status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM runs {where} ORDER BY created_at DESC LIMIT ?",
            params + [int(limit)],
        ).fetchall()
    return [_row_to_dict(r) for r in rows]  # type: ignore[misc]


def delete_run(run_id: str) -> bool:
    with _LOCK, _connect() as conn:
        cur = conn.execute("DELETE FROM runs WHERE id = ?", (run_id,))
        conn.commit()
        return cur.rowcount > 0


def upsert_live_session(session_id: str, scenario: str, config: dict, status: str) -> None:
    init_db()
    with _LOCK, _connect() as conn:
        conn.execute(
            """INSERT INTO live_sessions(id, scenario, created_at, config_json, status)
               VALUES (?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET status=excluded.status""",
            (session_id, scenario, utc_now(), json.dumps(config), status),
        )
        conn.commit()
