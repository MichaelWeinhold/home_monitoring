import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

from home_platform.host import Usage
from home_platform.profile import Profile, layout
from home_platform.registry import METRICS_UNIT

SERVICE: Final = "metrics"
FILENAME: Final = "metrics.db"
INTERVAL: Final = timedelta(seconds=60)
KEPT: Final = timedelta(days=90)
DAY: Final = timedelta(days=1)
CEILING: Final = 64 << 20
SCHEMA: Final = """
CREATE TABLE IF NOT EXISTS samples (
    at                INTEGER PRIMARY KEY,
    boot              TEXT NOT NULL,
    temperature       REAL,
    memory_available  INTEGER,
    memory_total      INTEGER,
    storage_free      INTEGER,
    storage_total     INTEGER,
    load              REAL,
    fan               INTEGER
) STRICT;
CREATE TABLE IF NOT EXISTS sent (
    id  INTEGER PRIMARY KEY CHECK (id = 1),
    at  INTEGER NOT NULL
) STRICT;
"""
INSERT: Final = """
INSERT OR REPLACE INTO samples (
    at, boot, temperature, memory_available, memory_total,
    storage_free, storage_total, load, fan
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""
BUCKETS: Final = """
SELECT (at - :since) / :width,
    AVG(temperature), AVG(memory_available), AVG(memory_total),
    AVG(storage_free), AVG(storage_total), AVG(load), AVG(fan)
FROM samples WHERE at >= :since AND at < :until GROUP BY 1 ORDER BY 1
"""
GAPS: Final = """
SELECT previous, at, previous_boot != boot, boot FROM (
    SELECT at, boot,
        LAG(at) OVER (ORDER BY at) AS previous,
        LAG(boot) OVER (ORDER BY at) AS previous_boot
    FROM samples WHERE at >= :since AND at < :until
) WHERE at - previous > :apart ORDER BY at
"""
EXTREMES: Final = """
SELECT COUNT(*),
    MIN(temperature), MAX(temperature),
    MIN(1.0 - CAST(storage_free AS REAL) / NULLIF(storage_total, 0)),
    MAX(1.0 - CAST(storage_free AS REAL) / NULLIF(storage_total, 0)),
    MIN(1.0 - CAST(memory_available AS REAL) / NULLIF(memory_total, 0)),
    MAX(1.0 - CAST(memory_available AS REAL) / NULLIF(memory_total, 0)),
    MIN(load), MAX(load), MIN(fan), MAX(fan)
FROM samples WHERE at >= :since AND at < :until
"""
BEFORE: Final = "SELECT at, boot FROM samples WHERE at < :since ORDER BY at DESC LIMIT 1"
AFTER: Final = "SELECT at, boot FROM samples WHERE at >= :until ORDER BY at LIMIT 1"
LATEST: Final = "SELECT boot, MAX(at) FROM samples GROUP BY boot"
NEWEST: Final = """
SELECT at, storage_total FROM samples
WHERE storage_free IS NOT NULL AND storage_total IS NOT NULL ORDER BY at DESC LIMIT 1
"""
TREND: Final = """
SELECT COUNT(DISTINCT at / 86400), AVG(at - :since), AVG(storage_free),
    AVG((at - :since) * (at - :since)), AVG((at - :since) * storage_free)
