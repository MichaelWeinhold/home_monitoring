import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Final

from home_platform.boots import ledger
from home_platform.boots.ledger import WORDS, Ledger, LedgerError, Reason
from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.metrics import store
from home_platform.metrics.forecast import WINDOW, forecast, outlook
from home_platform.metrics.store import Bounds, Bucket, Extremes, Gap, History, Store
from home_platform.profile import Profile

WIDTH: Final = 288
HEIGHT: Final = 48
DEVELOPMENT: Final = "no history — the host's readings are not available on the development profile"
EMPTY: Final = "no history recorded yet"
QUIET: Final = "nothing recorded in this range"
OFF: Final = "the Pi was off"
STOPPED: Final = "the sampler was not running"
UNREAD: Final = "the history could not be read: {}"
HOUR: Final = timedelta(hours=1)
UNSAID: Final = frozenset({Reason.FIRST_BOOT, Reason.RUNNING})


class Series(StrEnum):
    TEMPERATURE = "temperature"
    STORAGE = "storage"
    MEMORY = "memory"
    LOAD = "load"
    FAN = "fan"


@dataclass(frozen=True, slots=True)
class Span:
    name: str
    length: timedelta
    width: timedelta


DAY: Final = Span("24 hours", timedelta(days=1), timedelta(minutes=5))
SPANS: Final[dict[int, Span]] = {
    7: Span("7 days", timedelta(days=7), timedelta(minutes=30)),
    90: Span("90 days", timedelta(days=90), timedelta(hours=6)),
}


def used(free: float | None, total: float | None) -> float | None:
    if free is None or not total:
        return None
    return 1 - free / total


Value = Callable[[Bucket], float | None]
VALUES: Final[dict[Series, Value]] = {
    Series.TEMPERATURE: lambda bucket: bucket.temperature,
    Series.STORAGE: lambda bucket: used(bucket.storage_free, bucket.storage_total),
    Series.MEMORY: lambda bucket: used(bucket.memory_available, bucket.memory_total),
    Series.LOAD: lambda bucket: bucket.load,
    Series.FAN: lambda bucket: bucket.fan,
}
FORMATS: Final[dict[Series, str]] = {
    Series.TEMPERATURE: "{:.1f} °C",
    Series.STORAGE: "{:.0%}",
    Series.MEMORY: "{:.0%}",
    Series.LOAD: "{:.2f}",
    Series.FAN: "{:.0f} rpm",
}
EXTENTS: Final[dict[Series, Callable[[Extremes], Bounds]]] = {
    Series.TEMPERATURE: lambda extremes: extremes.temperature,
    Series.STORAGE: lambda extremes: extremes.storage,
    Series.MEMORY: lambda extremes: extremes.memory,
    Series.LOAD: lambda extremes: extremes.load,
    Series.FAN: lambda extremes: extremes.fan,
}
CAPTIONS: Final[dict[Series, str]] = {
    Series.TEMPERATURE: "the temperature, not the firmware's throttle flag",
}


@dataclass(frozen=True, slots=True)
class Mark:
    x: float
    width: float
    start: datetime
    end: datetime
    label: str


@dataclass(frozen=True, slots=True)
class Sample:
    at: datetime
    value: float


@dataclass(frozen=True, slots=True)
class Spark:
    series: Series
    span: Span
    note: str | None = None
    lines: list[str] = field(default_factory=list)
    marks: list[Mark] = field(default_factory=list)
    low: str = ""
    high: str = ""
    last: datetime | None = None
    samples: list[list[Sample]] = field(default_factory=list)
    bounds: tuple[float, float] | None = None

    @property
    def caption(self) -> str:
        return CAPTIONS.get(self.series, "")


@dataclass(frozen=True, slots=True)
class Extent:
    series: Series
    note: str | None = None
    low: str = ""
    high: str = ""
    bounds: tuple[float, float] | None = None


def extent(series: Series, extremes: Extremes) -> Extent:
    found = EXTENTS[series](extremes)
    if found is None:
        return Extent(series, QUIET)
    form = FORMATS[series]
    low, high = found
    return Extent(series, low=form.format(low), high=form.format(high), bounds=(low, high))


