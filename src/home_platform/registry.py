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


SHARED: Final = "platform"


@dataclass(frozen=True, slots=True)
class Credential:
    name: str
    store: str
    required: bool = True

    @property
    def owner(self) -> str:
        return self.store.partition(".")[0]

    @property
    def env_key(self) -> str:
        return f"{self.owner}_{self.name}".upper().replace("-", "_")

    @property
    def grant(self) -> str:
        return f"{self.name}:{self.store}"


MQTT: Final = (
    Credential("mqtt-username", f"{SHARED}.mqtt-username"),
    Credential("mqtt-password", f"{SHARED}.mqtt-password"),
)

AGENT: Final = (
    Credential("telegram-bot-token", "agent.telegram-bot-token"),
    *(
        Credential(name, f"agent.{name}", required=False)
        for name in (
            "anthropic-api-key",
            "gemini-api-key",
            "google-client-id",
            "google-client-secret",
            "ms-client-id",
            "token-encryption-key",
        )
    ),
)


@dataclass(frozen=True, slots=True)
class Unit:
    name: str
    control: Control
    shipped: bool = True
    bus: str | None = None
    credentials: tuple[Credential, ...] = ()

    @property
    def verbs(self) -> tuple[str, ...]:
        return VERBS[self.control]


UNITS: Final = (
    Unit("briefing-agent.service", Control.FULL, credentials=AGENT),
    Unit("platform-ui.service", Control.RESTART, bus="platform-ui", credentials=MQTT),
    Unit(
        "platform-notifier.service",
        Control.WATCH,
        bus="notifier",
        credentials=(Credential("bot-token", "notifier.telegram-bot-token"), *MQTT),
    ),
    Unit("platform-sentinel.service", Control.WATCH, bus="sentinel", credentials=MQTT),
    Unit("platform-metrics.service", Control.WATCH, bus="metrics", credentials=MQTT),
    Unit("journal-archive.service", Control.WATCH),
    Unit("pi-sleep.timer", Control.WATCH),
    Unit("pi-sleep.service", Control.WATCH),
    Unit("platform-updates.timer", Control.WATCH),
    Unit("platform-updates.service", Control.WATCH, credentials=MQTT),
    Unit("mosquitto.service", Control.WATCH, shipped=False),
)

BY_NAME: Final = {unit.name: unit for unit in UNITS}
