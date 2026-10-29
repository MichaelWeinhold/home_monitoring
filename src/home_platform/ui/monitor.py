import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Final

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


class Level(StrEnum):
    OK = "ok"
    WARN = "warn"
    ALERT = "alert"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Gauge:
    label: str
    value: str
    detail: str
    level: Level
    spark: Spark | None = None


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


def temperature(profile: Profile, sources: Sources) -> Measure:
    degrees = host.temperature(profile, sources.thermal)
    return f"{degrees:.1f} °C", "the SoC's own sensor", above(degrees, HOT, CRITICAL)


def storage(profile: Profile, sources: Sources) -> Measure:
    path = sources.storage or layout(profile).state(UI_UNIT)
    return usage(host.storage(profile, path), f", where {path} lives")


def memory(profile: Profile, sources: Sources) -> Measure:
    return usage(host.memory(profile, sources.meminfo), "")


def load(profile: Profile, sources: Sources) -> Measure:
    reading = host.load(profile, sources.loadavg)
    return (
        f"{reading.one:.2f}",
        f"{reading.five:.2f} over 5 min, {reading.fifteen:.2f} over 15, on {reading.cores} cores",
        above(reading.one / reading.cores, BUSY, OVERLOADED),
    )


def uptime(profile: Profile, sources: Sources) -> Measure:
    return duration(host.uptime(profile, sources.uptime)), "since boot", Level.OK


def power(profile: Profile, sources: Sources) -> Measure:
    if host.undervoltage(profile, sources.hwmon):
        return "under-voltage", "the supply is sagging now", Level.ALERT
    return "ok", "no under-voltage now", Level.OK


def fan(profile: Profile, sources: Sources) -> Measure:
    speed = host.fan(profile, sources.hwmon)
    return f"{speed} rpm", "spinning" if speed else "stopped", Level.OK


Reader = Callable[[Profile, Sources], Measure]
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
        self, profile: Profile, sources: Sources | None = None, past: Past | None = None
    ) -> None:
        self.profile = profile
        self.sources = sources or Sources()
        self.past = past or Past(profile)
        self._closed = asyncio.Event()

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
            value, detail, level = reader(self.profile, self.sources)
        except CapabilityError as error:
            value, detail, level = UNAVAILABLE, str(error), Level.UNKNOWN
        if forecast is not None:
            detail = f"{detail}; {forecast}"
        return Gauge(label, value, detail, level, spark)

    def close(self) -> None:
        self._closed.set()

    async def changes(self, every: float) -> AsyncIterator[list[Gauge]]:
        while not self._closed.is_set():
            yield self.gauges()
            with suppress(TimeoutError):
                await asyncio.wait_for(self._closed.wait(), every)
