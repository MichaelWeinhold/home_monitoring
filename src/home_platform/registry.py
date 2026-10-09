from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class Control(StrEnum):
    WATCH = "watch"
    RESTART = "restart"
    FULL = "full"


@dataclass(frozen=True, slots=True)
class Unit:
    name: str
    control: Control
    shipped: bool = True
    bus: str | None = None


UNITS: Final = (
    Unit("briefing-agent.service", Control.FULL),
    Unit("platform-ui.service", Control.RESTART, bus="platform-ui"),
    Unit("journal-archive.service", Control.WATCH),
    Unit("pi-sleep.timer", Control.WATCH),
    Unit("pi-sleep.service", Control.WATCH),
    Unit("mosquitto.service", Control.WATCH, shipped=False),
    Unit("ollama.service", Control.WATCH, shipped=False),
)
