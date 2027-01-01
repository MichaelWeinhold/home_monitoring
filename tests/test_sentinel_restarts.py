from datetime import UTC, datetime, timedelta

from home_platform.addons import known
from home_platform.bus.contracts import Severity
from home_platform.sentinel.restarts import Restarts
from home_platform.sentinel.watch import REPEAT, Watcher
from home_platform.systemd import Observed

NOON = datetime(2026, 10, 26, 12, 0, tzinfo=UTC)
AGENT = "platform-notifier.service"
WATCHED = known().watched


def unit(restarts: int | None, active: str = "active", sub: str = "running") -> Observed:
    return Observed(load="loaded", active=active, sub=sub, restarts=restarts, uptime=None)


def test_a_unit_that_never_restarted_raises_nothing() -> None:
    assert Restarts(WATCHED).observe({name: unit(0) for name in WATCHED}, NOON) == []


def test_the_first_automatic_restart_raises_one_alert_naming_the_unit() -> None:
    tracker = Restarts(WATCHED)
    tracker.observe({AGENT: unit(0)}, NOON)

    alerts = tracker.observe({AGENT: unit(1)}, NOON + timedelta(seconds=30))

    assert [alert.title for alert in alerts] == [f"{AGENT} restarted on its own"]
    assert alerts[0].severity is Severity.WARNING
    assert "once" in alerts[0].body


def test_a_count_already_raised_when_the_sentinel_starts_is_reported() -> None:
    alerts = Restarts(WATCHED).observe({AGENT: unit(3)}, NOON)

    assert len(alerts) == 1
    assert "3 times" in alerts[0].body


def test_a_crash_loop_is_one_episode_and_one_alert() -> None:
    tracker = Restarts(WATCHED)
    sent = []
    for step, count in enumerate((0, 1, 2, 3, 4, 5, 5, 5)):
        state = ("failed", "failed") if count == 5 else ("activating", "auto-restart")
        sent += tracker.observe({AGENT: unit(count, *state)}, NOON + timedelta(seconds=30 * step))

    assert len(sent) == 1
    assert sent[0].severity is Severity.CRITICAL


def test_a_restart_after_a_quiet_window_opens_a_new_episode() -> None:
    tracker = Restarts(WATCHED)
    first = tracker.observe({AGENT: unit(1)}, NOON)
    quiet = tracker.observe({AGENT: unit(1)}, NOON + REPEAT)
    again = tracker.observe({AGENT: unit(2)}, NOON + REPEAT + timedelta(seconds=30))

    assert (len(first), len(quiet), len(again)) == (1, 0, 1)


def test_a_restart_inside_the_quiet_window_extends_the_episode() -> None:
    tracker = Restarts(WATCHED)
    tracker.observe({AGENT: unit(1)}, NOON)
    tracker.observe({AGENT: unit(2)}, NOON + REPEAT - timedelta(minutes=1))

    assert tracker.observe({AGENT: unit(3)}, NOON + REPEAT + timedelta(minutes=1)) == []


def test_a_restart_by_hand_resets_the_count_without_an_alert() -> None:
    tracker = Restarts(WATCHED)
    tracker.observe({AGENT: unit(2)}, NOON)

    assert tracker.observe({AGENT: unit(0)}, NOON + REPEAT) == []
    assert len(tracker.observe({AGENT: unit(1)}, NOON + REPEAT * 2)) == 1


def test_an_unread_or_unwatched_unit_is_ignored() -> None:
    observed = {AGENT: unit(None), "mosquitto.service": unit(7)}

    assert Restarts(WATCHED).observe(observed, NOON) == []


def test_restart_alerts_share_the_journal_alerts_cap() -> None:
    watcher = Watcher(cap=1)
    alerts = Restarts(WATCHED).observe({name: unit(1) for name in WATCHED}, NOON)

    sent = [each for alert in alerts for each in watcher.send(alert, NOON)]

    assert len(alerts) == len(WATCHED)
    assert len(sent) == 1
    assert watcher.held == len(WATCHED) - 1