FROM samples
WHERE at > :since AND storage_free IS NOT NULL AND storage_total IS NOT NULL
"""
USED: Final = (
    "SELECT (page_count - freelist_count) * page_size "
    "FROM pragma_page_count, pragma_freelist_count, pragma_page_size"
)


@dataclass(frozen=True, slots=True)
class Readings:
    temperature: float | None
    memory: Usage | None
    storage: Usage | None
    load: float | None
    fan: int | None


@dataclass(frozen=True, slots=True)
class Trend:
    at: datetime
    days: int
    free: float
    slope: float
    total: int


@dataclass(frozen=True, slots=True)
class Sample:
    at: datetime
    boot: str
    readings: Readings


@dataclass(frozen=True, slots=True)
class Bucket:
    start: datetime
    temperature: float | None
    memory_available: float | None
    memory_total: float | None
    storage_free: float | None
    storage_total: float | None
    load: float | None
    fan: float | None


@dataclass(frozen=True, slots=True)
class Gap:
    start: datetime
    end: datetime
    rebooted: bool
    boot: str


@dataclass(frozen=True, slots=True)
class History:
    buckets: list[Bucket] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    last: datetime | None = None


Bounds = tuple[float, float] | None


def bounds(low: float | None, high: float | None) -> Bounds:
    return None if low is None or high is None else (low, high)


@dataclass(frozen=True, slots=True)
class Extremes:
    samples: int = 0
    temperature: Bounds = None
    storage: Bounds = None
    memory: Bounds = None
    load: Bounds = None
    fan: Bounds = None
    recorded: bool = False
    gap: Gap | None = None


def path(profile: Profile) -> Path:
    return layout(profile).state(METRICS_UNIT) / FILENAME


def epoch(moment: datetime) -> int:
    return int(moment.timestamp())


def moment(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def row(sample: Sample) -> tuple[int | float | str | None, ...]:
    readings = sample.readings
    memory, storage = readings.memory, readings.storage
    return (
        epoch(sample.at),
        sample.boot,
        readings.temperature,
        None if memory is None else memory.free,
        None if memory is None else memory.total,
        None if storage is None else storage.free,
        None if storage is None else storage.total,
        readings.load,
        readings.fan,
    )


class Store:
    def __init__(self, location: Path, ceiling: int = CEILING) -> None:
        self._location = location
        self._ceiling = ceiling

    @contextmanager
    def _writing(self) -> Iterator[sqlite3.Connection]:
        self._location.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self._location)) as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = NORMAL")
            with connection:
                connection.executescript(SCHEMA)
                yield connection

    @contextmanager
    def held(self) -> Iterator[None]:
        with self._writing():
            yield

    def append(self, samples: Sequence[Sample]) -> None:
        with self._writing() as connection:
            connection.executemany(INSERT, [row(sample) for sample in samples])

    def prune(self, now: datetime) -> int:
        with self._writing() as connection:
            before = connection.total_changes
            connection.execute("DELETE FROM samples WHERE at < ?", (epoch(now - KEPT),))
            while connection.execute(USED).fetchone()[0] > self._ceiling:
                oldest = connection.execute("SELECT MIN(at) FROM samples").fetchone()[0]
                if oldest is None:
                    break
                cutoff = oldest + int(DAY.total_seconds())
                connection.execute("DELETE FROM samples WHERE at < ?", (cutoff,))
            return connection.total_changes - before

    @contextmanager
    def _reading(self) -> Iterator[sqlite3.Connection]:
        written = self._location.with_name(f"{self._location.name}-wal").exists()
        uri = f"{self._location.resolve().as_uri()}?{'mode=ro' if written else 'immutable=1'}"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            yield connection

    def history(self, since: datetime, until: datetime, width: timedelta) -> History:
        if not self._location.exists():
            return History()
        window = {
            "since": epoch(since),
            "until": epoch(until),
            "width": int(width.total_seconds()),
            "apart": int(2 * INTERVAL.total_seconds()),
        }
        with self._reading() as connection:
            buckets = connection.execute(BUCKETS, window).fetchall()
            gaps = connection.execute(GAPS, window).fetchall()
            last = connection.execute("SELECT MAX(at) FROM samples").fetchone()[0]
        return History(
            buckets=[Bucket(since + slot * width, *values) for slot, *values in buckets],
            gaps=[
                Gap(moment(start), moment(end), bool(rebooted), boot)
                for start, end, rebooted, boot in gaps
            ],
            last=None if last is None else moment(last),
        )

    def extremes(self, since: datetime, until: datetime) -> Extremes:
        if not self._location.exists():
            return Extremes()
        window = {"since": epoch(since), "until": epoch(until)}
        with self._reading() as connection:
            samples, *values = connection.execute(EXTREMES, window).fetchone()
            before = connection.execute(BEFORE, window).fetchone()
            after = connection.execute(AFTER, window).fetchone()
        apart = 2 * INTERVAL.total_seconds()
        gap = None
        if not samples and before and after and after[0] - before[0] > apart:
            gap = Gap(moment(before[0]), moment(after[0]), before[1] != after[1], after[1])
        temperature, storage, memory, load, fan = (
            bounds(low, high) for low, high in zip(values[::2], values[1::2], strict=True)
        )
        return Extremes(
            samples, temperature, storage, memory, load, fan, bool(samples or before), gap
        )

    def latest(self) -> dict[str, datetime]:
        if not self._location.exists():
            return {}
        with self._reading() as connection:
            rows = connection.execute(LATEST).fetchall()
        return {boot: moment(at) for boot, at in rows}

    def trend(self, length: timedelta) -> Trend | None:
        if not self._location.exists():
            return None
        with self._reading() as connection:
            latest = connection.execute(NEWEST).fetchone()
            if latest is None:
                return None
            at, total = latest
            since = at - int(length.total_seconds())
            days, x, y, xx, xy = connection.execute(TREND, {"since": since}).fetchone()
        spread = xx - x * x
        slope = (xy - x * y) / spread if spread > 0 else 0.0
        return Trend(moment(at), days, y + slope * (at - since - x), slope, total)

    def sent(self) -> datetime | None:
        with self._writing() as connection:
            row = connection.execute("SELECT at FROM sent").fetchone()
        return None if row is None else moment(row[0])

    def mark(self, at: datetime) -> None:
        with self._writing() as connection:
            connection.execute("INSERT OR REPLACE INTO sent (id, at) VALUES (1, ?)", (epoch(at),))
