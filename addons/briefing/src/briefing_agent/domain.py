import enum
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class SignalKind(enum.StrEnum):
    MAIL = "mail"
    CALENDAR = "calendar"
    ALERT = "alert"


class TaskStatus(enum.StrEnum):
    OPEN = "open"
    DONE = "done"
    SNOOZED = "snoozed"
    DROPPED = "dropped"


class DraftState(enum.StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    SENT = "sent"
    DISCARDED = "discarded"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Signal(Model):
    id: str
    source: str
    kind: SignalKind
    received_at: datetime
    subject: str = ""
    body_text: str = ""
    participants: tuple[str, ...] = ()
    thread_ref: str | None = None
    raw_ref: str | None = None
    importance: int = Field(default=0, ge=0, le=100)
    urgency: int = Field(default=0, ge=0, le=100)
    actionable: bool = False


class Task(Model):
    id: str
    title: str
    notes: str = ""
    due_at: datetime | None = None
    priority: int = Field(default=0, ge=0, le=100)
    project: str | None = None
    tags: tuple[str, ...] = ()
    status: TaskStatus = TaskStatus.OPEN
    source_ref: str | None = None


class DraftReply(Model):
    id: str
    thread_ref: str
    to: tuple[str, ...]
    cc: tuple[str, ...] = ()
    subject: str
    body: str
    style_used: str
    state: DraftState = DraftState.PENDING
    provider_draft_id: str | None = None


class CalendarItem(Model):
    id: str
    title: str
    starts_at: datetime
    ends_at: datetime | None = None
    location: str | None = None


class WaitingOn(Model):
    thread_ref: str
    subject: str
    last_message_at: datetime
    participants: tuple[str, ...] = ()


class Forecast(Model):
    morning_temp_c: float
    day_min_c: float
    day_max_c: float
    precipitation_probability: int = Field(ge=0, le=100)
    will_rain: bool


class Briefing(Model):
    date: date
    weather: Forecast | None = None
    calendar_items: tuple[CalendarItem, ...] = ()
    top_tasks: tuple[Task, ...] = ()
    deadlines: tuple[Task, ...] = ()
    waiting_on: tuple[WaitingOn, ...] = ()
    pending_drafts: tuple[DraftReply, ...] = ()
    degraded: tuple[str, ...] = ()


class Command(Model):
    name: str
    args: tuple[str, ...] = ()
    chat_id: int
    message_id: int


class Button(Model):
    text: str
    callback_data: str


class Chunk(Model):
    id: str
    text: str
    source: str
    score: float
