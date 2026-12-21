import asyncio
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from home_platform.bus.contracts import (
    Notification,
    ServiceState,
    notification,
)
from home_platform.bus.port import Bus
from home_platform.bus.topics import BusError
from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.journal.follow import following
from home_platform.journal.markers import Marker
from home_platform.journal.records import Entry, JournalError, Priority
from home_platform.logging import get_logger
from home_platform.notify.rules import Rule, Rules, loaded
from home_platform.presence import announce
from home_platform.profile import Profile
from home_platform.readiness import Keepalive
from home_platform.sentinel.boots import Boots
from home_platform.sentinel.restarts import WATCHED, Restarts, Units
from home_platform.sentinel.state import ResumeError, UnwritableError, booted, resumed, write
from home_platform.sentinel.timers import TIMED, Timers
from home_platform.sentinel.watch import SERVICE, Levels, Watcher
from home_platform.systemd import UnitError, show

INTERVAL: Final = 30.0
FROM_START: Final = "--lines=all"
FROM_NOW: Final = "--lines=0"

log: Final = get_logger("home_platform.sentinel")


def now_utc() -> datetime:
    return datetime.now(UTC)


def detail_of(rules: Rules) -> str:
    if not rules.allowed:
        return "nothing is allowed to notify"
    return f"watching the journal at {rules.level.name.lower()} and worse"


@dataclass(slots=True)
class Sentinel:
    bus: Bus
    profile: Profile
    rules: Path
    resume: Path
    boots: Boots
    watcher: Watcher = field(default_factory=Watcher)
    restarts: Restarts = field(default_factory=Restarts)
    timers: Timers = field(default_factory=Timers)
    keepalive: Keepalive = field(default_factory=Keepalive)
    units: Units = show
    clock: Callable[[], datetime] = now_utc
    interval: float = INTERVAL
    checked: datetime | None = None
    cursor: str | None = None
    level: Priority | None = None
    fresh: bool = False
    unwritable: bool = False

    async def run(self, stop: asyncio.Event, started: Callable[[], None] = lambda: None) -> None:
        require(Capability.SYSTEMD, self.profile)
        boot = booted()
        while not stop.is_set():
            current = loaded(self.rules)
            await self._tick(current, boot)
            await self._announce(ServiceState.ONLINE, detail_of(current))
            try:
                await self._watch(current, boot, stop, started)
            except (BusError, JournalError, CapabilityError, ResumeError) as error:
                log.error("the journal watch stopped", reason=str(error))
                await self._announce(ServiceState.DEGRADED, str(error))
                await self._pause(stop)

    async def _watch(
        self,
        current: Rules,
        boot: str,
        stop: asyncio.Event,
        started: Callable[[], None],
    ) -> None:
        batches: asyncio.Queue[list[Entry] | None] = asyncio.Queue()
        reading = asyncio.create_task(self._pump(current, boot, batches, started))
        try:
            while not stop.is_set():
                batch = await self._next(batches)
                if batch is None:
                    await reading
                    log.info("journalctl ended, so the watch starts again")
                    await self._pause(stop)
                    return
                for record in batch:
                    await self._record(record, current)
                await self._publish(self.watcher.due(self.clock()))
                await self._tick(current, boot)
                if loaded(self.rules) != current:
                    log.info("the notification rules changed, so the watch restarts")
                    return
        finally:
            reading.cancel()
            with suppress(asyncio.CancelledError):
                await reading

    async def _pump(
        self,
        current: Rules,
        boot: str,
        batches: asyncio.Queue[list[Entry] | None],
        started: Callable[[], None],
    ) -> None:
        start = self._start(current, boot)
        try:
            async for batch in following(Levels(current.level), start, started=started):
                await batches.put(batch)
        finally:
            batches.put_nowait(None)

    def _start(self, current: Rules, boot: str) -> str:
        if self.level is not None and self.level != current.level:
            self.fresh = True
        self.level = current.level
        if self.fresh:
            return FROM_NOW
        after = self.cursor or resumed(self.resume, boot)
        return f"--after-cursor={after}" if after else FROM_START

    async def _next(self, batches: asyncio.Queue[list[Entry] | None]) -> list[Entry] | None:
        try:
            return await asyncio.wait_for(batches.get(), self.interval)
        except TimeoutError:
            return []

    async def _tick(self, current: Rules, boot: str) -> None:
        self.keepalive.beat()
        now = self.clock()
        if self.checked is not None and (now - self.checked).total_seconds() < self.interval:
            return
        self.checked = now
        for found in self.boots.observe(boot, now):
            allowed = [found.message] if current.permits(found.rule) else []
            await self._send(Marker.UNEXPECTED_BOOT, found.message, allowed)
        try:
            observed = await self.units(self.profile, (*WATCHED, *TIMED))
        except (UnitError, CapabilityError) as error:
            log.error("the platform units could not be read", reason=str(error))
            return
        await self._raise(
            current,
            Rule.RESTARTS,
            self.restarts.observe(observed, now),
            now,
            Marker.UNIT_RESTARTED,
        )
        await self._raise(
            current,
            Rule.TIMERS,
            self.timers.observe(observed, now),
            now,
            Marker.TIMER_SILENT,
        )

    async def _raise(
        self, current: Rules, rule: Rule, messages: list[Notification], now: datetime, event: Marker
    ) -> None:
        for message in messages:
            allowed = self.watcher.send(message, now) if current.permits(rule) else []
            await self._send(event, message, allowed)

    async def _record(self, record: Entry, current: Rules) -> None:
        if current.notifies(record.priority):
            await self._publish(self.watcher.observe(record, self.clock()))
        self.cursor = record.cursor
        self.fresh = False
        self._keep(record.cursor)

    def _keep(self, cursor: str) -> None:
        try:
            write(self.resume, cursor)
        except UnwritableError as error:
            if not self.unwritable:
                log.error(
                    "the journal cursor could not be written, so it is held in memory",
                    reason=str(error),
                )
            self.unwritable = True
            return
        if self.unwritable:
            log.info("the journal cursor is written again")
        self.unwritable = False

    async def _publish(self, messages: list[Notification]) -> None:
        for message in messages:
            await self._send(Marker.JOURNAL_FAULT, message, [message])

    async def _send(
        self, event: Marker, message: Notification, allowed: list[Notification]
    ) -> None:
        sent = False
        try:
            for each in allowed:
                await self.bus.publish(notification(SERVICE), each)
            sent = bool(allowed)
        finally:
            log.warning(event, title=message.title, sent=sent)

    async def _announce(self, state: ServiceState, detail: str) -> None:
        with suppress(BusError):
            await announce(self.bus, SERVICE, state, detail)

    async def _pause(self, stop: asyncio.Event) -> None:
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), self.interval)
