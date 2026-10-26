import json
import re
import subprocess
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Protocol

from home_platform import clock as system_clock
from home_platform import host
from home_platform.boots.ledger import Clock, LedgerError, Route, Rtc
from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.journal.archive import TIMEOUT, Boot
from home_platform.journal.records import EPOCH, JournalError, text, timestamp
from home_platform.logging import get_logger
from home_platform.profile import Profile

SHUTDOWN: Final = "9e7066279dc8403da79ce4b1a69064b2"
POWER_KEY: Final = "b72ea4a2881545a0b50e200e55b9b071"
ROUTES: Final = (("halt", Route.HALT), ("reboot", Route.REBOOT), ("power off", Route.POWEROFF))
RTC: Final = re.compile(r"rpi-rtc\b.*setting system clock to \S+ UTC \((\d+)\)")
ADVANCED: Final = "System time advanced to timestamp"
TRUSTED_FROM: Final = datetime(2000, 1, 1, tzinfo=UTC)
TAIL: Final = 400
JSON: Final = ("--output=json", "--all", "--no-pager")
CLOCK: Final = ("journalctl", "--boot", *JSON, "_TRANSPORT=kernel", "+", "_PID=1")

log: Final = get_logger("home_platform.boots")


@dataclass(frozen=True, slots=True)
class Tail:
    end: datetime
    uptime: timedelta
    route: Route | None


class Host(Protocol):
    def booted(self) -> str: ...

    def now(self) -> datetime: ...

    def uptime(self) -> timedelta: ...

    def synchronised(self) -> bool: ...

    def clock(self) -> Clock: ...

    def tail(self, boot: Boot) -> Tail | None: ...


def records(lines: Iterable[bytes]) -> Iterator[dict[str, object]]:
    for line in lines:
        try:
            record: object = json.loads(line)
        except ValueError:
            raise JournalError("journalctl wrote a line that is not JSON") from None
        if not isinstance(record, dict):
            raise JournalError("journalctl wrote a record that is not an object")
        yield record


def monotonic(value: object) -> timedelta:
    raw = text(value)
    if not raw.isdigit():
        raise JournalError("a record has no monotonic timestamp")
    return timedelta(microseconds=int(raw))


def routed(message: str) -> Route | None:
    lowered = message.lower()
    return next((route for word, route in ROUTES if word in lowered), None)


def tail(lines: Iterable[bytes]) -> Tail | None:
    last: dict[str, object] | None = None
    route: Route | None = None
    for record in records(lines):
        last = record
        identity = text(record.get("MESSAGE_ID"))
        if identity == POWER_KEY:
            route = Route.POWER_KEY
        elif identity == SHUTDOWN and route is not Route.POWER_KEY:
            route = routed(text(record.get("MESSAGE"))) or route
    if last is None:
        return None
    return Tail(
        timestamp(last.get("__REALTIME_TIMESTAMP")),
        monotonic(last.get("__MONOTONIC_TIMESTAMP")),
        route,
    )


def clock(lines: Iterable[bytes]) -> Clock:
    rtc: Rtc | None = None
    anchor: datetime | None = None
    for record in records(lines):
        message = text(record.get("MESSAGE"))
        found = RTC.search(message)
        if found is not None and rtc is None:
            read = EPOCH + timedelta(seconds=int(found.group(1)))
            rtc = Rtc.LOST if read < TRUSTED_FROM else Rtc.HELD
        elif message.startswith(ADVANCED) and anchor is None:
            anchor = timestamp(record.get("__REALTIME_TIMESTAMP"))
    return Clock(rtc=rtc, anchor=anchor)


class Pi:
    def __init__(self, profile: Profile) -> None:
        self._profile = profile

    def booted(self) -> str:
        return host.boot(self._profile)

    def now(self) -> datetime:
        require(Capability.SYSTEMD, self._profile)
        return datetime.now(UTC)

    def uptime(self) -> timedelta:
        require(Capability.SYSTEMD, self._profile)
        return timedelta(seconds=time.monotonic())

    def synchronised(self) -> bool:
        require(Capability.SYSTEMD, self._profile)
        try:
            return system_clock.synchronised(self._profile)
        except CapabilityError as error:
            log.warning("the clock could not be asked whether it is synchronised", error=str(error))
            return False

    def clock(self) -> Clock:
        try:
            return clock(self._run(CLOCK).splitlines())
        except (JournalError, LedgerError) as error:
            log.warning("this boot's clock evidence could not be read", error=str(error))
            return Clock()

    def tail(self, boot: Boot) -> Tail | None:
        command = (
            "journalctl",
            f"--directory={boot.path}",
            *JSON,
            f"--lines={TAIL}",
            "--output-fields=MESSAGE_ID,MESSAGE",
        )
        try:
            return tail(self._run(command).splitlines())
        except (JournalError, LedgerError) as error:
            log.warning("an archived boot could not be read", boot=boot.id, error=str(error))
            return None

    def _run(self, command: tuple[str, ...]) -> bytes:
        require(Capability.SYSTEMD, self._profile)
        try:
            done = subprocess.run(command, capture_output=True, check=True, timeout=TIMEOUT)
        except (OSError, subprocess.SubprocessError) as error:
            raise LedgerError(f"{command[0]} failed: {error}") from error
        return done.stdout
