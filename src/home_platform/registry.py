from dataclasses import dataclass
from datetime import date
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


class Start(StrEnum):
    RESTART = "restart"
    RESTART_LAST = "restart-last"
    START = "start"
    START_ONCE = "start-once"
    TRIGGERED = "triggered"


class Directive(StrEnum):
    START = "ExecStart"
    STOP = "ExecStop"


class Feed(StrEnum):
    STATUS = "status"
    ALERTS = "alerts"
    READINGS = "readings"


class Outbound(StrEnum):
    NONE = "none"
    LOOPBACK = "loopback"
    NAMED = "named"
    OPEN = "open"


@dataclass(frozen=True, slots=True)
class Destination:
    name: str
    prefixes: tuple[str, ...]
    source: str
    read: date


RESOLVER: Final = ("100.100.100.100", "fd7a:115c:a1e0::53")
PRIVATE: Final = (
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "100.64.0.0/10",
    "fc00::/7",
)
TELEGRAM: Final = Destination(
    "telegram",
    (
        "91.108.56.0/22",
        "91.108.4.0/22",
        "91.108.8.0/22",
        "91.108.16.0/22",
        "91.108.12.0/22",
        "149.154.160.0/20",
        "91.105.192.0/23",
        "91.108.20.0/22",
        "185.76.151.0/24",
        "2001:b28:f23d::/48",
        "2001:b28:f23f::/48",
        "2001:67c:4e8::/48",
        "2001:b28:f23c::/48",
        "2a0a:f280::/32",
    ),
    "https://core.telegram.org/resources/cidr.txt",
    date(2026, 12, 23),
)

SHARED: Final = "platform"
CHECKOUT: Final = "home-platform"
JOURNAL: Final = "systemd-journal"
ARCHIVIST: Final = "journal-archive"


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


@dataclass(frozen=True, slots=True)
class Unit:
    name: str
    control: Control
    outbound: Outbound
    destinations: tuple[Destination, ...] = ()
    shipped: bool = True
    bus: str | None = None
    alerts: bool = False
    reads: tuple[Feed, ...] = ()
    credentials: tuple[Credential, ...] = ()
    user: str | None = None
    state: bool = False
    groups: tuple[str, ...] = ()
    restarts: bool = False
    start: Start = Start.START
    entry: str | None = None
    directive: Directive = Directive.START

    @property
    def verbs(self) -> tuple[str, ...]:
        return VERBS[self.control]

    @property
    def group(self) -> str:
        return self.user or CHECKOUT

    @property
    def directory(self) -> str:
        return self.name.removesuffix(".service")

    @property
    def wanted(self) -> bool:
        return self.start is not Start.TRIGGERED


UI_UNIT: Final = Unit(
    "platform-ui.service",
    Control.RESTART,
    Outbound.LOOPBACK,
    bus="platform-ui",
    alerts=True,
    reads=(Feed.STATUS,),
    credentials=(broker("ui"),),
    user="platform-ui",
    restarts=True,
    state=True,
    groups=(JOURNAL, "platform-metrics"),
    start=Start.RESTART,
    entry="platform-ui",
)
SENTINEL_UNIT: Final = Unit(
    "platform-sentinel.service",
    Control.WATCH,
    Outbound.LOOPBACK,
    bus="sentinel",
    alerts=True,
    credentials=(broker("sentinel"),),
    user="platform-sentinel",
    restarts=True,
    state=True,
    groups=(JOURNAL, "platform-ui"),
    start=Start.RESTART,
    entry="platform-sentinel",
)
METRICS_UNIT: Final = Unit(
    "platform-metrics.service",
    Control.WATCH,
    Outbound.LOOPBACK,
    bus="metrics",
    alerts=True,
    credentials=(broker("metrics"),),
    user="platform-metrics",
    restarts=True,
    state=True,
    start=Start.RESTART,
    entry="platform-metrics",
)
READINGS_UNIT: Final = Unit(
    "platform-readings.service",
    Control.WATCH,
    Outbound.LOOPBACK,
    bus="readings",
    alerts=True,
    reads=(Feed.READINGS,),
    credentials=(broker("readings"),),
    user="platform-readings",
    restarts=True,
    groups=("platform-ui",),
    start=Start.RESTART,
    entry="platform-readings",
)
UPDATES_UNIT: Final = Unit(
    "platform-updates.service",
    Control.WATCH,
    Outbound.LOOPBACK,
    bus="updates",
    alerts=True,
    credentials=(broker("updates"),),
    user="platform-updates",
    state=True,
    start=Start.TRIGGERED,
    entry="platform-updates",
)
SLEEP_UNIT: Final = Unit(
    "pi-sleep.service",
    Control.WATCH,
    Outbound.NONE,
    user="pi-sleep",
    restarts=True,
    state=True,
    groups=("platform-ui",),
    start=Start.RESTART_LAST,
    entry="pi-sleep",
)

CORE_UNITS: Final = (
    UI_UNIT,
    Unit(
        "platform-notifier.service",
        Control.WATCH,
        Outbound.NAMED,
        destinations=(TELEGRAM,),
        bus="notifier",
        reads=(Feed.ALERTS,),
        credentials=(
            Credential("telegram-bot-token", "notifier.telegram-bot-token", required=False),
            broker("notifier"),
        ),
        user="platform-notifier",
        restarts=True,
        start=Start.RESTART,
        entry="platform-notifier",
    ),
    SENTINEL_UNIT,
    METRICS_UNIT,
    READINGS_UNIT,
    Unit(
        "journal-archive.service",
        Control.WATCH,
        Outbound.NONE,
        user=ARCHIVIST,
        groups=(JOURNAL, "pi-sleep"),
        start=Start.START_ONCE,
        entry="journal-archive",
        directive=Directive.STOP,
    ),
    Unit("journal-snapshot.timer", Control.WATCH, Outbound.NONE),
    Unit(
        "journal-snapshot.service",
        Control.WATCH,
        Outbound.NONE,
        user=ARCHIVIST,
        groups=(JOURNAL,),
        start=Start.TRIGGERED,
        entry="journal-archive",
    ),
    SLEEP_UNIT,
    Unit("pi-wifi.timer", Control.WATCH, Outbound.NONE),
    Unit(
        "pi-wifi.service",
        Control.WATCH,
        Outbound.NONE,
        user="pi-wifi",
        start=Start.TRIGGERED,
        entry="pi-wifi",
    ),
    Unit("platform-updates.timer", Control.WATCH, Outbound.NONE),
    UPDATES_UNIT,
    Unit("mosquitto.service", Control.WATCH, Outbound.LOOPBACK, shipped=False),
)


class RegistryError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Registry:
    units: tuple[Unit, ...]

    def __post_init__(self) -> None:
        names = [unit.name for unit in self.units]
        repeated = sorted({name for name in names if names.count(name) > 1})
        if repeated:
            raise RegistryError(f"{', '.join(repeated)} is registered more than once")

    @property
    def by_name(self) -> dict[str, Unit]:
        return {unit.name: unit for unit in self.units}

    @property
    def watched(self) -> tuple[str, ...]:
        return tuple(unit.name for unit in self.units if unit.restarts)

    @property
    def alerters(self) -> frozenset[str]:
        return frozenset(unit.bus for unit in self.units if unit.alerts and unit.bus is not None)

    @property
    def services(self) -> tuple[str, ...]:
        return tuple(
            unit.name for unit in self.units if unit.shipped and unit.name.endswith(".service")
        )


CORE: Final = Registry(CORE_UNITS)
