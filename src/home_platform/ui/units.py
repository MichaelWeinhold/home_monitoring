import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Protocol

from home_platform.bus.contracts import ServiceState, SystemStatus
from home_platform.capabilities import CapabilityError
from home_platform.profile import Profile
from home_platform.registry import Unit
from home_platform.systemd import RUNNING, Observed, UnitError, run, show
from home_platform.ui.server import SERVICE

CONNECTED: Final = frozenset({ServiceState.ONLINE, ServiceState.DEGRADED})
SELF: Final = f"{SERVICE}.service"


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
class Row:
    unit: Unit
    observed: Observed | None
    status: SystemStatus | None
    reading: Reading

    @property
    def attention(self) -> bool:
        return self.reading in ATTENTION


class Units(Protocol):
    @property
    def registered(self) -> tuple[Unit, ...]: ...

    async def observe(self) -> dict[str, Observed]: ...

    async def act(self, unit: str, verb: str) -> tuple[int, str]: ...


def command(unit: str, verb: str) -> list[str]:
    queued = ["--no-block"] if unit == SELF else []
    return ["systemctl", "--no-ask-password", *queued, verb, unit]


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


def rows(
    registered: Iterable[Unit],
    observed: Mapping[str, Observed] | None,
    services: Mapping[str, SystemStatus],
) -> list[Row]:
    table: list[Row] = []
    for unit in registered:
        seen = None if observed is None else observed.get(unit.name)
        status = None if unit.bus is None else services.get(unit.bus)
        table.append(Row(unit, seen, status, reading(unit, seen, status)))
    return table


async def table(units: Units, services: Mapping[str, SystemStatus]) -> tuple[list[Row], str | None]:
    try:
        return rows(units.registered, await units.observe(), services), None
    except (CapabilityError, UnitError) as error:
        return rows(units.registered, None, services), str(error)


class Systemctl:
    def __init__(
        self,
        profile: Profile,
        registered: tuple[Unit, ...],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._profile = profile
        self._registered = registered
        self._clock = clock

    @property
    def registered(self) -> tuple[Unit, ...]:
        return self._registered

    async def observe(self) -> dict[str, Observed]:
        return await show(self._profile, (unit.name for unit in self._registered), self._clock)

    async def act(self, unit: str, verb: str) -> tuple[int, str]:
        status, _, error = await run(self._profile, command(unit, verb))
        return status, error
