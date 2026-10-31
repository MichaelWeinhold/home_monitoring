import enum
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from home_platform.bus.contracts import (
    ALL_SERVICE_STATUS,
    TELEGRAM_NOTIFICATIONS,
    service_status,
    telegram_notification,
)
from home_platform.registry import UNITS, Feed, Unit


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


FEEDS: Final[dict[Feed, str]] = {
    Feed.STATUS: ALL_SERVICE_STATUS.filter,
    Feed.ALERTS: TELEGRAM_NOTIFICATIONS.filter,
}
PROBE: Final = Feed.STATUS


def grants(unit: Unit) -> tuple[Grant, ...]:
    if unit.bus is None:
        return ()
    writes = [service_status(unit.bus).path]
    if unit.alerts:
        writes.append(telegram_notification(unit.bus).path)
    return (
        *(Grant(Access.WRITE, path) for path in writes),
        *(Grant(Access.READ, FEEDS[feed]) for feed in unit.reads),
    )


def render(units: Iterable[Unit] = UNITS) -> str:
    blocks = [
        "\n".join((f"user {unit.bus}", *(grant.line for grant in grants(unit))))
        for unit in units
        if unit.bus is not None
    ]
    return "\n\n".join(blocks) + "\n"
