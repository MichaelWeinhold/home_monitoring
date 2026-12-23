import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict

from home_platform import host
from home_platform.capabilities import THERMAL_ZONE, CapabilityError
from home_platform.profile import Profile, layout
from home_platform.registry import UI_UNIT
from home_platform.ui.history import DAY, HOUR, Extent, Past, Series, Span, Spark

UNAVAILABLE: Final = "unavailable"
HOT: Final = 70.0
CRITICAL: Final = 80.0
BUSY: Final = 1.0
OVERLOADED: Final = 2.0
UNITS: Final = ("B", "KB", "MB", "GB", "TB")
STEP: Final = 1024
EVERY: Final = 5.0


class Level(StrEnum):
    OK = "ok"
    WARN = "warn"
    ALERT = "alert"
    UNKNOWN = "unknown"


class Reading(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Temperature(Reading):
    kind: Literal["temperature"] = "temperature"
    celsius: float


class Space(Reading):
    kind: Literal["space"] = "space"
    free_bytes: int
    total_bytes: int
    path: str | None = None

    @property
    def fraction(self) -> float:
        return host.Usage(self.total_bytes, self.free_bytes).fraction


class Loads(Reading):
    kind: Literal["load"] = "load"
    one: float
    five: float
    fifteen: float
    cores: int


class Uptime(Reading):
    kind: Literal["uptime"] = "uptime"
    seconds: float


class Supply(Reading):
    kind: Literal["supply"] = "supply"
    undervoltage: bool


class Fan(Reading):
    kind: Literal["fan"] = "fan"
    rpm: int


Measured = Temperature | Space | Loads | Uptime | Supply | Fan


@dataclass(frozen=True, slots=True)
class Gauge:
    label: str
    value: str
    detail: str
    level: Level
    spark: Spark | None = None
    reading: Measured | None = None


@dataclass(frozen=True, slots=True)
class Sources:
    thermal: Path = THERMAL_ZONE
    meminfo: Path = host.MEMINFO
    uptime: Path = host.UPTIME
    loadavg: Path = host.LOADAVG
    hwmon: Path = host.HWMON
    storage: Path | None = None


def above(value: float, warn: float, alert: float) -> Level:
    if value >= alert:
        return Level.ALERT
    if value >= warn:
        return Level.WARN
    return Level.OK


def size(count: int) -> str:
    amount = float(count)
    for unit in UNITS[:-1]:
        if amount < STEP:
            return f"{amount:.1f} {unit}"
        amount /= STEP
    return f"{amount:.1f} {UNITS[-1]}"


def duration(elapsed: timedelta) -> str:
    minutes = int(elapsed.total_seconds()) // 60
    hours, days = minutes // 60, minutes // (24 * 60)
    if minutes < 1:
        return "under a minute"
    if minutes < 60:
        return f"{minutes} min"
    if hours < 24:
        return f"{hours} h {minutes % 60} min"
    return f"{days} d {hours % 24} h"


Measure = tuple[str, str, Level]


def usage(reading: host.Usage, where: str) -> Measure:
    return (
        f"{reading.fraction:.0%}",
        f"{size(reading.free)} free of {size(reading.total)}{where}",
        above(reading.fraction, host.FULL, host.EXHAUSTED),
    )


def temperature(profile: Profile, sources: Sources) -> Measured:
    return Temperature(celsius=host.temperature(profile, sources.thermal))


def storage(profile: Profile, sources: Sources) -> Measured:
    path = sources.storage or layout(profile).state(UI_UNIT)
    found = host.storage(profile, path)
    return Space(free_bytes=found.free, total_bytes=found.total, path=str(path))


def memory(profile: Profile, sources: Sources) -> Measured:
    found = host.memory(profile, sources.meminfo)
    return Space(free_bytes=found.free, total_bytes=found.total)


def load(profile: Profile, sources: Sources) -> Measured:
    found = host.load(profile, sources.loadavg)
    return Loads(one=found.one, five=found.five, fifteen=found.fifteen, cores=found.cores)


def uptime(profile: Profile, sources: Sources) -> Measured:
    return Uptime(seconds=host.uptime(profile, sources.uptime).total_seconds())


def power(profile: Profile, sources: Sources) -> Measured:
    return Supply(undervoltage=host.undervoltage(profile, sources.hwmon))


def fan(profile: Profile, sources: Sources) -> Measured:
    return Fan(rpm=host.fan(profile, sources.hwmon))


def measure(reading: Measured) -> Measure:
    match reading:
        case Temperature(celsius=degrees):
            return f"{degrees:.1f} °C", "the SoC's own sensor", above(degrees, HOT, CRITICAL)
        case Space(path=where):
            within = "" if where is None else f", where {where} lives"
            return usage(host.Usage(reading.total_bytes, reading.free_bytes), within)
        case Loads():
            return (
                f"{reading.one:.2f}",
                f"{reading.five:.2f} over 5 min, {reading.fifteen:.2f} over 15, "
                f"on {reading.cores} cores",
                above(reading.one / reading.cores, BUSY, OVERLOADED),
            )
        case Uptime(seconds=seconds):
            return duration(timedelta(seconds=seconds)), "since boot", Level.OK
        case Supply(undervoltage=True):
            return "under-voltage", "the supply is sagging now", Level.ALERT
        case Supply():
            return "ok", "no under-voltage now", Level.OK
        case Fan(rpm=speed):
            return f"{speed} rpm", "spinning" if speed else "stopped", Level.OK


Reader = Callable[[Profile, Sources], Measured]
READERS: Final[tuple[tuple[str, Reader], ...]] = (
    ("CPU temperature", temperature),
    ("Storage", storage),
    ("Memory", memory),
    ("Load", load),
    ("Uptime", uptime),
    ("Power supply", power),
    ("Fan", fan),
)
SERIES: Final[dict[str, Series]] = {
    "CPU temperature": Series.TEMPERATURE,
    "Storage": Series.STORAGE,
    "Memory": Series.MEMORY,
    "Load": Series.LOAD,
    "Fan": Series.FAN,
}
LABELS: Final = {series: label for label, series in SERIES.items()}
FORECAST: Final = LABELS[Series.STORAGE]


class Monitor:
    def __init__(
        self,
        profile: Profile,
        sources: Sources | None = None,
        past: Past | None = None,
        every: float = EVERY,
    ) -> None:
        self.profile = profile
        self.sources = sources or Sources()
        self.past = past or Past(profile)
        self.every = every
        self._closed = False
        self._latest: list[Gauge] = []
        self._version = 0
        self._fresh = asyncio.Event()
        self._subscribers = 0
        self._ticking: asyncio.Task[None] | None = None

    def gauges(self) -> list[Gauge]:
        sparks = self.past.sparks(DAY, datetime.now(UTC))
        forecast = self.past.outlook()
        return [
            self._gauge(label, reader, sparks, forecast if label == FORECAST else None)
            for label, reader in READERS
        ]

    def history(self, series: Series, span: Span) -> Spark:
        return self.past.sparks(span, datetime.now(UTC))[series]

    def readings(self, since: datetime, until: datetime) -> list[Extent] | None:
        return self.past.extents(since, until) if until - since <= HOUR else None

    def _gauge(
        self, label: str, reader: Reader, sparks: dict[Series, Spark], forecast: str | None
    ) -> Gauge:
        spark = sparks[SERIES[label]] if label in SERIES else None
        try:
            reading = reader(self.profile, self.sources)
        except CapabilityError as error:
            return Gauge(label, UNAVAILABLE, str(error), Level.UNKNOWN, spark)
        value, detail, level = measure(reading)
        if forecast is not None:
            detail = f"{detail}; {forecast}"
        return Gauge(label, value, detail, level, spark, reading)

    def close(self) -> None:
        self._closed = True
        self._fresh.set()
        if self._ticking is not None:
            self._ticking.cancel()

    async def _tick(self) -> None:
        while not self._closed:
            self._latest = await asyncio.to_thread(self.gauges)
            self._version += 1
            fresh, self._fresh = self._fresh, asyncio.Event()
            fresh.set()
            await asyncio.sleep(self.every)

    async def changes(self) -> AsyncIterator[list[Gauge]]:
        self._subscribers += 1
        if self._ticking is None:
            self._ticking = asyncio.create_task(self._tick())
        try:
            seen = 0
            while not self._closed:
                if self._version == seen:
                    await self._fresh.wait()
                    continue
                seen = self._version
                yield self._latest
        finally:
            self._subscribers -= 1
            if not self._subscribers and self._ticking is not None:
                self._ticking.cancel()
                self._ticking = None
