from datetime import UTC, datetime, timedelta

import pytest

from home_platform.bus.contracts import ServiceState, SystemStatus
from home_platform.capabilities import CapabilityError
from home_platform.profile import Profile
from home_platform.registry import UNITS
from home_platform.ui.monitor import duration
from home_platform.ui.units import (
    PROPERTIES,
    Observed,
    Reading,
    Systemctl,
    arguments,
    parse,
    reading,
    rows,
)

AT = datetime(2026, 10, 9, 9, 52, tzinfo=UTC)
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


def seen(active: str = "active", sub: str = "running", load: str = "loaded") -> Observed:
    return Observed(load=load, active=active, sub=sub, restarts=0, uptime=None)


def online(service: str, state: ServiceState = ServiceState.ONLINE) -> SystemStatus:
    return SystemStatus(service=service, state=state, at=AT)


AGENT = UNITS[0]
UI = UNITS[1]


def test_systemctl_is_asked_for_the_named_properties_of_every_registered_unit() -> None:
    argv = arguments()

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


@pytest.mark.parametrize(
    ("observed", "status", "expected"),
    [
        (None, None, Reading.UNREAD),
        (seen("inactive", "dead", "not-found"), None, Reading.MISSING),
        (seen("activating", "auto-restart"), None, Reading.CRASHING),
        (seen("failed", "failed"), None, Reading.FAILED),
        (seen("inactive", "dead"), None, Reading.STOPPED),
        (seen("deactivating", "stop-sigterm"), None, Reading.CHANGING),
        (seen(), None, Reading.OFF_BUS),
        (seen(), online("platform-ui", ServiceState.OFFLINE), Reading.OFF_BUS),
        (seen(), online("platform-ui", ServiceState.DEGRADED), Reading.RUNNING),
        (seen(), online("platform-ui"), Reading.RUNNING),
    ],
)
def test_a_unit_on_the_bus_reads_as_the_two_sources_together(
    observed: Observed | None, status: SystemStatus | None, expected: Reading
) -> None:
    assert reading(UI, observed, status) is expected


def test_a_unit_that_never_speaks_the_bus_is_not_held_against_it() -> None:
    assert AGENT.bus is None
    assert reading(AGENT, seen(), None) is Reading.RUNNING


def test_the_table_has_one_row_per_registered_unit_and_matches_the_bus_by_name() -> None:
    table = rows({UI.name: seen()}, [online("platform-ui"), online("notifier")])

    assert [row.unit for row in table] == list(UNITS)
    assert table[1].status == online("platform-ui")
    assert table[1].reading is Reading.RUNNING
    assert table[0].reading is Reading.UNREAD


def test_off_the_pi_every_row_is_unread_rather_than_guessed() -> None:
    assert {row.reading for row in rows(None, [])} == {Reading.UNREAD}


async def test_without_systemd_the_reader_raises_instead_of_reading_empty() -> None:
    with pytest.raises(CapabilityError):
        await Systemctl(Profile.DEVELOPMENT).observe()


@pytest.mark.parametrize(
    ("elapsed", "text"),
    [
        (timedelta(seconds=30), "under a minute"),
        (timedelta(minutes=12), "12 min"),
        (timedelta(hours=2, minutes=5), "2 h 5 min"),
        (timedelta(days=3, hours=4, minutes=59), "3 d 4 h"),
    ],
)
def test_uptime_reads_in_the_largest_two_units(elapsed: timedelta, text: str) -> None:
    assert duration(elapsed) == text
