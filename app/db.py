"""SQLite access: connection factory, WAL, and schema initialization.

The database is the current working state. All writes go through code in this module
and `storage.py` — the LLM never touches it directly.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS areas (
  id           INTEGER PRIMARY KEY,
  name         TEXT NOT NULL UNIQUE,
  display_name TEXT NOT NULL,
  aliases      TEXT NOT NULL DEFAULT '[]',
  created_by   TEXT NOT NULL DEFAULT 'seed',
  created_at   TEXT NOT NULL,
  active       INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS items (
  id            INTEGER PRIMARY KEY,
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL,
  source        TEXT NOT NULL,
  raw_capture_id TEXT NOT NULL,
  raw_message   TEXT NOT NULL,
  item_type     TEXT NOT NULL DEFAULT 'inbox',
  status        TEXT NOT NULL DEFAULT 'open',
  title         TEXT NOT NULL,
  description   TEXT,
  area_id       INTEGER REFERENCES areas(id),
  effort        TEXT,
  estimated_duration_minutes INTEGER,
  due_at        TEXT,
  remind_at     TEXT,
  priority      TEXT NOT NULL DEFAULT 'normal',
  priority_reason TEXT,
  escalates_at  TEXT,
  llm_confidence REAL,
  times_shown_in_brief INTEGER NOT NULL DEFAULT 0,
  last_seen_in_brief_at TEXT,
  done_at       TEXT,
  archived_at   TEXT
);

CREATE INDEX IF NOT EXISTS idx_items_status ON items(status);
CREATE INDEX IF NOT EXISTS idx_items_due ON items(due_at);
"""


def now_iso() -> str:
    """Current local time (configured tz) as an ISO 8601 string."""
    return datetime.now(ZoneInfo(config.timezone)).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    """Open a connection with WAL + foreign keys + row access by column name."""
    config.data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.db_path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


def init_db() -> None:
    """Create tables and directories if they don't exist. Idempotent."""
    config.data_dir.mkdir(parents=True, exist_ok=True)
    config.backups_dir.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.commit()
