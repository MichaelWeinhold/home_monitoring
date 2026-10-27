import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from home_platform.host import Usage
from home_platform.metrics.store import (
    DAY,
    INTERVAL,
    KEPT,
    Extremes,
    Gap,
    History,
    Readings,
    Sample,
    Store,
    epoch,
)

START = datetime(2026, 10, 26, 9, 0, tzinfo=UTC)
BOOT = "0f3c2a1b4d5e6f708192a3b4c5d6e7f8"
NEXT_BOOT = "a3b4c5d6e7f80f3c2a1b4d5e6f708192"
GIB = 1 << 30


def readings(temperature: float | None = 50.0) -> Readings:
    return Readings(
        temperature=temperature,
        memory=Usage(total=4 * GIB, free=3 * GIB),
        storage=Usage(total=58 * GIB, free=45 * GIB),
        load=0.5,
        fan=3200,
    )


def minutes(first: int, last: int, boot: str = BOOT, start: datetime = START) -> list[Sample]:
    return [Sample(start + n * INTERVAL, boot, readings()) for n in range(first, last)]


def rows(location: Path) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(location)) as connection:
        return connection.execute("SELECT * FROM samples ORDER BY at").fetchall()


def times(location: Path) -> list[int]:
    with closing(sqlite3.connect(location)) as connection:
        return [int(at) for (at,) in connection.execute("SELECT at FROM samples ORDER BY at")]