def label(gap: Gap, boots: Ledger) -> str:
    if not gap.rebooted:
        return STOPPED
    row = boots.find(gap.boot)
    reason = None if row is None else boots.cause(row)
    if reason is None or reason in UNSAID:
        return OFF
    return f"{OFF} — {WORDS[reason]}"


def broken(before: Bucket, after: Bucket, gaps: list[Gap]) -> bool:
    return any(before.start <= gap.start < after.start for gap in gaps)


def runs(buckets: list[Bucket], gaps: list[Gap], value: Value) -> Iterator[list[Bucket]]:
    run: list[Bucket] = []
    for bucket in buckets:
        if value(bucket) is None or (run and broken(run[-1], bucket, gaps)):
            if run:
                yield run
            run = []
        if value(bucket) is not None:
            run.append(bucket)
    if run:
        yield run


def spark(series: Series, span: Span, since: datetime, history: History, boots: Ledger) -> Spark:
    value = VALUES[series]
    values = [reading for bucket in history.buckets if (reading := value(bucket)) is not None]
    if not values:
        return Spark(series, span, EMPTY if history.last is None else QUIET)
    low, high = min(values), max(values)
    scale = span.length.total_seconds()

    def x(moment: datetime) -> float:
        return round(min(WIDTH, (moment - since).total_seconds() / scale * WIDTH), 1)

    def y(reading: float) -> float:
        share = 0.5 if high == low else (reading - low) / (high - low)
        return round(HEIGHT - 2 - share * (HEIGHT - 4), 1)

    def points(run: list[Bucket]) -> str:
        coordinates = [
            f"{x(bucket.start + span.width / 2)},{y(reading)}"
            for bucket in run
            if (reading := value(bucket)) is not None
        ]
        return " ".join(coordinates * 2 if len(coordinates) == 1 else coordinates)

    def sampled(run: list[Bucket]) -> list[Sample]:
        return [
            Sample(bucket.start + span.width / 2, reading)
            for bucket in run
            if (reading := value(bucket)) is not None
        ]

    form = FORMATS[series]
    together = list(runs(history.buckets, history.gaps, value))
    return Spark(
        series,
        span,
        lines=[points(run) for run in together],
        marks=[
            Mark(
                x(gap.start),
                round(x(gap.end) - x(gap.start), 1),
                gap.start,
                gap.end,
                label(gap, boots),
            )
            for gap in history.gaps
        ],
        low=form.format(low),
        high=form.format(high),
        last=history.last,
        samples=[sampled(run) for run in together],
        bounds=(low, high),
    )


class Past:
    def __init__(
        self, profile: Profile, metrics: Path | None = None, boots: Path | None = None
    ) -> None:
        self.profile = profile
        self._store = Store(metrics or store.path(profile))
        self._boots = boots or ledger.path(profile)

    def sparks(self, span: Span, now: datetime) -> dict[Series, Spark]:
        since = now - span.length
        try:
            require(Capability.PI_HARDWARE, self.profile)
            history = self._store.history(since, now, span.width)
        except CapabilityError:
            return {series: Spark(series, span, DEVELOPMENT) for series in Series}
        except sqlite3.Error as error:
            return {series: Spark(series, span, UNREAD.format(error)) for series in Series}
        boots = self._ledger()
        return {series: spark(series, span, since, history, boots) for series in Series}

    def extents(self, since: datetime, until: datetime) -> list[Extent]:
        try:
            require(Capability.PI_HARDWARE, self.profile)
            extremes = self._store.extremes(since, until)
        except CapabilityError:
            return [Extent(series, DEVELOPMENT) for series in Series]
        except sqlite3.Error as error:
            return [Extent(series, UNREAD.format(error)) for series in Series]
        if extremes.samples:
            return [extent(series, extremes) for series in Series]
        note = self._absence(extremes)
        return [Extent(series, note) for series in Series]

    def _absence(self, extremes: Extremes) -> str:
        if not extremes.recorded:
            return EMPTY
        if extremes.gap is None:
            return QUIET
        return label(extremes.gap, self._ledger())

    def outlook(self) -> str | None:
        try:
            require(Capability.PI_HARDWARE, self.profile)
            return outlook(forecast(self._store.trend(WINDOW)))
        except (CapabilityError, sqlite3.Error):
            return None

    def _ledger(self) -> Ledger:
        try:
            return ledger.read(self._boots)
        except LedgerError:
            return Ledger()
