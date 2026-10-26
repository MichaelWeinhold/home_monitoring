from datetime import timedelta

from home_platform.registry import UNITS
from home_platform.systemd import PROPERTIES, Observed, arguments, parse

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
