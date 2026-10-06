import asyncio
import json
import re
from collections.abc import AsyncGenerator
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import IntEnum
from typing import Final, Protocol

from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.profile import Profile

UNITS: Final = ("briefing-agent.service", "platform-ui.service")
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


@dataclass(frozen=True, slots=True)
class Entry:
    cursor: str
    at: datetime
    unit: str
    priority: Priority
    message: str


class Journal(Protocol):
    async def newest(self) -> list[Entry]: ...

    async def older(self, before: str) -> list[Entry]: ...

    def follow(self, after: str | None) -> AsyncGenerator[list[Entry], None]: ...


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


def arguments(*extra: str) -> list[str]:
    units = [flag for unit in UNITS for flag in ("-u", unit)]
    return [
        "journalctl",
        "--boot",
        "--output=json",
        "--all",
        "--no-pager",
        f"--output-fields={','.join(FIELDS)}",
        *units,
        *extra,
    ]


class Journalctl:
    def __init__(self, profile: Profile) -> None:
        self._profile = profile

    async def newest(self) -> list[Entry]:
        return list(reversed(await self._read("--reverse", f"--lines={PAGE}")))

    async def older(self, before: str) -> list[Entry]:
        return list(
            reversed(
                await self._read("--reverse", f"--lines={PAGE}", f"--after-cursor={cursor(before)}")
            )
        )

    def follow(self, after: str | None) -> AsyncGenerator[list[Entry], None]:
        require(Capability.SYSTEMD, self._profile)
        start = f"--after-cursor={cursor(after)}" if after else "--lines=0"
        return self._follow(start)

    async def _follow(self, start: str) -> AsyncGenerator[list[Entry], None]:
        process = await self._spawn("--follow", start)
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

    async def _read(self, *extra: str) -> list[Entry]:
        process = await self._spawn(*extra)
        output, _ = await process.communicate()
        if process.returncode != 0:
            raise JournalError(f"journalctl exited with {process.returncode}")
        return [entry(line) for line in output.splitlines() if line]

    async def _spawn(self, *extra: str) -> asyncio.subprocess.Process:
        require(Capability.SYSTEMD, self._profile)
        try:
            return await asyncio.create_subprocess_exec(
                *arguments(*extra),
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
