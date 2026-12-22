from datetime import UTC, datetime, timedelta

import pytest

from home_platform.bus.contracts import Severity
from home_platform.sentinel.timers import LIMITS, TIMED, Fault, Timers, fault
from home_platform.sentinel.watch import Watcher
from home_platform.systemd import Observed, parse

NOON = datetime(2026, 10, 26, 12, 0, tzinfo=UTC)
TICK = timedelta(seconds=30)
SLEEP = "pi-sleep.timer"
UPDATES = "platform-updates.timer"
WIFI = "pi-wifi.timer"
SNAPSHOT = "journal-snapshot.timer"
MINUTE = 60.0
HOUR = 3600.0


def shown(
    name: str,
    triggered: str,
    active: str = "active",
    sub: str = "waiting",
    file: str = "enabled",
    load: str = "loaded",
) -> str:
    return (
        f"LastTriggerUSecMonotonic={triggered}\nId={name}\nLoadState={load}\n"
        f"ActiveState={active}\nSubState={sub}\nUnitFileState={file}\n"
    )


def read(uptime: float, *blocks: str) -> dict[str, Observed]:
    recent = f"{int(uptime) - 20}s"
    return parse("\n".join((*blocks, shown(WIFI, recent), shown(SNAPSHOT, recent))), now=uptime)


def healthy(uptime: float) -> dict[str, Observed]:
    return read(
        uptime, shown(SLEEP, f"{int(uptime) - 20}s"), shown(UPDATES, f"{int(uptime) - 20}s")
    )


def twice(tracker: Timers, observed: dict[str, Observed]) -> list[str]:
    first = tracker.observe(observed, NOON)
    second = tracker.observe(observed, NOON + TICK)
    return [alert.title for alert in first + second]


def test_every_shipped_timer_is_watched() -> None:
    assert set(TIMED) == {SLEEP, WIFI, UPDATES, SNAPSHOT}


def test_timers_firing_on_time_raise_nothing() -> None:
    assert twice(Timers(), healthy(8 * HOUR)) == []


def test_the_sleep_timer_silent_past_fifteen_minutes_raises_one_alert() -> None:
    tracker = Timers()
    stuck = read(8 * HOUR, shown(SLEEP, f"{int(8 * HOUR - 16 * MINUTE)}s"), shown(UPDATES, "1h"))

    sent = [title for _ in range(20) for title in twice(tracker, stuck)]

    assert sent == [f"{SLEEP} has not fired for 16 minutes"]


def test_the_sleep_timer_is_allowed_fourteen_minutes_of_silence() -> None:
    quiet = read(8 * HOUR, shown(SLEEP, f"{int(8 * HOUR - 14 * MINUTE)}s"), shown(UPDATES, "1h"))

    assert twice(Timers(), quiet) == []


@pytest.mark.parametrize(
    ("silent", "sent"), [(14, []), (16, [f"{WIFI} has not fired for 16 minutes"])]
)
def test_the_wifi_timer_is_allowed_fifteen_minutes(silent: int, sent: list[str]) -> None:
    up = int(8 * HOUR)
    recent = f"{up - 20}s"
    observed = parse(
        "\n".join(
            (
                shown(SLEEP, recent),
                shown(UPDATES, recent),
                shown(WIFI, f"{up - silent * 60}s"),
                shown(SNAPSHOT, recent),
            )
        ),
        now=float(up),
    )

    assert LIMITS[WIFI] == timedelta(minutes=15)
    assert twice(Timers(), observed) == sent


def test_the_alert_is_warning_and_points_at_the_journal() -> None:
    stuck = read(8 * HOUR, shown(SLEEP, "1h"), shown(UPDATES, "1h"))
    tracker = Timers()
    tracker.observe(stuck, NOON)

    alerts = tracker.observe(stuck, NOON + TICK)

    assert alerts[0].severity is Severity.WARNING
    assert "/logs" in alerts[0].body


def test_one_overdue_reading_alone_is_not_an_alert() -> None:
    tracker = Timers()
    tracker.observe(read(HOUR, shown(SLEEP, "10s"), shown(UPDATES, "10s")), NOON)

    assert tracker.observe(healthy(HOUR + 30), NOON + TICK) == []


