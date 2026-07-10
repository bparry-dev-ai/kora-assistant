"""LLM access with two interchangeable backends.

- MOCK: a deterministic, no-network classifier so the whole pipeline runs on the Windows
  dev box and in CI without Ollama.
- OLLAMA: the real local model (qwen2.5:7b) with JSON-only output.

Both return the same raw dict shape; `classify.py` validates it. The LLM only *suggests*.
"""
from __future__ import annotations

import json
import re
from typing import Any

import httpx

from .config import config

ROUTE_TO_TYPE = {
    "task": "task", "todo": "task",
    "idea": "idea",
    "note": "reference", "reference": "reference",
    "remind": "reminder", "reminder": "reminder",
    "inbox": "inbox",
}

# Tiny keyword→area hints used only by the mock backend.
_MOCK_AREA_HINTS = {
    "dentist": "health", "doctor": "health", "gym": "health",
    "mortgage": "finance", "insurance": "finance", "invoice": "finance", "tax": "finance",
    "server": "server", "proxmox": "server", "gpu": "server", "backup": "server",
    "mum": "family", "dad": "family", "family": "family", "kids": "family",
    "meeting": "work", "email": "work", "boss": "work",
}


def _mock_classify(text: str, route: str) -> dict[str, Any]:
    lower = text.lower()

    if route != "auto":
        item_type = ROUTE_TO_TYPE.get(route, "inbox")
        confidence = 0.95
    elif re.search(r"\bremind\b|\bremember to\b", lower):
        item_type, confidence = "reminder", 0.7
    elif lower.startswith("idea") or "what if" in lower:
        item_type, confidence = "idea", 0.65
    elif "http://" in lower or "https://" in lower:
        item_type, confidence = "reference", 0.7
    else:
        item_type, confidence = "task", 0.6

    area, area_conf = None, 0.0
    for kw, a in _MOCK_AREA_HINTS.items():
        if kw in lower:
            area, area_conf = a, 0.85
            break

    words = len(text.split())
    effort = "quick" if words <= 6 else ("medium" if words <= 20 else "deep")

    title = text.strip()
    # Strip an explicit "route:" prefix from the title if present.
    title = re.sub(r"^\s*\w+:\s*", "", title) if route != "auto" else title
    title = title[:120]

    return {
        "item_type": item_type,
        "title": title,
        "description": None,
        "area": {"name": area, "confidence": area_conf} if area else {"name": None, "confidence": 0.0},
        "effort": effort,
        "estimated_duration_minutes": {"quick": 15, "medium": 45, "deep": 120}[effort],
        "due_at": None,
        "remind_at": None,
        "priority": "normal",
        "priority_reason": None,
        "confidence": confidence,
    }


def _ollama_classify(prompt: str) -> dict[str, Any]:
    """Call the local Ollama server, forcing JSON output. Raises on transport error."""
    resp = httpx.post(
        f"{config.ollama_url}/api/generate",
        json={
            "model": config.ollama_model,
            "prompt": prompt,
            "format": "json",
            "stream": False,
            "options": {"temperature": 0.1},
        },
        timeout=120.0,
    )
    resp.raise_for_status()
    body = resp.json()
    # Ollama returns the model text under "response"; it should be a JSON object string.
    return json.loads(body["response"])


def classify(text: str, route: str, prompt_template: str) -> dict[str, Any]:
    """Return the raw (unvalidated) classification dict from the active backend."""
    if config.llm_mode == "mock":
        return _mock_classify(text, route)
    prompt = prompt_template.replace("{{TEXT}}", text).replace("{{ROUTE}}", route)
    return _ollama_classify(prompt)
