import asyncio
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from typing import Final, Protocol

from home_platform.bus.contracts import ServiceState, SystemStatus
from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.profile import Profile
from home_platform.registry import UNITS, Unit
from home_platform.ui.server import SERVICE

PROPERTIES: Final = (
    "Id",
    "LoadState",
    "ActiveState",
    "SubState",
    "NRestarts",
    "ExecMainStartTimestampMonotonic",
)
CONNECTED: Final = frozenset({ServiceState.ONLINE, ServiceState.DEGRADED})
RUNNING: Final = frozenset({"active", "reloading"})
SELF: Final = f"{SERVICE}.service"


class UnitError(RuntimeError):
    pass


class Reading(StrEnum):
    UNREAD = "not read"
    MISSING = "declared, not installed"
    RUNNING = "running"
    OFF_BUS = "running, not on the bus"
    CRASHING = "crash-looping"
    FAILED = "failed"
    STOPPED = "stopped"
    CHANGING = "changing state"


ATTENTION: Final = frozenset({Reading.MISSING, Reading.OFF_BUS, Reading.CRASHING, Reading.FAILED})


@dataclass(frozen=True, slots=True)
class Observed:
    load: str
    active: str
    sub: str
    restarts: int | None
    uptime: timedelta | None


@dataclass(frozen=True, slots=True)
class Row:
    unit: Unit
    observed: Observed | None
    status: SystemStatus | None
    reading: Reading

    @property
    def attention(self) -> bool:
        return self.reading in ATTENTION


class Units(Protocol):
    async def observe(self) -> dict[str, Observed]: ...

    async def act(self, unit: str, verb: str) -> int: ...


def arguments() -> list[str]:
    return [
        "systemctl",
        "show",
        "--no-pager",
        f"--property={','.join(PROPERTIES)}",
        *(unit.name for unit in UNITS),
    ]


def command(unit: str, verb: str) -> list[str]:
    queued = ["--no-block"] if unit == SELF else []
    return ["systemctl", "--no-ask-password", *queued, verb, unit]


def counted(value: str) -> int | None:
    return int(value) if value.isdecimal() else None


def uptime(started: str, active: str, now: float) -> timedelta | None:
    microseconds = counted(started)
    if not microseconds or active not in RUNNING:
        return None
    return timedelta(seconds=max(0.0, now - microseconds / 1_000_000))


def parse(output: str, now: float) -> dict[str, Observed]:
    observed: dict[str, Observed] = {}
    for block in output.split("\n\n"):
        values: dict[str, str] = {}
        for line in block.splitlines():
            key, separator, value = line.partition("=")
            if separator:
                values[key] = value
        name = values.get("Id")
        if not name:
            continue
        active = values.get("ActiveState", "")
        observed[name] = Observed(
            load=values.get("LoadState", ""),
            active=active,
            sub=values.get("SubState", ""),
            restarts=counted(values.get("NRestarts", "")),
            uptime=uptime(values.get("ExecMainStartTimestampMonotonic", ""), active, now),
        )
    return observed


def reading(unit: Unit, observed: Observed | None, status: SystemStatus | None) -> Reading:
    if observed is None:
        return Reading.UNREAD
    if observed.load == "not-found":
        return Reading.MISSING
    if observed.sub == "auto-restart":
        return Reading.CRASHING
    if observed.active == "failed":
        return Reading.FAILED
    if observed.active == "inactive":
        return Reading.STOPPED
    if observed.active not in RUNNING:
        return Reading.CHANGING
    if unit.bus is not None and (status is None or status.state not in CONNECTED):
        return Reading.OFF_BUS
    return Reading.RUNNING


def rows(observed: Mapping[str, Observed] | None, services: Sequence[SystemStatus]) -> list[Row]:
    bus = {status.service: status for status in services}
    table: list[Row] = []
    for unit in UNITS:
        seen = None if observed is None else observed.get(unit.name)
        status = None if unit.bus is None else bus.get(unit.bus)
        table.append(Row(unit, seen, status, reading(unit, seen, status)))
    return table


class Systemctl:
    def __init__(self, profile: Profile, clock: Callable[[], float] = time.monotonic) -> None:
        self._profile = profile
        self._clock = clock

    async def observe(self) -> dict[str, Observed]:
        status, output = await self._run(arguments())
        if status != 0:
            raise UnitError(f"systemctl exited with {status}")
        return parse(output.decode("utf-8", errors="replace"), self._clock())

    async def act(self, unit: str, verb: str) -> int:
        status, _ = await self._run(command(unit, verb))
        return status

    async def _run(self, argv: list[str]) -> tuple[int, bytes]:
        require(Capability.SYSTEMD, self._profile)
        try:
            process = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError as error:
            raise CapabilityError(f"systemctl could not be started: {error}") from error
        output, _ = await process.communicate()
        return process.returncode or 0, output
