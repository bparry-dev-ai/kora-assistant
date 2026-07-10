"""Durable storage: append-only raw/failed logs and item CRUD.

Rule #3 from the plan: the raw capture is written here *before* any LLM call, so a bad
parse or a crash can never lose a note.
"""
from __future__ import annotations

import json
import secrets
import sqlite3
import threading
from datetime import datetime
from typing import Any, Optional
from zoneinfo import ZoneInfo

from .config import config
from .db import now_iso

# JSONL appends happen from the API process and (on failure) the brief process. A
# process-local lock keeps concurrent requests within a process tidy; single-line
# appends are atomic enough at our volume for the rare cross-process case.
_append_lock = threading.Lock()


def new_raw_capture_id() -> str:
    ts = datetime.now(ZoneInfo(config.timezone)).strftime("%Y%m%d_%H%M%S")
    return f"raw_{ts}_{secrets.token_hex(2)}"


def _append_jsonl(path, record: dict[str, Any]) -> None:
    line = json.dumps(record, ensure_ascii=False)
    with _append_lock:
        config.data_dir.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()


def append_raw_capture(raw_capture_id: str, source: str, route: str, text: str,
                       metadata: Optional[dict] = None) -> None:
    """Persist the original input verbatim. Called first, always."""
    _append_jsonl(config.raw_log_path, {
        "raw_capture_id": raw_capture_id,
        "created_at": now_iso(),
        "source": source,
        "route": route,
        "raw_text": text,
        "metadata": metadata or {},
    })


def append_failed(raw_capture_id: str, reason: str, detail: str, text: str) -> None:
    """Record a capture that couldn't be classified so it's recoverable later."""
    _append_jsonl(config.failed_queue_path, {
        "raw_capture_id": raw_capture_id,
        "created_at": now_iso(),
        "reason": reason,
        "detail": detail,
        "raw_text": text,
    })


def insert_item(conn: sqlite3.Connection, *, source: str, raw_capture_id: str,
                raw_message: str, fields: dict[str, Any], area_id: Optional[int]) -> int:
    """Insert a fully-validated item in a transaction. Returns the new item id.

    `fields` holds the code-approved values (item_type, title, effort, dates, etc.).
    """
    ts = now_iso()
    cur = conn.execute(
        """INSERT INTO items (
              created_at, updated_at, source, raw_capture_id, raw_message,
              item_type, status, title, description, area_id, effort,
              estimated_duration_minutes, due_at, remind_at, priority,
              priority_reason, escalates_at, llm_confidence)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            ts, ts, source, raw_capture_id, raw_message,
            fields.get("item_type", "inbox"),
            fields.get("status", "open"),
            fields["title"],
            fields.get("description"),
            area_id,
            fields.get("effort"),
            fields.get("estimated_duration_minutes"),
            fields.get("due_at"),
            fields.get("remind_at"),
            fields.get("priority", "normal"),
            fields.get("priority_reason"),
            fields.get("escalates_at"),
            fields.get("llm_confidence"),
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


def get_item(conn: sqlite3.Connection, item_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()


def count_items(conn: sqlite3.Connection, status: Optional[str] = None,
                item_type: Optional[str] = None) -> int:
    sql, params = "SELECT COUNT(*) AS n FROM items WHERE 1=1", []
    if status:
        sql += " AND status = ?"
        params.append(status)
    if item_type:
        sql += " AND item_type = ?"
        params.append(item_type)
    return int(conn.execute(sql, params).fetchone()["n"])


def failed_queue_count() -> int:
    if not config.failed_queue_path.exists():
        return 0
    with open(config.failed_queue_path, "r", encoding="utf-8") as f:
        return sum(1 for line in f if line.strip())
