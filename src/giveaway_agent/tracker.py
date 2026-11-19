from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from giveaway_agent.auth import private
from giveaway_agent.plan import Category, Decision, GiveawayRef
from home_platform.validation import complaints

ENTRIES: Final = "entries.json"


class TrackerError(ValueError):
    pass


class Status(StrEnum):
    PENDING_CONFIRMATION = "pending_confirmation"
    ENTERED = "entered"
    LOST = "lost"
    WON = "won"


RANK: Final = {
    Status.PENDING_CONFIRMATION: 0,
    Status.ENTERED: 1,
    Status.LOST: 2,
    Status.WON: 3,
}
STATUS_OF: Final = {
    Category.CONFIRM_ENTRY: Status.PENDING_CONFIRMATION,
    Category.ENTERED: Status.ENTERED,
    Category.LOST: Status.LOST,
    Category.WON: Status.WON,
}


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Entry(Model):
    key: str
    sponsor: str
    prize: str
    status: Status
    first: Status
    ends_on: date | None = None
    deadline: date | None = None
    first_seen: datetime
    last_seen: datetime
    messages: tuple[str, ...] = ()


class Ledger(Model):
    entries: dict[str, Entry] = Field(default_factory=dict)
    processed: frozenset[str] = frozenset()


def merged(
    entry: Entry | None, ref: GiveawayRef, status: Status, message: str, at: datetime
) -> Entry:
    if entry is None:
        return Entry(
            key=ref.key,
            sponsor=ref.sponsor,
            prize=ref.prize,
            status=status,
            first=status,
            ends_on=ref.ends_on,
            deadline=ref.deadline,
            first_seen=at,
            last_seen=at,
            messages=(message,),
        )
    return entry.model_copy(
        update={
            "status": status if RANK[status] > RANK[entry.status] else entry.status,
            "ends_on": ref.ends_on or entry.ends_on,
            "deadline": ref.deadline or entry.deadline,
            "last_seen": max(at, entry.last_seen),
            "messages": entry.messages if message in entry.messages else (*entry.messages, message),
        }
    )


class Tracker:
    def __init__(self, directory: Path) -> None:
        self.path = directory / ENTRIES
        self.ledger = self._load()

    def _load(self) -> Ledger:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return Ledger()
        try:
            return Ledger.model_validate_json(text)
        except ValidationError as error:
            raise TrackerError(f"{self.path} is not a ledger: {complaints(error)}") from None

    def seen(self, message: str) -> bool:
        return message in self.ledger.processed

    def record(self, decision: Decision, at: datetime) -> None:
        entries = dict(self.ledger.entries)
        status = STATUS_OF.get(decision.category)
        if status is not None and decision.giveaway is not None:
            key = decision.giveaway.key
            entries[key] = merged(entries.get(key), decision.giveaway, status, decision.id, at)
        self.ledger = Ledger(entries=entries, processed=self.ledger.processed | {decision.id})
        private(self.path, self.ledger.model_dump_json(indent=2))
