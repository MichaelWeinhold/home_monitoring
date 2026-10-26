import re
from collections.abc import AsyncGenerator
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Final, Protocol, Self
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from home_platform.capabilities import Capability, require
from home_platform.journal.archive import boots, sources
from home_platform.journal.follow import following, spawn
from home_platform.journal.records import (
    UNITS,
    Entry,
    JournalError,
    Priority,
    cursor,
    entry,
    severity,
)
from home_platform.profile import Profile, layout

PAGE: Final = 200
SEARCH: Final = 64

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


class Filter(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    unit: tuple[str, ...] = ()
    level: Priority | None = None
    include: Include = Include.EXACT
    order: Order = Order.OLDEST
    since: datetime | None = None
    until: datetime | None = None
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

    @field_validator("since", "until", "search", mode="before")
    @classmethod
    def blank_is_unset(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("since", "until")
    @classmethod
    def aware(cls, value: datetime | None) -> datetime | None:
        if value is None or value.tzinfo is not None:
            return value
        return value.astimezone()

    @model_validator(mode="after")
    def ordered_window(self) -> Self:
        if self.since and self.until and self.since > self.until:
            raise ValueError("since is after until")
        return self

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
        units = [flag for unit in self.unit or UNITS for flag in ("-u", unit)]
        chosen = self.levels()
        levels = ["-p", f"{min(chosen)}..{max(chosen)}"] if self.level is not None else []
        window = [
            f"--{name}=@{int(at.timestamp())}"
            for name, at in (("since", self.since), ("until", self.until))
            if at is not None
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
            (name, at.isoformat(timespec="minutes"))
            for name, at in (("since", self.since), ("until", self.until))
            if at is not None
        ]
        if self.search is not None:
            pairs.append(("search", self.search))
        return urlencode(pairs)


class Journal(Protocol):
    async def newest(self, chosen: Filter) -> list[Entry]: ...

    async def older(self, before: str, chosen: Filter) -> list[Entry]: ...

    def follow(self, after: str | None, chosen: Filter) -> AsyncGenerator[list[Entry], None]: ...

    def archived(self) -> int: ...


class Journalctl:
    def __init__(self, profile: Profile) -> None:
        self._profile = profile
        self._archive = layout(profile).journal

    def archived(self) -> int:
        require(Capability.SYSTEMD, self._profile)
        try:
            return len(boots(self._archive))
        except OSError as error:
            raise JournalError(f"the journal archive could not be listed: {error}") from error

    async def newest(self, chosen: Filter) -> list[Entry]:
        return list(reversed(await self._read(chosen, "--reverse", f"--lines={PAGE}")))

    async def older(self, before: str, chosen: Filter) -> list[Entry]:
        return list(
            reversed(
                await self._read(
                    chosen, "--reverse", f"--lines={PAGE}", f"--after-cursor={cursor(before)}"
                )
            )
        )

    def follow(self, after: str | None, chosen: Filter) -> AsyncGenerator[list[Entry], None]:
        require(Capability.SYSTEMD, self._profile)
        start = f"--after-cursor={cursor(after)}" if after else "--lines=0"
        return following(chosen, start)

    async def _read(self, chosen: Filter, *extra: str) -> list[Entry]:
        require(Capability.SYSTEMD, self._profile)
        process = await spawn(chosen, *extra, files=sources(self._archive))
        output, _ = await process.communicate()
        if process.returncode != 0:
            raise JournalError(f"journalctl exited with {process.returncode}")
        return [entry(line) for line in output.splitlines() if line]