def test_a_boot_after_a_halted_night_is_not_overdue() -> None:
    booting = read(40.0, shown(SLEEP, "0"), shown(UPDATES, "0"))
    first_minute = read(90.0, shown(SLEEP, "1min 0.000412s"), shown(UPDATES, "0"))

    tracker = Timers()

    assert twice(tracker, booting) + twice(tracker, first_minute) == []


def test_a_day_powered_off_then_caught_up_at_boot_is_not_overdue() -> None:
    caught_up = read(3 * HOUR, shown(SLEEP, "2h 59min 40s"), shown(UPDATES, "1min 53.401034s"))
    before_catch_up = read(100.0, shown(SLEEP, "1min 30s"), shown(UPDATES, "0"))

    tracker = Timers()

    assert twice(tracker, before_catch_up) + twice(tracker, caught_up) == []


def test_a_daily_timer_survives_a_long_day_and_a_clock_change() -> None:
    twenty_five_hours = read(
        30 * HOUR, shown(SLEEP, f"{int(30 * HOUR) - 20}s"), shown(UPDATES, "5h 0min 10s")
    )

    assert twice(Timers(), twenty_five_hours) == []


def test_a_daily_timer_that_never_fired_since_boot_is_overdue_after_its_limit() -> None:
    up = LIMITS[UPDATES].total_seconds() + MINUTE
    never = read(up, shown(SLEEP, f"{int(up) - 20}s"), shown(UPDATES, "0"))

    assert twice(Timers(), never) == [f"{UPDATES} has not fired for 26 hours"]


def test_a_stopped_timer_is_reported_as_stopped_not_overdue() -> None:
    stopped = read(
        8 * HOUR, shown(SLEEP, "1h", active="inactive", sub="dead"), shown(UPDATES, "1h")
    )

    assert twice(Timers(), stopped) == [f"{SLEEP} is stopped"]


def test_a_disabled_timer_is_reported_as_disabled_not_overdue() -> None:
    disabled = read(
        8 * HOUR,
        shown(SLEEP, f"{int(8 * HOUR) - 20}s"),
        shown(UPDATES, "0", active="inactive", sub="dead", file="disabled"),
    )

    alerts = twice(Timers(), disabled)

    assert alerts == [f"{UPDATES} is disabled"]


def test_a_missing_or_unreadable_timer_is_never_read_as_healthy() -> None:
    assert fault(None, LIMITS[SLEEP]) is Fault.UNREAD
    garbled = read(HOUR, shown(SLEEP, "soon"), shown(UPDATES, "10s"))

    assert twice(Timers(), garbled) == [f"{SLEEP}: its last trigger could not be read"]


@pytest.mark.parametrize("file", ["", "masked"])
def test_a_timer_systemd_does_not_know_is_reported_as_not_coming_back(file: str) -> None:
    gone = read(
        HOUR,
        shown(SLEEP, "0", load="not-found", active="inactive", sub="dead", file=file),
        shown(UPDATES, "10s"),
    )

    assert twice(Timers(), gone) == [f"{SLEEP} is disabled"]


def test_a_recovered_timer_alerts_again_on_its_next_fault() -> None:
    tracker = Timers()
    stuck = read(8 * HOUR, shown(SLEEP, "1h"), shown(UPDATES, "1h"))

    first = twice(tracker, stuck)
    twice(tracker, healthy(9 * HOUR))
    again = twice(tracker, stuck)

    assert (len(first), len(again)) == (1, 1)


def test_a_fault_that_changes_kind_is_reported_once_more() -> None:
    tracker = Timers()
    stuck = read(8 * HOUR, shown(SLEEP, "1h"), shown(UPDATES, "1h"))
    stopped = read(8 * HOUR, shown(SLEEP, "1h", active="inactive"), shown(UPDATES, "1h"))

    assert twice(tracker, stuck) + twice(tracker, stopped) == [
        f"{SLEEP} has not fired for 7 hours",
        f"{SLEEP} is stopped",
    ]


def test_a_persistent_fault_is_collapsed_and_the_cap_holds_the_rest() -> None:
    watcher = Watcher(cap=1)
    tracker = Timers()
    dead = read(
        8 * HOUR,
        shown(SLEEP, "0", active="inactive"),
        shown(UPDATES, "0", active="inactive"),
    )

    sent = [
        each
        for step in range(10)
        for alert in tracker.observe(dead, NOON + TICK * step)
        for each in watcher.send(alert, NOON + TICK * step)
    ]

    assert len(sent) == 1
    assert watcher.held == 1
