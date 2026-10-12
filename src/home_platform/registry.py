from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class Control(StrEnum):
    WATCH = "watch"
    RESTART = "restart"
    FULL = "full"


VERBS: Final[dict[Control, tuple[str, ...]]] = {
    Control.WATCH: (),
    Control.RESTART: ("restart",),
    Control.FULL: ("start", "stop", "restart"),
}


@dataclass(frozen=True, slots=True)
class Unit:
    name: str
    control: Control
    shipped: bool = True
    bus: str | None = None

    @property
    def verbs(self) -> tuple[str, ...]:
        return VERBS[self.control]


UNITS: Final = (
    Unit("briefing-agent.service", Control.FULL),
    Unit("platform-ui.service", Control.RESTART, bus="platform-ui"),
    Unit("platform-notifier.service", Control.WATCH, bus="notifier"),
    Unit("platform-sentinel.service", Control.WATCH, bus="sentinel"),
    Unit("journal-archive.service", Control.WATCH),
    Unit("pi-sleep.timer", Control.WATCH),
    Unit("pi-sleep.service", Control.WATCH),
    Unit("platform-updates.timer", Control.WATCH),
    Unit("platform-updates.service", Control.WATCH),
    Unit("mosquitto.service", Control.WATCH, shipped=False),
)
