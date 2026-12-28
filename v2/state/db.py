"""SQLite journal — every decision logged, approved or rejected, and a durable
restart-safe check so a process restart can never re-fire the same closed bar twice."""
from __future__ import annotations
import sqlite3
import json
from contextlib import contextmanager
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS journal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    logged_at_utc TEXT NOT NULL,
    bar_id TEXT NOT NULL,
    direction TEXT,
    intent_json TEXT,
    approved INTEGER NOT NULL,
    decision_reason TEXT NOT NULL,
    order_id INTEGER,
    outcome TEXT DEFAULT 'pending',
    pnl REAL,
    closed_at_utc TEXT
);
CREATE INDEX IF NOT EXISTS idx_journal_bar ON journal(bar_id);
"""


@contextmanager
def get_connection(db_path: str):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def has_decision(db_path: str, bar_id: str) -> bool:
    """Durable, restart-proof — a closed M1 bar's timestamp is a stable, unique
    key, so this is the check that stops a process restart from re-evaluating
    (and re-entering) a bar it already decided on in a prior run."""
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT 1 FROM journal WHERE bar_id = ? LIMIT 1", (bar_id,)).fetchone()
    return row is not None


def log_decision(db_path: str, bar_id: str, intent, approved: bool, reason: str, order_id: int | None) -> int:
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """INSERT INTO journal (logged_at_utc, bar_id, direction, intent_json, approved, decision_reason, order_id)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                datetime.now(timezone.utc).isoformat(), bar_id,
                None if intent is None else intent.direction.value,
                None if intent is None else json.dumps(intent.__dict__, default=str),
                int(approved), reason, order_id,
            ),
        )
        return cur.lastrowid


def journal_stats(db_path: str) -> dict:
    with get_connection(db_path) as conn:
        closed = conn.execute(
            "SELECT COUNT(*) n, SUM(pnl) pnl, "
            "SUM(CASE WHEN outcome='win' THEN 1 ELSE 0 END) wins, "
            "SUM(CASE WHEN outcome='loss' THEN 1 ELSE 0 END) losses "
            "FROM journal WHERE outcome IN ('win','loss','breakeven')"
        ).fetchone()
        rejected = conn.execute("SELECT COUNT(*) n FROM journal WHERE approved=0").fetchone()
    n = closed["n"] or 0
    wins = closed["wins"] or 0
    return {
        "closed_trades": n, "wins": wins, "losses": closed["losses"] or 0,
        "win_rate_pct": round(wins / n * 100.0, 1) if n else 0.0,
        "total_pnl": round(float(closed["pnl"] or 0.0), 2),
        "rejections": rejected["n"] or 0,
    }
