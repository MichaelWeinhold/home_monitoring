import asyncio
import json
import re
from collections.abc import AsyncGenerator
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import IntEnum, StrEnum
from typing import Final, Protocol, Self
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.profile import Profile

UNITS: Final = ("briefing-agent.service", "pi-sleep.service", "platform-ui.service")
FIELDS: Final = ("MESSAGE", "PRIORITY", "UNIT", "_SYSTEMD_UNIT")
PAGE: Final = 200
BATCH: Final = 500
WINDOW: Final = 0.25
BACKLOG: Final = 2000
LINE_LIMIT: Final = 1 << 20
MESSAGE_LIMIT: Final = 4096
EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)
CURSOR: Final = re.compile(
    r"s=[0-9a-f]{32};i=[0-9a-f]{1,16};b=[0-9a-f]{32};"
    r"m=[0-9a-f]{1,16};t=[0-9a-f]{1,16};x=[0-9a-f]{1,16}"
)


class JournalError(RuntimeError):
    pass


class Priority(IntEnum):
    EMERGENCY = 0
    ALERT = 1
    CRITICAL = 2
    ERROR = 3
    WARNING = 4
    NOTICE = 5
    INFO = 6
    DEBUG = 7


class Include(StrEnum):
    SEVERE = "severe"
    MILD = "mild"


class Order(StrEnum):
    OLDEST = "oldest"
    NEWEST = "newest"


class Filter(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    unit: tuple[str, ...] = ()
    level: Priority | None = None
    include: Include = Include.SEVERE
    order: Order = Order.OLDEST
    since: datetime | None = None
    until: datetime | None = None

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
        if isinstance(value, Priority):
            return value
        if isinstance(value, str) and value.upper() in Priority.__members__:
            return Priority[value.upper()]
        raise ValueError("not a syslog level")

    @field_validator("since", "until", mode="before")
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

    def levels(self) -> tuple[Priority, ...]:
        if self.level is None:
            return tuple(Priority)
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
        return [*units, *levels, *window]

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
        return urlencode(pairs)


@dataclass(frozen=True, slots=True)
class Entry:
    cursor: str
    at: datetime
    unit: str
    priority: Priority
    message: str


class Journal(Protocol):
    async def newest(self, chosen: Filter) -> list[Entry]: ...

    async def older(self, before: str, chosen: Filter) -> list[Entry]: ...

    def follow(self, after: str | None, chosen: Filter) -> AsyncGenerator[list[Entry], None]: ...


def cursor(value: str) -> str:
    if CURSOR.fullmatch(value) is None:
        raise JournalError("not a journal cursor")
    return value


def text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(item, int) for item in value):
        return bytes(item for item in value if isinstance(item, int)).decode(
            "utf-8", errors="replace"
        )
    if isinstance(value, list) and value:
        return text(value[0])
    return ""


def priority(value: object) -> Priority:
    raw = text(value)
    if raw.isdigit() and int(raw) in Priority._value2member_map_:
        return Priority(int(raw))
    return Priority.INFO


def timestamp(value: object) -> datetime:
    raw = text(value)
    if not raw.isdigit():
        raise JournalError("a record has no realtime timestamp")
    return EPOCH + timedelta(microseconds=int(raw))


def entry(line: bytes) -> Entry:
    try:
        record: object = json.loads(line)
    except ValueError:
        raise JournalError("journalctl wrote a line that is not JSON") from None
    if not isinstance(record, dict):
        raise JournalError("journalctl wrote a record that is not an object")
    return Entry(
        cursor=cursor(text(record.get("__CURSOR"))),
        at=timestamp(record.get("__REALTIME_TIMESTAMP")),
        unit=text(record.get("UNIT")) or text(record.get("_SYSTEMD_UNIT")),
        priority=priority(record.get("PRIORITY")),
        message=text(record.get("MESSAGE"))[:MESSAGE_LIMIT],
    )


def arguments(chosen: Filter, *extra: str) -> list[str]:
    return [
        "journalctl",
        "--boot",
        "--output=json",
        "--all",
        "--no-pager",
        f"--output-fields={','.join(FIELDS)}",
        *chosen.flags(),
        *extra,
    ]


class Journalctl:
    def __init__(self, profile: Profile) -> None:
        self._profile = profile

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
        return self._follow(chosen, start)

    async def _follow(self, chosen: Filter, start: str) -> AsyncGenerator[list[Entry], None]:
        process = await self._spawn(chosen, "--follow", start)
        queue: asyncio.Queue[Entry | None] = asyncio.Queue(BACKLOG)
        reading = asyncio.create_task(pump(process, queue))
        try:
            async for batch in drain(queue):
                yield batch
            await reading
        finally:
            reading.cancel()
            with suppress(asyncio.CancelledError):
                await reading
            await stop(process)

    async def _read(self, chosen: Filter, *extra: str) -> list[Entry]:
        process = await self._spawn(chosen, *extra)
        output, _ = await process.communicate()
        if process.returncode != 0:
            raise JournalError(f"journalctl exited with {process.returncode}")
        return [entry(line) for line in output.splitlines() if line]

    async def _spawn(self, chosen: Filter, *extra: str) -> asyncio.subprocess.Process:
        require(Capability.SYSTEMD, self._profile)
        try:
            return await asyncio.create_subprocess_exec(
                *arguments(chosen, *extra),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                limit=LINE_LIMIT,
            )
        except OSError as error:
            raise CapabilityError(f"journalctl could not be started: {error}") from error


async def pump(process: asyncio.subprocess.Process, queue: asyncio.Queue[Entry | None]) -> None:
    try:
        if process.stdout is None:
            raise JournalError("journalctl has no output")
        async for line in process.stdout:
            await queue.put(entry(line))
    except JournalError:
        await queue.put(None)
        raise
    await queue.put(None)


async def drain(
    queue: asyncio.Queue[Entry | None], window: float = WINDOW
) -> AsyncGenerator[list[Entry], None]:
    loop = asyncio.get_running_loop()
    ended = False
    while not ended:
        item = await queue.get()
        deadline = loop.time() + window
        batch: list[Entry] = []
        while item is not None:
            batch.append(item)
            remaining = deadline - loop.time()
            if len(batch) >= BATCH or remaining <= 0:
                break
            try:
                item = await asyncio.wait_for(queue.get(), remaining)
            except TimeoutError:
                break
        ended = item is None
        if batch:
            yield batch


async def stop(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        with suppress(ProcessLookupError):
            process.kill()
    await process.wait()
