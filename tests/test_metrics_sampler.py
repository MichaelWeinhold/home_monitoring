import asyncio
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from home_platform.capabilities import CapabilityError
from home_platform.metrics.sampler import BATCH, Pi, Sampler
from home_platform.metrics.store import DAY, INTERVAL, KEPT, Readings, Sample, Store
from home_platform.profile import Profile
from home_platform.readiness import Keepalive

START = datetime(2026, 10, 26, 9, 0, tzinfo=UTC)
BOOT = "0f3c2a1b4d5e6f708192a3b4c5d6e7f8"
READINGS = Readings(temperature=50.0, memory=None, storage=None, load=0.5, fan=3200)


class Fake:
    def __init__(self, synchronised: list[bool] | None = None) -> None:
        self._synchronised = iter(synchronised or [])
        self.asked = 0
        self.stop: asyncio.Event | None = None
        self.stop_after = 0
        self.read = 0

    def boot(self) -> str:
        return BOOT

    def synchronised(self) -> bool:
        self.asked += 1
        return next(self._synchronised, True)

    def readings(self) -> Readings:
        self.read += 1
        if self.stop is not None and self.read == self.stop_after:
            self.stop.set()
        return READINGS


class Clock:
    def __init__(self, start: datetime = START) -> None:
        self._ticks: Iterator[int] = iter(range(1_000_000))
        self._start = start
        self.now = start

    def __call__(self) -> datetime:
        self.now = self._start + next(self._ticks) * INTERVAL
        return self.now


def count(location: Path) -> int:
    if not location.exists():
        return 0
    with closing(sqlite3.connect(location)) as connection:
        return int(connection.execute("SELECT COUNT(*) FROM samples").fetchone()[0])


def started(tmp_path: Path, host: Fake, clock: Clock | None = None) -> Sampler:
    return Sampler.started(
        Profile.PRODUCTION, Store(tmp_path / "metrics.db"), host, clock or Clock()
    )


def test_the_development_profile_raises_at_start_and_writes_nothing(tmp_path: Path) -> None:
    with pytest.raises(CapabilityError, match="needs the Raspberry Pi"):
        Sampler.started(Profile.DEVELOPMENT, Store(tmp_path / "metrics.db"), Fake(), Clock())

    assert not (tmp_path / "metrics.db").exists()


def test_samples_are_committed_every_batch_and_not_before(tmp_path: Path) -> None:
    sampler = started(tmp_path, Fake())

    for _ in range(BATCH - 1):
        sampler.tick()
    assert count(tmp_path / "metrics.db") == 0

    sampler.tick()
    assert count(tmp_path / "metrics.db") == BATCH
    assert sampler.pending == []


async def test_a_stop_commits_the_partial_batch(tmp_path: Path) -> None:
    host = Fake()
    sampler = started(tmp_path, host)
    stop = asyncio.Event()
    host.stop, host.stop_after = stop, 3
    sampler.interval = 0.0

    await sampler.run(stop)

    assert count(tmp_path / "metrics.db") == 3


async def test_the_sampler_beats_from_its_tick(tmp_path: Path) -> None:
    host = Fake()
    sampler = started(tmp_path, host)
    stop = asyncio.Event()
    host.stop, host.stop_after = stop, 3
    sampler.interval = 0.0
    beats: list[bool] = []

    class Counted(Keepalive):
        def beat(self) -> bool:
            beats.append(True)
            return True

    sampler.keepalive = Counted(limit=1.0)

    await sampler.run(stop)

    assert len(beats) == 3


def test_nothing_is_sampled_before_the_clock_is_synchronised(tmp_path: Path) -> None:
    host = Fake(synchronised=[False, False])
    sampler = started(tmp_path, host)

    assert sampler.tick() is None
    assert sampler.tick() is None
    sample = sampler.tick()
    sampler.tick()
    sampler.commit()

    assert sample == Sample(START + 3 * INTERVAL, BOOT, READINGS)
    assert count(tmp_path / "metrics.db") == 2
    assert host.asked == 3


def test_a_clock_that_cannot_be_asked_samples_nothing(tmp_path: Path) -> None:
    class Unasked(Fake):
        def synchronised(self) -> bool:
            raise CapabilityError("timedatectl show failed")

    sampler = started(tmp_path, Unasked())

    assert sampler.tick() is None
    sampler.commit()
    assert count(tmp_path / "metrics.db") == 0


def test_the_series_is_pruned_at_start_and_once_a_day(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")
    store.append([Sample(START - KEPT - INTERVAL, BOOT, READINGS)])
    clock = Clock()
    sampler = Sampler.started(Profile.PRODUCTION, store, Fake(), clock)
    assert count(tmp_path / "metrics.db") == 0

    sampler.tick()
    sampler.commit()
    store.append([Sample(START + INTERVAL - KEPT, BOOT, READINGS)])
    sampler.pruned = clock.now - DAY
    sampler.tick()
    sampler.commit()

    assert count(tmp_path / "metrics.db") == 2


def test_on_a_host_without_the_readings_each_one_is_missing(tmp_path: Path) -> None:
    readings = Pi(Profile.DEVELOPMENT, tmp_path).readings()

    assert readings == Readings(temperature=None, memory=None, storage=None, load=None, fan=None)
