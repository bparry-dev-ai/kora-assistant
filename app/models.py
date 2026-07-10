"""Pydantic request/response models — the API contract shared by every client."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

ItemType = Literal["task", "reminder", "idea", "reference", "inbox"]
Route = Literal["auto", "task", "todo", "idea", "note", "reference", "remind", "reminder", "inbox"]


class CaptureInput(BaseModel):
    text: str = Field(..., min_length=1)
    url: Optional[str] = None


class CaptureContext(BaseModel):
    timezone: Optional[str] = None


class CaptureRequest(BaseModel):
    client: str = "ios_shortcut"
    route: Route = "auto"
    input: CaptureInput
    context: CaptureContext = Field(default_factory=CaptureContext)


class CaptureResponse(BaseModel):
    status: str                       # added | saved_to_inbox
    item_id: int
    item_type: ItemType
    title: str
    area: Optional[str] = None
    message: str


class AreaCreateRequest(BaseModel):
    name: str = Field(..., min_length=1)
    display_name: Optional[str] = None
    aliases: list[str] = Field(default_factory=list)


class AreaOut(BaseModel):
    id: int
    name: str
    display_name: str
    aliases: list[str]
    created_by: str
    active: bool


class StatusResponse(BaseModel):
    ok: bool
    version: str
    llm_mode: str
    model: str
    server_time: str
    open_items: int
    inbox_items: int
    failed_queue_count: int
    areas: int
