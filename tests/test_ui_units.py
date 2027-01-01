from datetime import UTC, datetime, timedelta

import pytest

from home_platform.addons import Addon, compose
from home_platform.bus.contracts import ServiceState, SystemStatus
from home_platform.capabilities import CapabilityError
from home_platform.profile import Profile
from home_platform.registry import CORE, Control, Outbound, Unit
from home_platform.systemd import Observed
from home_platform.ui.monitor import duration
from home_platform.ui.units import Reading, Systemctl, reading, rows

AT = datetime(2026, 10, 9, 9, 52, tzinfo=UTC)


def seen(active: str = "active", sub: str = "running", load: str = "loaded") -> Observed:
    return Observed(load=load, active=active, sub=sub, restarts=0, uptime=None)


def online(state: ServiceState = ServiceState.ONLINE) -> SystemStatus:
    return SystemStatus(state=state, at=AT)


AGENT = Unit("sample.service", Control.FULL, Outbound.NONE)
REGISTERED = compose(("sample",), {"sample": Addon("sample", (AGENT,))}).units
UI = CORE.by_name["platform-ui.service"]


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
        (seen(), online(ServiceState.OFFLINE), Reading.OFF_BUS),
        (seen(), online(ServiceState.DEGRADED), Reading.RUNNING),
        (seen(), online(), Reading.RUNNING),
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
    table = rows(
        REGISTERED,
        {UI.name: seen()},
        {"platform-ui": online(), "notifier": online(ServiceState.OFFLINE)},
    )

    assert [row.unit for row in table] == list(REGISTERED)
    found = {row.unit.name: row for row in table}
    assert found[UI.name].status == online()
    assert found[UI.name].reading is Reading.RUNNING
    assert found[AGENT.name].reading is Reading.UNREAD


def test_off_the_pi_every_row_is_unread_rather_than_guessed() -> None:
    assert {row.reading for row in rows(REGISTERED, None, {})} == {Reading.UNREAD}


async def test_without_systemd_the_reader_raises_instead_of_reading_empty() -> None:
    with pytest.raises(CapabilityError):
        await Systemctl(Profile.DEVELOPMENT, REGISTERED).observe()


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
