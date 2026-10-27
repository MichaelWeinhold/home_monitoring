from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final

from home_platform.bus.contracts import Notification, Severity
from home_platform.sentinel.watch import SERVICE
from home_platform.systemd import RUNNING, Observed

LIMITS: Final = {
    "pi-sleep.timer": timedelta(minutes=5),
    "pi-wifi.timer": timedelta(minutes=5),
    "platform-updates.timer": timedelta(hours=26),
}
TIMED: Final = tuple(LIMITS)


class Fault(StrEnum):
    OVERDUE = "overdue"
    STOPPED = "stopped"
    DISABLED = "disabled"
    UNREAD = "unread"


def fault(unit: Observed | None, limit: timedelta) -> Fault | None:
    if unit is None:
        return Fault.UNREAD
    if unit.load != "loaded" or unit.active not in RUNNING:
        return Fault.STOPPED if unit.file.startswith("enabled") else Fault.DISABLED
    if unit.idle is None:
        return Fault.UNREAD
    return Fault.OVERDUE if unit.idle >= limit else None


def spoken(span: timedelta) -> str:
    minutes = int(span.total_seconds()) // 60
    return f"{minutes} minutes" if minutes < 120 else f"{minutes // 60} hours"


def described(name: str, found: Fault, unit: Observed | None, limit: timedelta) -> tuple[str, str]:
    if unit is None or found is Fault.UNREAD:
        return (
            f"{name}: its last trigger could not be read",
            f"systemctl show gave no LastTriggerUSecMonotonic for {name} the sentinel can "
            "read, so it cannot tell whether the timer fires.",
        )
    state = f"{unit.active} ({unit.sub})"
    if found is Fault.OVERDUE:
        return (
            f"{name} has not fired for {spoken(unit.idle or limit)}",
            f"{name} is {state} and should fire at least every {spoken(limit)}, counted from "
            "boot when it has not fired since. Its service's journal is on /logs.",
        )
    if found is Fault.STOPPED:
        return (
            f"{name} is stopped",
            f"{name} is {state} but still enabled, so it fires again only after "
            f"`sudo systemctl start {name}` or the next boot.",
        )
    return (
        f"{name} is disabled",
        f"{name} is {state} and its unit file is {unit.file or unit.load}, so the next boot "
        "will not bring it back either.",
    )


@dataclass(slots=True)
class Timers:
    seen: dict[str, Fault | None] = field(default_factory=dict)
    told: dict[str, Fault] = field(default_factory=dict)

    def observe(self, observed: Mapping[str, Observed], now: datetime) -> list[Notification]:
        alerts: list[Notification] = []
        for name, limit in LIMITS.items():
            unit = observed.get(name)
            found = fault(unit, limit)
            before, self.seen[name] = self.seen.get(name), found
            if found is None:
                self.told.pop(name, None)
                continue
            if found is not before or self.told.get(name) is found:
                continue
            self.told[name] = found
            title, body = described(name, found, unit, limit)
            alerts.append(
                Notification(
                    service=SERVICE, severity=Severity.WARNING, title=title, body=body, at=now
                )
            )
        return alerts
