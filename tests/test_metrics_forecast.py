from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from home_platform.bus.contracts import Notification, Severity
from home_platform.bus.memory import MemoryBus
from home_platform.host import Usage
from home_platform.metrics.forecast import STEADY, TITLE, UNKNOWN, Alarm, forecast, outlook
from home_platform.metrics.store import Readings, Sample, Store
from home_platform.notify.rules import Rule, Rules, write
from home_platform.profile import Profile
from home_platform.ui.history import Past

START = datetime(2026, 10, 20, 6, 0, tzinfo=UTC)
BOOT = "0f3c2a1b4d5e6f708192a3b4c5d6e7f8"
GIB = 1 << 30
TOTAL = 58 * GIB
WEEK = range(7 * 24)


def readings(free: float) -> Readings:
    return Readings(
        temperature=50.0,
        memory=Usage(total=4 * GIB, free=3 * GIB),
        storage=Usage(total=TOTAL, free=int(free)),
        load=0.5,
        fan=3200,
    )


def filled(store: Store, hours: range, free: float, per_day: float) -> None:
    store.append(
        [Sample(START + timedelta(hours=n), BOOT, readings(free - per_day * n / 24)) for n in hours]
    )


def alarm(tmp_path: Path, bus: MemoryBus, allowed: tuple[Rule, ...] | None = None) -> Alarm:
    rules = tmp_path / "notification-rules.json"
    if allowed is not None:
        write(rules, Rules(allowed=allowed))
    return Alarm(Store(tmp_path / "metrics.db"), bus, rules)


def notifications(bus: MemoryBus) -> list[Notification]:
    return [
        Notification.model_validate_json(each.payload)
        for each in bus.delivered
        if each.path == "home/notify/metrics/telegram"
    ]


async def test_a_filling_card_warns_once_with_the_days_left(tmp_path: Path) -> None:
    bus = MemoryBus()
    filled(Store(tmp_path / "metrics.db"), WEEK, 15 * GIB, GIB)

    current = await alarm(tmp_path, bus).check()

    assert current is not None and current.filling
    assert current.days == pytest.approx(9.2 - 7 + 1 / 24, abs=0.01)
    [sent] = notifications(bus)
    assert sent.severity is Severity.WARNING
    assert sent.title == TITLE
    assert sent.body == "About 2 days left at this rate, until the card is 90% full."
    assert sent.at == START + timedelta(hours=7 * 24 - 1)


async def test_a_flat_card_forecasts_nothing_and_sends_nothing(tmp_path: Path) -> None:
    bus = MemoryBus()
    filled(Store(tmp_path / "metrics.db"), WEEK, 15 * GIB, 0)

    current = await alarm(tmp_path, bus).check()

    assert current is not None and current.days is None
    assert str(current) == STEADY
    assert notifications(bus) == []


async def test_a_slow_fill_beyond_two_weeks_is_shown_and_not_sent(tmp_path: Path) -> None:
    bus = MemoryBus()
    filled(Store(tmp_path / "metrics.db"), WEEK, 15 * GIB, GIB / 4)

    current = await alarm(tmp_path, bus).check()

    assert current is not None and not current.filling
    assert str(current) == "about 30 days left at this rate"
    assert notifications(bus) == []


@pytest.mark.parametrize("hours", [range(0), range(36)])
async def test_too_little_history_forecasts_nothing(tmp_path: Path, hours: range) -> None:
    bus = MemoryBus()
    filled(Store(tmp_path / "metrics.db"), hours, 7 * GIB, GIB)

    assert await alarm(tmp_path, bus).check() is None
    assert outlook(None) == UNKNOWN
    assert notifications(bus) == []


async def test_a_resend_inside_24_hours_is_held_even_across_a_boot(tmp_path: Path) -> None:
    bus = MemoryBus()
    store = Store(tmp_path / "metrics.db")
    filled(store, WEEK, 15 * GIB, GIB)
    await alarm(tmp_path, bus).check()

    filled(store, range(7 * 24, 7 * 24 + 23), 15 * GIB, GIB)
    await alarm(tmp_path, bus).check()
    assert len(notifications(bus)) == 1

    filled(store, range(7 * 24 + 23, 7 * 24 + 24), 15 * GIB, GIB)
    await alarm(tmp_path, bus).check()
    assert len(notifications(bus)) == 2


async def test_the_rule_switched_off_sends_nothing(tmp_path: Path) -> None:
    bus = MemoryBus()
    filled(Store(tmp_path / "metrics.db"), WEEK, 15 * GIB, GIB)

    current = await alarm(tmp_path, bus, (Rule.LOG_LEVEL,)).check()

    assert current is not None and current.filling
    assert notifications(bus) == []
    assert Store(tmp_path / "metrics.db").sent() is None


def test_the_rule_is_on_by_default_and_labelled() -> None:
    assert Rules().permits(Rule.STORAGE_FORECAST)
    assert Rule.STORAGE_FORECAST.label == (
        "The storage forecast says the card fills within two weeks"
    )


def test_samples_older_than_the_window_do_not_bend_the_slope(tmp_path: Path) -> None:
    store = Store(tmp_path / "metrics.db")
    filled(store, range(-10 * 24, -7 * 24), 400 * GIB, 50 * GIB)
    filled(store, WEEK, 15 * GIB, 0)

    current = forecast(store.trend(timedelta(days=7)))

    assert current is not None and current.days is None


def test_the_storage_gauge_carries_the_forecast(tmp_path: Path) -> None:
    filled(Store(tmp_path / "metrics.db"), WEEK, 15 * GIB, GIB)
    past = Past(Profile.PRODUCTION, tmp_path / "metrics.db", tmp_path / "boot-ledger.json")

    assert past.outlook() == "about 2 days left at this rate"
    assert Past(Profile.DEVELOPMENT, tmp_path / "metrics.db").outlook() is None
    assert Past(Profile.PRODUCTION, tmp_path / "missing.db").outlook() == UNKNOWN
