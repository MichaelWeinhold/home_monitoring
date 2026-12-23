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
from home_platform.metrics.store import Bucket, Gap, History, Store
from home_platform.profile import Profile

DEVELOPMENT: Final = "no history — the host's readings are not available on the development profile"
EMPTY: Final = "no history recorded yet"
QUIET: Final = "nothing recorded in this range"
OFF: Final = "the Pi was off"
STOPPED: Final = "the sampler was not running"
UNREAD: Final = "the history could not be read: {}"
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
CAPTIONS: Final[dict[Series, str]] = {
    Series.TEMPERATURE: "the temperature, not the firmware's throttle flag",
}


@dataclass(frozen=True, slots=True)
class Mark:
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
    marks: list[Mark] = field(default_factory=list)
    last: datetime | None = None
    samples: list[list[Sample]] = field(default_factory=list)
    bounds: tuple[float, float] | None = None

    @property
    def caption(self) -> str:
        return CAPTIONS.get(self.series, "")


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


def spark(series: Series, span: Span, history: History, boots: Ledger) -> Spark:
    value = VALUES[series]
    values = [reading for bucket in history.buckets if (reading := value(bucket)) is not None]
    if not values:
        return Spark(series, span, EMPTY if history.last is None else QUIET)

    def sampled(run: list[Bucket]) -> list[Sample]:
        return [
            Sample(bucket.start + span.width / 2, reading)
            for bucket in run
            if (reading := value(bucket)) is not None
        ]

    return Spark(
        series,
        span,
        marks=[Mark(gap.start, gap.end, label(gap, boots)) for gap in history.gaps],
        last=history.last,
        samples=[sampled(run) for run in runs(history.buckets, history.gaps, value)],
        bounds=(min(values), max(values)),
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
        return {series: spark(series, span, history, boots) for series in Series}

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
