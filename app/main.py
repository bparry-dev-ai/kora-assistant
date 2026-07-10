"""Kora FastAPI app — the one HTTP surface every client shares.

Session-1 endpoints: /status, /capture, /categories. More (/brief, /done) land later.
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from . import __version__, classify, storage
from .auth import require_token
from .categories import create_area, list_areas, resolve_area
from .config import config
from .db import connect, init_db, now_iso
from .models import (
    AreaCreateRequest,
    AreaOut,
    CaptureRequest,
    CaptureResponse,
    StatusResponse,
)

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Kora", version=__version__, lifespan=lifespan)


def _area_out(row) -> AreaOut:
    try:
        aliases = list(json.loads(row["aliases"]))
    except (ValueError, TypeError):
        aliases = []
    return AreaOut(
        id=row["id"], name=row["name"], display_name=row["display_name"],
        aliases=aliases, created_by=row["created_by"], active=bool(row["active"]),
    )


@app.get("/status", response_model=StatusResponse)
def status(_: None = Depends(require_token)) -> StatusResponse:
    with connect() as conn:
        open_items = storage.count_items(conn, status="open")
        inbox_items = storage.count_items(conn, item_type="inbox", status="open")
        areas = len(list_areas(conn))
    return StatusResponse(
        ok=True,
        version=__version__,
        llm_mode=config.llm_mode,
        model=config.ollama_model if config.llm_mode == "ollama" else "mock",
        server_time=now_iso(),
        open_items=open_items,
        inbox_items=inbox_items,
        failed_queue_count=storage.failed_queue_count(),
        areas=areas,
    )


@app.post("/capture", response_model=CaptureResponse)
def capture(req: CaptureRequest, _: None = Depends(require_token)) -> CaptureResponse:
    text = req.input.text.strip()
    tz = req.context.timezone or config.timezone

    # 1. Raw first — never lose a note.
    raw_id = storage.new_raw_capture_id()
    storage.append_raw_capture(raw_id, req.client, req.route, text)

    with connect() as conn:
        # 2. Classify (with retry). On total failure, fall back to an inbox item.
        try:
            fields, area_name, area_conf = classify.classify_capture(text, req.route, tz)
            status_word = "added"
        except classify.ClassificationError as exc:
            storage.append_failed(raw_id, "classification_failed", str(exc), text)
            fields = {"item_type": "inbox", "title": text[:200], "status": "open",
                      "priority": "normal", "llm_confidence": 0.0}
            area_name, area_conf = None, 0.0
            status_word = "saved_to_inbox"

        # 3. Resolve area (code decides create/reuse/default).
        area_row = resolve_area(conn, area_name, area_conf)

        # 4. Persist the item.
        item_id = storage.insert_item(
            conn, source=req.client, raw_capture_id=raw_id, raw_message=text,
            fields=fields, area_id=area_row["id"],
        )

    area_label = area_row["display_name"]
    return CaptureResponse(
        status=status_word,
        item_id=item_id,
        item_type=fields["item_type"],
        title=fields["title"],
        area=area_row["name"],
        message=f"Added {fields['item_type']} under {area_label}."
        if status_word == "added"
        else f"Couldn't classify that — saved to {area_label} for review.",
    )


@app.get("/categories", response_model=list[AreaOut])
def get_categories(_: None = Depends(require_token)) -> list[AreaOut]:
    with connect() as conn:
        return [_area_out(r) for r in list_areas(conn)]


@app.post("/categories", response_model=AreaOut)
def post_category(req: AreaCreateRequest, _: None = Depends(require_token)) -> AreaOut:
    with connect() as conn:
        row = create_area(
            conn, name=req.name, display_name=req.display_name,
            aliases=req.aliases, created_by="user",
        )
        return _area_out(row)
