"""Small SQLite data layer for 课堂快问.

The database is a single SQLite file that lives next to the application by
default (``data/classroom.db``).  WAL mode lets the admin page keep reading
statistics while a student submission is being written.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from constants import SURVEY_ID_ALPHABET, SURVEY_ID_LENGTH

SCHEMA = """
CREATE TABLE IF NOT EXISTS surveys (
    id            TEXT PRIMARY KEY,
    question      TEXT NOT NULL,
    kind          TEXT NOT NULL CHECK (kind IN ('text', 'single', 'multiple')),
    options_json  TEXT NOT NULL DEFAULT '[]',
    box_count     INTEGER NOT NULL DEFAULT 1 CHECK (box_count BETWEEN 1 AND 5),
    status        TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    created_at    TEXT NOT NULL,
    closed_at     TEXT
);

CREATE TABLE IF NOT EXISTS submissions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    survey_id     TEXT NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
    answers_json  TEXT NOT NULL,
    submitted_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_submissions_survey
    ON submissions (survey_id, id DESC);

PRAGMA user_version = 1;
"""


def utc_now() -> str:
    """Return a compact UTC timestamp that JavaScript can parse."""

    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def connect_db(db_path: str | Path) -> sqlite3.Connection:
    """Open an autocommit connection.

    Read-only requests can use simple SELECTs.  The submission endpoint starts
    its own ``BEGIN IMMEDIATE`` transaction so the open/closed check and the
    insert are atomic.
    """

    conn = sqlite3.connect(str(db_path), timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_db(db_path: str | Path) -> None:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect_db(db_path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
    finally:
        conn.close()


def new_survey_id(conn: sqlite3.Connection) -> str:
    """Create a short, unguessable, human-friendly survey id."""

    for _ in range(50):
        candidate = "".join(
            secrets.choice(SURVEY_ID_ALPHABET) for _ in range(SURVEY_ID_LENGTH)
        )
        exists = conn.execute(
            "SELECT 1 FROM surveys WHERE id = ?", (candidate,)
        ).fetchone()
        if exists is None:
            return candidate
    raise RuntimeError("无法生成唯一问卷编号，请稍后重试。")


def parse_options(raw: str | None) -> list[dict[str, str]]:
    try:
        options = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(options, list):
        return []
    cleaned: list[dict[str, str]] = []
    for item in options:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            cleaned.append({"id": item["id"], "text": str(item.get("text", ""))})
    return cleaned


def survey_from_row(row: sqlite3.Row) -> dict[str, Any]:
    keys = row.keys()
    survey: dict[str, Any] = {
        "id": row["id"],
        "question": row["question"],
        "kind": row["kind"],
        "options": parse_options(row["options_json"]),
        "box_count": int(row["box_count"]),
        "status": row["status"],
        "created_at": row["created_at"],
        "closed_at": row["closed_at"],
    }
    if "submission_count" in keys:
        survey["submission_count"] = int(row["submission_count"] or 0)
    if "last_submitted_at" in keys:
        survey["last_submitted_at"] = row["last_submitted_at"]
    if "last_submission_id" in keys:
        survey["last_submission_id"] = row["last_submission_id"]
    return survey


def decode_answers(raw: str) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def option_ids(options: Iterable[dict[str, str]]) -> set[str]:
    return {item["id"] for item in options}
