from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Final, Protocol

from home_platform.bus.contracts import Notification, Severity
from home_platform.profile import Profile
from home_platform.sentinel.watch import REPEAT, SERVICE
from home_platform.systemd import RUNNING, Observed

WATCHED: Final = (
    "briefing-agent.service",
    "platform-ui.service",
    "platform-notifier.service",
    "platform-sentinel.service",
    "platform-metrics.service",
)


class Units(Protocol):
    async def __call__(self, profile: Profile, names: Iterable[str]) -> dict[str, Observed]: ...


def restarted(name: str, unit: Observed, count: int, at: datetime) -> Notification:
    running = unit.active in RUNNING
    times = "once" if count == 1 else f"{count} times"
    return Notification(
        service=SERVICE,
        severity=Severity.WARNING if running else Severity.CRITICAL,
        title=f"{name} restarted on its own",
        body=(
            f"{name} has restarted {times} on its own since it was last started by hand, "
            f"and is {unit.active} ({unit.sub}) now. Its journal is on /logs."
        ),
        at=at,
    )


@dataclass(slots=True)
class Restarts:
    quiet: timedelta = REPEAT
    seen: dict[str, int] = field(default_factory=dict)
    changed: dict[str, datetime] = field(default_factory=dict)

    def observe(self, observed: Mapping[str, Observed], now: datetime) -> list[Notification]:
        alerts: list[Notification] = []
        for name in WATCHED:
            unit = observed.get(name)
            if unit is None or unit.restarts is None:
                continue
            before, self.seen[name] = self.seen.get(name, 0), unit.restarts
            last = self.changed.get(name)
            if last is not None and now - last >= self.quiet:
                del self.changed[name]
                last = None
            if unit.restarts <= before:
                continue
            self.changed[name] = now
            if last is None:
                alerts.append(restarted(name, unit, unit.restarts, now))
        return alerts
