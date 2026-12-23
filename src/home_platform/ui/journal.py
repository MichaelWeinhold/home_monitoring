import re
from collections.abc import AsyncGenerator, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from functools import partial
from typing import Annotated, Final, Protocol, Self
from urllib.parse import urlencode

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from home_platform import host
from home_platform.capabilities import Capability, require
from home_platform.journal.archive import earlier, sources
from home_platform.journal.follow import following, spawn
from home_platform.journal.records import (
    UNITS,
    Entry,
    JournalError,
    Priority,
    boot,
    cursor,
    entry,
    severity,
)
from home_platform.profile import Profile, layout

PAGE: Final = 200
LOOKBEHIND: Final = PAGE + 1
SEARCH: Final = 64
AROUND: Final = timedelta(minutes=2)
MINUTE: Final = timedelta(minutes=1)
DAY: Final = timedelta(days=1)
ABOUT: Final = (
    ("_SYSTEMD_UNIT", ()),
    ("UNIT", ("_SYSTEMD_CGROUP=/init.scope",)),
    ("OBJECT_SYSTEMD_UNIT", ("_UID=0",)),
    ("COREDUMP_UNIT", ("MESSAGE_ID=fc2e22bc6ee647b6b90729ab34a250b1",)),
)

Search = Annotated[str, Field(min_length=1, max_length=SEARCH, pattern=r"^[\w\x20-\x7e]+$")]


class Include(StrEnum):
    EXACT = "exact"
    SEVERE = "severe"
    MILD = "mild"

    def following(self) -> Self:
        members = list(type(self))
        return members[(members.index(self) + 1) % len(members)]


class Order(StrEnum):
    OLDEST = "oldest"
    NEWEST = "newest"


def matches(units: Sequence[str]) -> list[str]:
    flags: list[str] = []
    for field, condition in ABOUT:
        flags += ["+"] if flags else []
        flags += [*condition, *(f"{field}={unit}" for unit in units)]
    return flags


def floored(at: datetime) -> datetime:
    return at.replace(second=0, microsecond=0)


def ceiled(at: datetime) -> datetime:
    floor = floored(at)
    return floor if floor == at else floor + MINUTE


def ending(at: datetime) -> dict[str, object]:
    end = ceiled(at.astimezone())
    if end.time() == time.min:
        return {"last": (end - DAY).date()}
    return {"last": end.date(), "end": end.time()}


