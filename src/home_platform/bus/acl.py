import enum
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from home_platform.bus.contracts import (
    ALL_CONTACT,
    ALL_ENERGY,
    ALL_HUMIDITY,
    ALL_POWER,
    ALL_SERVICE_STATUS,
    ALL_TEMPERATURE,
    NOTIFICATIONS,
    notification,
    service_status,
)
from home_platform.registry import CORE, Feed, Unit


class Access(enum.StrEnum):
    READ = "read"
    WRITE = "write"


@dataclass(frozen=True, slots=True)
class Grant:
    access: Access
    filter: str

    @property
    def line(self) -> str:
        return f"topic {self.access} {self.filter}"


FEEDS: Final[dict[Feed, tuple[str, ...]]] = {
    Feed.STATUS: (ALL_SERVICE_STATUS.filter,),
    Feed.ALERTS: (NOTIFICATIONS.filter,),
    Feed.READINGS: (
        ALL_TEMPERATURE.filter,
        ALL_HUMIDITY.filter,
        ALL_POWER.filter,
        ALL_ENERGY.filter,
        ALL_CONTACT.filter,
    ),
}
PROBE: Final = Feed.STATUS
PROBED: Final = ALL_SERVICE_STATUS.filter


def grants(unit: Unit) -> tuple[Grant, ...]:
    if unit.bus is None:
        return ()
    writes = [service_status(unit.bus).path]
    if unit.alerts:
        writes.append(notification(unit.bus).path)
    return (
        *(Grant(Access.WRITE, path) for path in writes),
        *(Grant(Access.READ, path) for feed in unit.reads for path in FEEDS[feed]),
    )


def render(units: Iterable[Unit] = CORE.units) -> str:
    blocks = [
        "\n".join((f"user {unit.bus}", *(grant.line for grant in grants(unit))))
        for unit in units
        if unit.bus is not None
    ]
    return "\n\n".join(blocks) + "\n"
