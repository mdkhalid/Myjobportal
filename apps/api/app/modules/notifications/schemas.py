from typing import Any, Literal

from pydantic import BaseModel, Field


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


class ChannelPref(BaseModel):
    in_app: bool = True
    email: bool = False


class NotificationPreferencesOut(BaseModel):
    channels: dict[str, ChannelPref] = Field(default_factory=dict)
    digest_frequency: Literal["off", "daily", "weekly"] = "off"
    quiet_hours_enabled: bool = False
    quiet_hours_start: int = Field(default=22, ge=0, le=23)
    quiet_hours_end: int = Field(default=8, ge=0, le=23)
    quiet_hours_timezone: str = "UTC"
    email_unsubscribed: bool = False


class NotificationPreferencesUpdate(BaseModel):
    channels: dict[str, ChannelPref] | None = None
    digest_frequency: Literal["off", "daily", "weekly"] | None = None
    quiet_hours_enabled: bool | None = None
    quiet_hours_start: int | None = Field(default=None, ge=0, le=23)
    quiet_hours_end: int | None = Field(default=None, ge=0, le=23)
    quiet_hours_timezone: str | None = Field(default=None, min_length=1, max_length=64)
    email_unsubscribed: bool | None = None