class Filter(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    unit: tuple[str, ...] = ()
    level: Priority | None = None
    include: Include = Include.EXACT
    order: Order = Order.OLDEST
    first: date | None = None
    last: date | None = None
    start: time | None = None
    end: time | None = None
    search: Search | None = None

    @field_validator("unit")
    @classmethod
    def known_units(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        unknown = set(value) - set(UNITS)
        if unknown or len(set(value)) != len(value):
            raise ValueError("not a set of platform units")
        return tuple(unit for unit in UNITS if unit in value)

    @field_validator("level", mode="before")
    @classmethod
    def level_by_name(cls, value: object) -> Priority | None:
        if value is None or value == "":
            return None
        return severity(value)

    @field_validator("first", "last", "start", "end", "search", mode="before")
    @classmethod
    def blank_is_unset(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def ordered_window(self) -> Self:
        if self.to_day > date.today():
            raise ValueError("the window ends in the future")
        if self.since >= self.until:
            raise ValueError("the window ends before it starts")
        return self

    @classmethod
    def around(cls, at: datetime, order: Order = Order.OLDEST) -> Self:
        start = floored((at - AROUND).astimezone())
        tomorrow = datetime.combine(date.today() + DAY, time.min).astimezone()
        closed = ending(min(at + AROUND, tomorrow))
        return cls.model_validate(
            {"order": order, "first": start.date(), "start": start.time()} | closed
        )

    @property
    def to_day(self) -> date:
        return self.last or date.today()

    @property
    def from_day(self) -> date:
        return self.first or self.to_day

    @property
    def since(self) -> datetime:
        return datetime.combine(self.from_day, self.start or time.min).astimezone()

    @property
    def until(self) -> datetime:
        if self.end is not None:
            return datetime.combine(self.to_day, self.end).astimezone()
        return datetime.combine(self.to_day + timedelta(days=1), time.min).astimezone()

    @property
    def newest_first(self) -> bool:
        return self.order is Order.NEWEST

    def cycled(self) -> Self:
        return self.model_copy(update={"include": self.include.following()})

    def levels(self) -> tuple[Priority, ...]:
        if self.level is None:
            return tuple(Priority)
        if self.include is Include.EXACT:
            return (self.level,)
        if self.include is Include.SEVERE:
            return tuple(level for level in Priority if level <= self.level)
        return tuple(level for level in Priority if level >= self.level)

    def flags(self) -> list[str]:
        units = matches(self.unit or UNITS)
        chosen = self.levels()
        levels = ["-p", f"{min(chosen)}..{max(chosen)}"] if self.level is not None else []
        window = [
            f"--since=@{int(self.since.timestamp())}",
            f"--until=@{int(self.until.timestamp())}",
        ]
        text = [f"--grep={re.escape(self.search)}", "--case-sensitive=false"] if self.search else []
        return [*units, *levels, *window, *text]

    def query(self) -> str:
        pairs = [("unit", unit) for unit in self.unit]
        if self.level is not None:
            pairs += [("level", self.level.name.lower()), ("include", self.include.value)]
        if self.newest_first:
            pairs.append(("order", self.order.value))
        pairs += [
            (name, day.isoformat())
            for name, day in (("first", self.first), ("last", self.last))
            if day
        ]
        pairs += [
            (name, at.isoformat(timespec="minutes"))
            for name, at in (("start", self.start), ("end", self.end))
            if at is not None
        ]
        if self.search is not None:
            pairs.append(("search", self.search))
        return urlencode(pairs)


class Around(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    at: AwareDatetime
    order: Order = Order.OLDEST

    @field_validator("at")
    @classmethod
    def not_ahead(cls, value: datetime) -> datetime:
        if value > datetime.now(UTC):
            raise ValueError("the instant is in the future")
        return value

    def window(self) -> Filter:
        return Filter.around(self.at, self.order)


@dataclass(frozen=True, slots=True)
class Page:
    rows: list[Entry]
    starts: frozenset[str]


def starts(rows: Sequence[Entry], previous: str | None) -> frozenset[str]:
    boots = [None if previous is None else boot(previous), *(row.boot for row in rows)]
    return frozenset(
        row.cursor
        for row, prior in zip(rows, boots, strict=False)
        if prior is not None and prior != row.boot
    )


def paged(read: list[Entry]) -> Page:
    if len(read) < LOOKBEHIND:
        return Page(read, starts(read, None))
    rows = read[1:]
    return Page(rows, starts(rows, read[0].cursor))


class Journal(Protocol):
    async def newest(self, chosen: Filter) -> list[Entry]: ...

    async def older(self, before: str, chosen: Filter) -> list[Entry]: ...

    def follow(self, after: str | None, chosen: Filter) -> AsyncGenerator[list[Entry], None]: ...

    def archived(self) -> int: ...


class Journalctl:
    def __init__(self, profile: Profile, booted: Callable[[], str] | None = None) -> None:
        self._profile = profile
        self._archive = layout(profile).journal
        self._booted = booted or partial(host.boot, profile)

    def archived(self) -> int:
        require(Capability.SYSTEMD, self._profile)
        try:
            return len(earlier(self._archive, self._booted()))
        except OSError as error:
            raise JournalError(f"the journal archive could not be listed: {error}") from error

    async def newest(self, chosen: Filter) -> list[Entry]:
        return list(reversed(await self._read(chosen, "--reverse", f"--lines={LOOKBEHIND}")))

    async def older(self, before: str, chosen: Filter) -> list[Entry]:
        return list(
            reversed(
                await self._read(
                    chosen, "--reverse", f"--lines={LOOKBEHIND}", f"--after-cursor={cursor(before)}"
                )
            )
        )

    def follow(self, after: str | None, chosen: Filter) -> AsyncGenerator[list[Entry], None]:
        require(Capability.SYSTEMD, self._profile)
        start = f"--after-cursor={cursor(after)}" if after else "--lines=0"
        return following(chosen, start)

    async def _read(self, chosen: Filter, *extra: str) -> list[Entry]:
        require(Capability.SYSTEMD, self._profile)
        process = await spawn(chosen, *extra, files=sources(self._archive, self._booted()))
        output, _ = await process.communicate()
        if process.returncode != 0:
            raise JournalError(f"journalctl exited with {process.returncode}")
        return [entry(line) for line in output.splitlines() if line]
