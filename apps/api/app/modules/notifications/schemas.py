from typing import Any

from pydantic import BaseModel


class NotificationOut(BaseModel):
    id: str
    type: str
    title: str
    body: str | None = None
    payload: dict[str, Any] = {}
    read_at: str | None = None
    created_at: str | None = None


class NotificationPageOut(BaseModel):
    items: list[NotificationOut]
    next_cursor: str | None = None
    has_more: bool = False


class MarkReadRequest(BaseModel):
    ids: list[str] = []