def test_a_sample_is_one_row_with_every_reading(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")

    store.append(minutes(0, 1))

    assert rows(tmp_path / "metrics.db") == [
        (epoch(START), BOOT, 50.0, 3 * GIB, 4 * GIB, 45 * GIB, 58 * GIB, 0.5, 3200)
    ]


def test_a_missing_reading_is_null_and_the_row_is_still_written(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")
    absent = Readings(temperature=None, memory=None, storage=None, load=None, fan=None)

    store.append([Sample(START, BOOT, absent)])

    assert rows(tmp_path / "metrics.db") == [
        (epoch(START), BOOT, None, None, None, None, None, None, None)
    ]


def test_the_file_is_wal_and_the_table_strict(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")
    store.append(minutes(0, 1))

    with closing(sqlite3.connect(tmp_path / "metrics.db")) as connection:
        mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
        strict = connection.execute(
            "SELECT strict FROM pragma_table_list WHERE name = 'samples'"
        ).fetchone()[0]

    assert (mode, strict) == ("wal", 1)


def test_rows_older_than_kept_are_pruned(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")
    old = START - KEPT - INTERVAL
    store.append([Sample(old, BOOT, readings()), *minutes(0, 2)])

    assert store.prune(START) == 1
    assert times(tmp_path / "metrics.db") == [
        epoch(START),
        epoch(START + INTERVAL),
    ]


def test_past_the_ceiling_the_oldest_day_goes_until_the_file_fits(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db", ceiling=256 << 10)
    per_day = int(DAY / INTERVAL)
    store.append(minutes(0, 4 * per_day))

    store.prune(START + 4 * DAY)

    kept = times(tmp_path / "metrics.db")
    assert kept
    assert kept[-1] == epoch(START + (4 * per_day - 1) * INTERVAL)
    assert kept[0] >= epoch(START + DAY)
    assert len(kept) % per_day == 0


def test_history_averages_each_bucket(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")
    store.append(
        [
            Sample(START, BOOT, readings(40.0)),
            Sample(START + INTERVAL, BOOT, readings(60.0)),
            Sample(START + 2 * INTERVAL, BOOT, readings(None)),
            Sample(START + 3 * INTERVAL, BOOT, readings(70.0)),
        ]
    )

    history = store.history(START, START + 4 * INTERVAL, 2 * INTERVAL)

    assert [(bucket.start, bucket.temperature) for bucket in history.buckets] == [
        (START, 50.0),
        (START + 2 * INTERVAL, 70.0),
    ]
    assert history.buckets[0].fan == 3200.0
    assert history.last == START + 3 * INTERVAL


def test_a_gap_says_whether_the_boot_changed_across_it(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")
    store.append(
        [
            *minutes(0, 3),
            *minutes(10, 12),
            *minutes(30, 31, boot=NEXT_BOOT),
        ]
    )

    history = store.history(START, START + DAY, timedelta(hours=1))

    assert history.gaps == [
        Gap(START + 2 * INTERVAL, START + 10 * INTERVAL, rebooted=False, boot=BOOT),
        Gap(START + 11 * INTERVAL, START + 30 * INTERVAL, rebooted=True, boot=NEXT_BOOT),
    ]


def test_two_intervals_apart_is_not_yet_a_gap(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")
    store.append([Sample(START, BOOT, readings()), Sample(START + 2 * INTERVAL, BOOT, readings())])

    assert store.history(START, START + DAY, DAY).gaps == []


def test_an_absent_series_is_an_empty_history_and_is_not_created(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")

    assert store.history(START, START + DAY, DAY) == History()
    assert not (tmp_path / "metrics.db").exists()


def test_latest_names_each_boots_last_committed_sample(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")
    store.append(minutes(0, 10) + minutes(20, 25, NEXT_BOOT))

    assert store.latest() == {
        BOOT: START + 9 * INTERVAL,
        NEXT_BOOT: START + 24 * INTERVAL,
    }


def test_latest_of_a_missing_file_is_empty(tmp_path: Path) -> None:
    assert Store(tmp_path / "metrics.db").latest() == {}


def read_only(location: Path) -> None:
    for path in location.parent.iterdir():
        path.chmod(0o444)
    location.parent.chmod(0o555)


def writable(location: Path) -> None:
    location.parent.chmod(0o755)
    for path in location.parent.iterdir():
        path.chmod(0o644)


def test_a_reader_that_may_not_write_reads_while_the_sampler_holds_the_file(
    tmp_path: Path,
) -> None:
    location = tmp_path / "metrics" / "metrics.db"
    store = Store(location)
    store.append(minutes(0, 3))
    with store.held():
        store.append(minutes(3, 5))
        read_only(location)
        try:
            assert Path(f"{location}-wal").exists()
            assert Store(location).latest() == {BOOT: START + 4 * INTERVAL}
        finally:
            writable(location)


def test_a_reader_that_may_not_write_reads_once_the_sampler_has_stopped(
    tmp_path: Path,
) -> None:
    location = tmp_path / "metrics" / "metrics.db"
    Store(location).append(minutes(0, 5))
    read_only(location)
    try:
        assert not Path(f"{location}-wal").exists()
        history = Store(location).history(START, START + 5 * INTERVAL, INTERVAL)
        assert len(history.buckets) == 5
    finally:
        writable(location)


def test_extremes_are_the_lowest_and_highest_sample_of_each_reading(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")
    store.append(
        [
            Sample(START, BOOT, readings(48.5)),
            Sample(START + INTERVAL, BOOT, readings(None)),
            Sample(START + 2 * INTERVAL, BOOT, readings(61.0)),
            Sample(START + 10 * INTERVAL, BOOT, readings(90.0)),
        ]
    )

    extremes = store.extremes(START, START + 10 * INTERVAL)

    assert extremes.samples == 3
    assert extremes.temperature == (48.5, 61.0)
    assert extremes.storage == (1 - 45 / 58, 1 - 45 / 58)
    assert extremes.memory == (0.25, 0.25)
    assert extremes.load == (0.5, 0.5)
    assert extremes.fan == (3200.0, 3200.0)
    assert extremes.gap is None


def test_an_empty_window_carries_the_gap_its_neighbours_bound(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")
    store.append([*minutes(0, 5), *minutes(30, 35), *minutes(60, 65, NEXT_BOOT)])

    stopped = store.extremes(START + 10 * INTERVAL, START + 20 * INTERVAL)
    off = store.extremes(START + 40 * INTERVAL, START + 50 * INTERVAL)

    assert stopped.samples == 0
    assert stopped.temperature is None
    assert stopped.gap == Gap(START + 4 * INTERVAL, START + 30 * INTERVAL, False, BOOT)
    assert off.gap == Gap(START + 34 * INTERVAL, START + 60 * INTERVAL, True, NEXT_BOOT)


def test_an_empty_window_with_nothing_before_it_was_never_recorded(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")
    store.append(minutes(30, 35))

    before = store.extremes(START, START + 10 * INTERVAL)
    after = store.extremes(START + 40 * INTERVAL, START + 50 * INTERVAL)

    assert (before.recorded, before.gap) == (False, None)
    assert (after.recorded, after.gap) == (True, None)


def test_an_absent_store_has_no_extremes_and_is_not_created(tmp_path: Path) -> None:
    assert Store(tmp_path / "metrics.db").extremes(START, START + DAY) == Extremes()
    assert not (tmp_path / "metrics.db").exists()
