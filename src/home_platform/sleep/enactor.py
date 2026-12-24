import asyncio
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Final, Protocol

from home_platform.boots.recorder import halting, recorded, staying
from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.clock import synchronised
from home_platform.commands import ask
from home_platform.journal.markers import Marker
from home_platform.logging import get_logger
from home_platform.profile import Profile
from home_platform.readiness import Keepalive
from home_platform.sleep.schedule import LEAD, TICK, ScheduleError, awake_at, loaded

WAKEALARM: Final = Path("/sys/class/rtc/rtc0/wakealarm")
CLEARED: Final = "0"
HALT: Final = ("systemctl", "halt")
PERIOD: Final = TICK.total_seconds()
SETTLE: Final = 1.0

log: Final = get_logger("home_platform.sleep")


class Decision(StrEnum):
    UNSYNCHRONISED = "the clock is not synchronised"
    AWAKE = "outside every sleep window"
    PROTECTED = "the window would cover a time in [sleep] awake_at"
    IMMINENT = "the wake is less than 5 minutes away"
    UNARMED = "the wake alarm did not take"
    UNAVAILABLE = "the host could not be asked"
    SLEEPING = "armed and halting"


@dataclass(frozen=True, slots=True)
class Outcome:
    decision: Decision
    error: str | None = None


class Host(Protocol):
    def synchronised(self) -> bool: ...

    def intend(self, wakes: datetime) -> None: ...

    def stay(self) -> None: ...

    def halt(self) -> None: ...


class Systemd:
    def __init__(self, profile: Profile) -> None:
        self._profile = profile

    def synchronised(self) -> bool:
        return synchronised(self._profile)

    def intend(self, wakes: datetime) -> None:
        recorded(lambda: halting(self._profile, wakes))

    def stay(self) -> None:
        recorded(lambda: staying(self._profile))

    def halt(self) -> None:
        ask(self._profile, HALT)


def local() -> datetime:
    return datetime.now()


def epoch(moment: datetime) -> int:
    return int(time.mktime(moment.timetuple()))


@dataclass(frozen=True, slots=True)
class Enactor:
    profile: Profile
    state: Path
    config: Path
    host: Host
    alarm: Path = WAKEALARM
    clock: Callable[[], datetime] = field(default=local)

    def tick(self) -> Decision:
        return self.decide().decision

    def decide(self) -> Outcome:
        try:
            return Outcome(self._decide())
        except (CapabilityError, ScheduleError) as error:
            return Outcome(Decision.UNAVAILABLE, str(error))

    def _decide(self) -> Decision:
        if not self.host.synchronised():
            return Decision.UNSYNCHRONISED
        schedule = loaded(self.state)
        now = self.clock()
        wakes = schedule.wake_at(now)
        if wakes is None:
            return self._stay(Decision.AWAKE)
        if schedule.covered(awake_at(self.config)):
            return self._stay(Decision.PROTECTED)
        if wakes - now < LEAD:
            return self._stay(Decision.IMMINENT)
        if not self._arm(wakes):
            return self._stay(Decision.UNARMED)
        log.warning(Marker.HALTING, wakes=wakes.isoformat(timespec="minutes"))
        self.host.intend(wakes)
        self.host.halt()
        return Decision.SLEEPING

    def _stay(self, decision: Decision) -> Decision:
        self._clear()
        self.host.stay()
        return decision

    def _arm(self, wakes: datetime) -> bool:
        at = epoch(wakes)
        if at <= epoch(self.clock()):
            log.error("the wake time is not in the future", wakes=wakes.isoformat())
            return False
        self._clear()
        self._write(str(at))
        back = self._read()
        if back.isdigit() and int(back) == at:
            return True
        log.error("the wake alarm read back as something else", armed=back, wanted=at)
        return False

    def _clear(self) -> None:
        if self._read():
            self._write(CLEARED)

    def _read(self) -> str:
        require(Capability.PI_HARDWARE, self.profile)
        try:
            return self.alarm.read_text(encoding="ascii").strip()
        except OSError as error:
            raise CapabilityError(f"{self.alarm} could not be read: {error}") from error

    def _write(self, value: str) -> None:
        require(Capability.PI_HARDWARE, self.profile)
        try:
            self.alarm.write_text(f"{value}\n", encoding="ascii")
        except OSError as error:
            raise CapabilityError(f"{self.alarm} refused {value}: {error}") from error


def pause(now: float) -> float:
    return PERIOD - now % PERIOD + SETTLE


def report(outcome: Outcome) -> None:
    if outcome.decision is Decision.SLEEPING:
        return
    if outcome.error is not None:
        log.warning("the sleep schedule was not enacted", error=outcome.error)
        return
    log.info("staying up", decision=outcome.decision.value)


@dataclass(slots=True)
class Vigil:
    enactor: Enactor
    keepalive: Keepalive = field(default_factory=Keepalive)
    wall: Callable[[], float] = time.time
    last: Outcome | None = None

    def once(self) -> Outcome:
        outcome = self.enactor.decide()
        if outcome != self.last:
            report(outcome)
        self.last = outcome
        return outcome

    async def run(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            self.once()
            self.keepalive.beat()
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), pause(self.wall()))
