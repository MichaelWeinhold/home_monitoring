import asyncio
import os
import socket
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Final

from home_platform.logging import get_logger

VARIABLE: Final = "NOTIFY_SOCKET"
WATCHDOG: Final = "WATCHDOG_USEC"
WATCHDOG_PID: Final = "WATCHDOG_PID"
WINDOW: Final = 60.0
PAUSE: Final = 1.0
LONGEST_PAUSE: Final = 15.0

log: Final = get_logger("home_platform.readiness")


def address(value: str) -> str:
    return "\0" + value[1:] if value.startswith("@") else value


def notify(state: str) -> bool:
    target = os.environ.get(VARIABLE)
    if not target:
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as channel:
            channel.connect(address(target))
            channel.sendall(state.encode("utf-8"))
    except OSError as error:
        log.warning("systemd was not notified", state=state, error=str(error))
        return False
    return True


def ready() -> bool:
    return notify("READY=1")


def watchdog() -> float | None:
    microseconds = os.environ.get(WATCHDOG, "")
    owner = os.environ.get(WATCHDOG_PID)
    if not microseconds.isdecimal() or int(microseconds) == 0:
        return None
    if owner is not None and owner != str(os.getpid()):
        return None
    return int(microseconds) / 1_000_000


def alive() -> bool:
    return notify("WATCHDOG=1")


@dataclass(slots=True)
class Keepalive:
    limit: float | None = field(default_factory=watchdog)
    clock: Callable[[], float] = time.monotonic
    last: float | None = None
    holds: Callable[[], bool] = lambda: True

    def beat(self) -> bool:
        if self.limit is None or not self.holds():
            return False
        now = self.clock()
        if self.last is not None and now - self.last < self.limit / 2:
            return False
        self.last = now
        return alive()


@dataclass(frozen=True, slots=True)
class Unanswered:
    reason: str
    lasting: bool


async def until_answered(
    probe: Callable[[], Awaitable[Unanswered | None]],
    stop: asyncio.Event,
    keepalive: Keepalive,
    retrying: Callable[[int, Unanswered], object],
) -> Unanswered | None:
    deadline = time.monotonic() + WINDOW
    pause = PAUSE
    attempt = 1
    while not stop.is_set():
        unanswered = await probe()
        if unanswered is None or unanswered.lasting:
            return unanswered
        left = deadline - time.monotonic()
        if left <= 0:
            return unanswered
        retrying(attempt, unanswered)
        keepalive.beat()
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), min(pause, left))
        pause = min(pause * 2, LONGEST_PAUSE)
        attempt += 1
    return None
