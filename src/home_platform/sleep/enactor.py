import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Final, Protocol

from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.logging import get_logger
from home_platform.profile import Profile
from home_platform.sleep.schedule import ScheduleError, loaded, send_at

WAKEALARM: Final = Path("/sys/class/rtc/rtc0/wakealarm")
CLEARED: Final = "0"
SYNCHRONISED: Final = ("timedatectl", "show", "--property=NTPSynchronized", "--value")
HALT: Final = ("systemctl", "halt")
YES: Final = "yes"
TIMEOUT: Final = 30.0

log: Final = get_logger("home_platform.sleep")


class Decision(StrEnum):
    UNSYNCHRONISED = "the clock is not synchronised"
    AWAKE = "outside every sleep window"
    PROTECTED = "the window would cover the briefing"
    UNARMED = "the wake alarm did not take"
    UNAVAILABLE = "the host could not be asked"
    SLEEPING = "armed and halting"


class Host(Protocol):
    def synchronised(self) -> bool: ...

    def halt(self) -> None: ...


class Systemd:
    def __init__(self, profile: Profile) -> None:
        self._profile = profile

    def synchronised(self) -> bool:
        return self._run(SYNCHRONISED).strip() == YES

    def halt(self) -> None:
        self._run(HALT)

    def _run(self, command: tuple[str, ...]) -> str:
        require(Capability.SYSTEMD, self._profile)
        try:
            done = subprocess.run(
                command, capture_output=True, check=True, text=True, timeout=TIMEOUT
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise CapabilityError(f"{' '.join(command)} failed: {error}") from error
        return done.stdout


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
        try:
            return self._decide()
        except (CapabilityError, ScheduleError) as error:
            log.warning("the sleep schedule was not enacted", error=str(error))
            return Decision.UNAVAILABLE

    def _decide(self) -> Decision:
        if not self.host.synchronised():
            log.info("staying up", decision=Decision.UNSYNCHRONISED.value)
            return Decision.UNSYNCHRONISED
        schedule = loaded(self.state)
        wakes = schedule.wake_at(self.clock())
        if wakes is None:
            return self._stay(Decision.AWAKE)
        if schedule.covers(send_at(self.config)):
            return self._stay(Decision.PROTECTED)
        if not self._arm(wakes):
            return self._stay(Decision.UNARMED)
        log.warning("halting until the window ends", wakes=wakes.isoformat(timespec="minutes"))
        self.host.halt()
        return Decision.SLEEPING

    def _stay(self, decision: Decision) -> Decision:
        self._clear()
        log.info("staying up", decision=decision.value)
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
