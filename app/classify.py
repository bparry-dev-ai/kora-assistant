"""Turn raw text into validated, code-approved item fields.

Flow: call the LLM (with one retry) → validate every field against allowed values →
normalize dates. Anything the model gets wrong is corrected or rejected here; the DB
only ever sees values this module approves.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import dateparser

from . import llm

VALID_ITEM_TYPES = {"task", "reminder", "idea", "reference", "inbox"}
VALID_EFFORT = {"quick", "medium", "deep"}
VALID_PRIORITY = {"low", "normal", "high", "urgent"}

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "classify_capture.txt"


class ClassificationError(Exception):
    """Raised when the model output can't be salvaged into a valid item."""


@lru_cache(maxsize=1)
def _prompt_template() -> str:
    try:
        return _PROMPT_PATH.read_text(encoding="utf-8")
    except OSError:
        return ""  # MOCK mode doesn't need a template.


def _parse_date(value: Optional[str], timezone: str) -> Optional[str]:
    if not value:
        return None
    dt = dateparser.parse(
        value,
        settings={"TIMEZONE": timezone, "RETURN_AS_TIMEZONE_AWARE": True,
                  "PREFER_DATES_FROM": "future"},
    )
    return dt.isoformat(timespec="seconds") if dt else None


def _validate(raw: dict[str, Any], timezone: str) -> tuple[dict[str, Any], Optional[str], float]:
    """Coerce a raw LLM dict into approved fields. Returns (fields, area_name, area_conf)."""
    title = (raw.get("title") or "").strip()
    if not title:
        raise ClassificationError("empty title")

    item_type = raw.get("item_type")
    if item_type not in VALID_ITEM_TYPES:
        item_type = "inbox"

    effort = raw.get("effort")
    if effort not in VALID_EFFORT:
        effort = None

    priority = raw.get("priority")
    if priority not in VALID_PRIORITY:
        priority = "normal"

    duration = raw.get("estimated_duration_minutes")
    if not isinstance(duration, int) or duration <= 0:
        duration = None

    area = raw.get("area") or {}
    area_name = area.get("name") if isinstance(area, dict) else None
    try:
        area_conf = float(area.get("confidence", 0.0)) if isinstance(area, dict) else 0.0
    except (TypeError, ValueError):
        area_conf = 0.0

    try:
        confidence = float(raw.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0

    fields = {
        "item_type": item_type,
        "title": title[:200],
        "description": (raw.get("description") or None),
        "effort": effort,
        "estimated_duration_minutes": duration,
        "due_at": _parse_date(raw.get("due_at"), timezone),
        "remind_at": _parse_date(raw.get("remind_at"), timezone),
        "priority": priority,
        "priority_reason": (raw.get("priority_reason") or None),
        "escalates_at": _parse_date(raw.get("escalates_at"), timezone),
        "llm_confidence": confidence,
        "status": "open",
    }
    return fields, area_name, area_conf


def classify_capture(text: str, route: str, timezone: str
                     ) -> tuple[dict[str, Any], Optional[str], float]:
    """Classify with one retry. Raises ClassificationError if both attempts fail."""
    last_err: Optional[Exception] = None
    for _ in range(2):
        try:
            raw = llm.classify(text, route, _prompt_template())
            return _validate(raw, timezone)
        except Exception as exc:  # transport error, bad JSON, or validation failure
            last_err = exc
    raise ClassificationError(str(last_err))
