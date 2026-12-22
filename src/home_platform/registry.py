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


class Feed(StrEnum):
    STATUS = "status"
    ALERTS = "alerts"


SHARED: Final = "platform"
CHECKOUT: Final = "home-platform"
JOURNAL: Final = "systemd-journal"


@dataclass(frozen=True, slots=True)
class Credential:
    name: str
    store: str
    required: bool = True

    @property
    def owner(self) -> str:
        return self.store.partition(".")[0]

    @property
    def shared(self) -> bool:
        return self.owner == SHARED

    @property
    def env_key(self) -> str:
        return f"{self.owner}_{self.name}".upper().replace("-", "_")

    @property
    def grant(self) -> str:
        return f"{self.name}:{self.store}"


def broker(owner: str) -> Credential:
    return Credential("mqtt-password", f"{owner}.mqtt-password")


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
    alerts: bool = False
    reads: tuple[Feed, ...] = ()
    credentials: tuple[Credential, ...] = ()
    user: str | None = None
    state: bool = False
    groups: tuple[str, ...] = ()

    @property
    def verbs(self) -> tuple[str, ...]:
        return VERBS[self.control]

    @property
    def group(self) -> str:
        return self.user or CHECKOUT

    @property
    def directory(self) -> str:
        return self.name.removesuffix(".service")


AGENT_UNIT: Final = Unit(
    "briefing-agent.service", Control.FULL, credentials=AGENT, user="briefing", state=True
)
UI_UNIT: Final = Unit(
    "platform-ui.service",
    Control.RESTART,
    bus="platform-ui",
    alerts=True,
    reads=(Feed.STATUS,),
    credentials=(broker("ui"),),
    user="platform-ui",
    state=True,
    groups=(JOURNAL, "platform-metrics"),
)
SENTINEL_UNIT: Final = Unit(
    "platform-sentinel.service",
    Control.WATCH,
    bus="sentinel",
    alerts=True,
    credentials=(broker("sentinel"),),
    user="platform-sentinel",
    state=True,
    groups=(JOURNAL, "platform-ui"),
)
METRICS_UNIT: Final = Unit(
    "platform-metrics.service",
    Control.WATCH,
    bus="metrics",
    alerts=True,
    credentials=(broker("metrics"),),
    user="platform-metrics",
    state=True,
)
UPDATES_UNIT: Final = Unit(
    "platform-updates.service",
    Control.WATCH,
    bus="updates",
    alerts=True,
    credentials=(broker("updates"),),
    user="platform-updates",
    state=True,
)
SLEEP_UNIT: Final = Unit(
    "pi-sleep.service", Control.WATCH, user="pi-sleep", state=True, groups=("platform-ui",)
)

UNITS: Final = (
    AGENT_UNIT,
    UI_UNIT,
    Unit(
        "platform-notifier.service",
        Control.WATCH,
        bus="notifier",
        reads=(Feed.ALERTS,),
        credentials=(
            Credential("telegram-bot-token", "notifier.telegram-bot-token", required=False),
            broker("notifier"),
        ),
        user="platform-notifier",
    ),
    SENTINEL_UNIT,
    METRICS_UNIT,
    Unit("journal-archive.service", Control.WATCH, groups=("pi-sleep",)),
    Unit("journal-snapshot.timer", Control.WATCH),
    Unit("journal-snapshot.service", Control.WATCH),
    Unit("pi-sleep.timer", Control.WATCH),
    SLEEP_UNIT,
    Unit("pi-wifi.timer", Control.WATCH),
    Unit("pi-wifi.service", Control.WATCH, user="pi-wifi"),
    Unit("platform-updates.timer", Control.WATCH),
    UPDATES_UNIT,
    Unit("mosquitto.service", Control.WATCH, shipped=False),
)

BY_NAME: Final = {unit.name: unit for unit in UNITS}
ALERTERS: Final = frozenset(unit.bus for unit in UNITS if unit.alerts and unit.bus is not None)
