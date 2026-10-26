from datetime import timedelta

import pytest

from home_platform.registry import UNITS
from home_platform.systemd import PROPERTIES, Observed, arguments, parse, span

OUTPUT = """NRestarts=0
ExecMainStartTimestampMonotonic=400000000
Id=briefing-agent.service
LoadState=loaded
ActiveState=active
SubState=running

Id=pi-sleep.timer
LoadState=loaded
ActiveState=active
SubState=waiting

NRestarts=0
ExecMainStartTimestampMonotonic=0
Id=mosquitto.service
LoadState=not-found
ActiveState=inactive
SubState=dead

NRestarts=4
ExecMainStartTimestampMonotonic=990000000
Id=platform-ui.service
LoadState=loaded
ActiveState=activating
SubState=auto-restart
"""


def test_systemctl_is_asked_for_the_named_properties_of_every_registered_unit() -> None:
    argv = arguments(unit.name for unit in UNITS)

    assert argv[:3] == ["systemctl", "show", "--no-pager"]
    assert argv[3] == f"--property={','.join(PROPERTIES)}"
    assert argv[4:] == [unit.name for unit in UNITS]


def test_only_state_is_asked_for_and_never_the_wall_clock_start() -> None:
    assert set(PROPERTIES) == {
        "Id",
        "LoadState",
        "ActiveState",
        "SubState",
        "NRestarts",
        "ExecMainStartTimestampMonotonic",
        "UnitFileState",
        "LastTriggerUSecMonotonic",
    }


def test_each_block_is_read_by_its_id_and_uptime_comes_from_the_monotonic_clock() -> None:
    observed = parse(OUTPUT, now=1000.0)

    assert observed["briefing-agent.service"] == Observed(
        "loaded", "active", "running", 0, timedelta(seconds=600)
    )
    assert observed["pi-sleep.timer"] == Observed("loaded", "active", "waiting", None, None)
    assert observed["mosquitto.service"].uptime is None
    assert observed["platform-ui.service"].restarts == 4
    assert observed["platform-ui.service"].uptime is None


def test_a_block_without_an_id_is_dropped() -> None:
    assert parse("LoadState=loaded\nActiveState=active\n", now=0.0) == {}


TIMERS = """LastTriggerUSecMonotonic=13h 58min 34.283975s
Id=pi-sleep.timer
LoadState=loaded
ActiveState=active
SubState=waiting
UnitFileState=enabled

LastTriggerUSecMonotonic=0
Id=platform-updates.timer
LoadState=loaded
ActiveState=active
SubState=waiting
UnitFileState=enabled
"""


@pytest.mark.parametrize(
    ("printed", "span_of"),
    [
        ("13h 58min 34.283975s", timedelta(hours=13, minutes=58, seconds=34.283975)),
        ("1min 53.401034s", timedelta(minutes=1, seconds=53.401034)),
        ("2d 3h", timedelta(days=2, hours=3)),
        ("1w 1month", timedelta(weeks=1, seconds=2_629_800)),
        ("250ms", timedelta(milliseconds=250)),
        ("17us", timedelta(microseconds=17)),
        ("0", timedelta()),
        ("5000000", timedelta(seconds=5)),
    ],
)
def test_systemd_timespans_are_read_as_printed(printed: str, span_of: timedelta) -> None:
    assert span(printed) == span_of


@pytest.mark.parametrize("printed", ["", "n/a", "13 h", "3fortnights", "1min soon"])
def test_a_timespan_that_is_not_one_is_unread(printed: str) -> None:
    assert span(printed) is None


def test_a_timer_is_idle_since_its_last_trigger_or_since_boot() -> None:
    observed = parse(TIMERS, now=50_350.0)

    assert observed["pi-sleep.timer"].idle == timedelta(seconds=50_350) - timedelta(
        hours=13, minutes=58, seconds=34.283975
    )
    assert observed["pi-sleep.timer"].file == "enabled"
    assert observed["platform-updates.timer"].idle == timedelta(seconds=50_350)


def test_a_service_has_no_idle_time() -> None:
    assert parse(OUTPUT, now=1000.0)["briefing-agent.service"].idle is None
