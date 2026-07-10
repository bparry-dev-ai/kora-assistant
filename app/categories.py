"""Area (category) resolution and dynamic creation.

The LLM *proposes* an area name and confidence; this module *decides* whether it maps
to an existing area (exact / alias / fuzzy match) or gets created. This is the guardrail
that stops "family" / "Family" / "family stuff" from becoming three areas.
"""
from __future__ import annotations

import json
import re
import sqlite3
from difflib import SequenceMatcher
from typing import Optional

from .db import now_iso

# Confidence at/above which a brand-new area is auto-created; below, the item stays
# in the default inbox area for later triage.
AUTO_CREATE_CONFIDENCE = 0.80
# String similarity at/above which a proposed name is treated as an existing area.
FUZZY_MATCH_THRESHOLD = 0.86

DEFAULT_AREA = "inbox"


def normalize(name: str) -> str:
    """Lowercase, trim, collapse whitespace, strip surrounding punctuation."""
    n = name.strip().lower()
    n = re.sub(r"[^\w\s-]", "", n)
    n = re.sub(r"\s+", " ", n)
    return n.strip()


def _row_aliases(row: sqlite3.Row) -> list[str]:
    try:
        return list(json.loads(row["aliases"]))
    except (ValueError, TypeError):
        return []


def list_areas(conn: sqlite3.Connection, active_only: bool = True) -> list[sqlite3.Row]:
    sql = "SELECT * FROM areas"
    if active_only:
        sql += " WHERE active = 1"
    sql += " ORDER BY name"
    return conn.execute(sql).fetchall()


def get_area_by_name(conn: sqlite3.Connection, name: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM areas WHERE name = ?", (normalize(name),)).fetchone()


def create_area(
    conn: sqlite3.Connection,
    name: str,
    display_name: Optional[str] = None,
    aliases: Optional[list[str]] = None,
    created_by: str = "user",
) -> sqlite3.Row:
    """Insert an area (or return the existing one if the normalized name already exists)."""
    norm = normalize(name)
    if not norm:
        raise ValueError("Area name is empty after normalization.")
    existing = get_area_by_name(conn, norm)
    if existing is not None:
        return existing
    conn.execute(
        """INSERT INTO areas (name, display_name, aliases, created_by, created_at, active)
           VALUES (?, ?, ?, ?, ?, 1)""",
        (
            norm,
            display_name or name.strip().title(),
            json.dumps([normalize(a) for a in (aliases or [])]),
            created_by,
            now_iso(),
        ),
    )
    conn.commit()
    return get_area_by_name(conn, norm)  # type: ignore[return-value]


def resolve_area(
    conn: sqlite3.Connection, proposed_name: Optional[str], confidence: float
) -> sqlite3.Row:
    """Map an LLM-proposed area to a concrete area row, creating it only when safe.

    Order: exact name → alias → fuzzy → auto-create (if confident) → default inbox.
    Always returns a real row (the default `inbox` area is guaranteed by seeding).
    """
    default = get_area_by_name(conn, DEFAULT_AREA)
    if not proposed_name or not normalize(proposed_name):
        return default  # type: ignore[return-value]

    norm = normalize(proposed_name)
    areas = list_areas(conn)

    # 1. exact name
    for a in areas:
        if a["name"] == norm:
            return a
    # 2. alias
    for a in areas:
        if norm in _row_aliases(a):
            return a
    # 3. fuzzy against names and aliases
    best, best_score = None, 0.0
    for a in areas:
        for candidate in [a["name"], *_row_aliases(a)]:
            score = SequenceMatcher(None, norm, candidate).ratio()
            if score > best_score:
                best, best_score = a, score
    if best is not None and best_score >= FUZZY_MATCH_THRESHOLD:
        return best
    # 4. auto-create when the model is confident
    if confidence >= AUTO_CREATE_CONFIDENCE:
        return create_area(conn, proposed_name, created_by="llm")
    # 5. fall back to inbox
    return default  # type: ignore[return-value]
