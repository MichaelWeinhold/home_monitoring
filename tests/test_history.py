from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from home_platform.boots.ledger import Clock, Evidence, Ledger, Reason, Row, write
from home_platform.host import Usage
from home_platform.metrics.store import INTERVAL, Bucket, Gap, Readings, Sample, Store
from home_platform.profile import Profile
from home_platform.ui.history import (
    DAY,
    DEVELOPMENT,
    EMPTY,
    OFF,
    QUIET,
    SPANS,
    STOPPED,
    Past,
    Series,
    label,
    runs,
)

NOW = datetime(2026, 10, 26, 12, 0, tzinfo=UTC)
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


def minutes(first: int, last: int, boot: str = BOOT) -> list[Sample]:
    return [Sample(NOW + n * INTERVAL, boot, readings()) for n in range(first, last)]


def bucket(minute: int, temperature: float | None = 50.0) -> Bucket:
    return Bucket(NOW + minute * INTERVAL, temperature, 3.0, 4.0, 45.0, 58.0, 0.5, 3200.0)


def resolved(boot: str, reason: Reason) -> Row:
    return Row(boot=boot, reason=reason, evidence=Evidence(archive=False, clock=Clock()))


def past(root: Path, profile: Profile = Profile.PRODUCTION) -> Past:
    return Past(profile, root / "metrics.db", root / "boot-ledger.json")


def temperatures(buckets: list[Bucket], gaps: list[Gap]) -> list[list[int]]:
    return [
        [int((each.start - NOW) / INTERVAL) for each in run]
        for run in runs(buckets, gaps, lambda each: each.temperature)
    ]


def test_a_line_breaks_at_a_gap_and_at_a_missing_reading() -> None:
    buckets = [bucket(0), bucket(5), bucket(20), bucket(25, None), bucket(30)]
    gaps = [Gap(NOW + 6 * INTERVAL, NOW + 20 * INTERVAL, rebooted=False, boot=BOOT)]

    assert temperatures(buckets, gaps) == [[0, 5], [20], [30]]


def test_a_gap_inside_one_boot_is_the_sampler_and_never_the_ledger() -> None:
    gap = Gap(NOW, NOW + DAY.width, rebooted=False, boot=BOOT)
    ledger = Ledger(rows=(resolved(BOOT, Reason.POWER_LOSS),))

    assert label(gap, ledger) == STOPPED


def test_a_gap_across_boots_takes_its_reason_from_the_ledger() -> None:
    gap = Gap(NOW, NOW + DAY.width, rebooted=True, boot=NEXT_BOOT)
    ledger = Ledger(
        rows=(resolved(BOOT, Reason.SCHEDULED_HALT), Row(boot=NEXT_BOOT, predecessor=BOOT))
    )

    assert label(gap, ledger) == f"{OFF} — the scheduled halt"


def test_a_gap_across_boots_the_ledger_does_not_hold_says_only_that_the_pi_was_off() -> None:
    gap = Gap(NOW, NOW + DAY.width, rebooted=True, boot=NEXT_BOOT)

    assert label(gap, Ledger()) == OFF
    assert label(gap, Ledger(rows=(Row(boot=NEXT_BOOT),))) == OFF


def test_a_crash_says_its_causes_are_not_told_apart() -> None:
    gap = Gap(NOW, NOW + DAY.width, rebooted=True, boot=NEXT_BOOT)
    ledger = Ledger(
        rows=(resolved(BOOT, Reason.CRASH_OR_RESET), Row(boot=NEXT_BOOT, predecessor=BOOT))
    )

    assert "not told apart" in label(gap, ledger)


def test_the_development_profile_has_no_history_and_says_why(tmp_path: Path) -> None:
    Store(tmp_path / "metrics.db").append(minutes(-10, 0))

    sparks = past(tmp_path, Profile.DEVELOPMENT).sparks(DAY, NOW)

    assert {spark.note for spark in sparks.values()} == {DEVELOPMENT}


def test_an_absent_store_has_recorded_nothing_yet(tmp_path: Path) -> None:
    sparks = past(tmp_path).sparks(DAY, NOW)

    assert {spark.note for spark in sparks.values()} == {EMPTY}
    assert not (tmp_path / "metrics.db").exists()


def test_a_store_with_nothing_in_range_says_so_rather_than_empty(tmp_path: Path) -> None:
    Store(tmp_path / "metrics.db").append(minutes(-3 * 24 * 60, -3 * 24 * 60 + 5))

    assert past(tmp_path).sparks(DAY, NOW)[Series.LOAD].note == QUIET


def test_a_sparkline_ends_at_the_last_commit_and_draws_each_gap(tmp_path: Path) -> None:
    Store(tmp_path / "metrics.db").append(
        [*minutes(-120, -100), *minutes(-90, -60), *minutes(-40, -20, NEXT_BOOT)]
    )
    write(
        tmp_path / "boot-ledger.json",
        Ledger(rows=(resolved(BOOT, Reason.POWER_LOSS), Row(boot=NEXT_BOOT, predecessor=BOOT))),
    )

    spark = past(tmp_path).sparks(DAY, NOW)[Series.STORAGE]

    assert spark.note is None
    assert spark.last == NOW - 21 * INTERVAL
    assert len(spark.samples) == 3
    assert [mark.label for mark in spark.marks] == [STOPPED, f"{OFF} — a power loss"]
    assert spark.bounds == pytest.approx((0.224, 0.224), abs=0.001)


def test_an_unreadable_ledger_leaves_the_gap_unexplained_and_the_line_drawn(
    tmp_path: Path,
) -> None:
    Store(tmp_path / "metrics.db").append([*minutes(-60, -50), *minutes(-20, -10, NEXT_BOOT)])
    (tmp_path / "boot-ledger.json").write_text("{", encoding="utf-8")

    spark = past(tmp_path).sparks(DAY, NOW)[Series.TEMPERATURE]

    assert [mark.label for mark in spark.marks] == [OFF]
    assert spark.caption == "the temperature, not the firmware's throttle flag"


def test_the_long_ranges_are_coarser_than_the_day() -> None:
    assert [span.width for span in SPANS.values()] == sorted(span.width for span in SPANS.values())
    assert all(span.width > DAY.width for span in SPANS.values())
    assert all(span.length / span.width <= 400 for span in [DAY, *SPANS.values()])
    assert SPANS[90].length == timedelta(days=90)
