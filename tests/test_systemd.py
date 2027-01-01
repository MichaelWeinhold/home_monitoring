import sys
from datetime import timedelta

import pytest

from home_platform import systemd
from home_platform.addons import known
from home_platform.capabilities import Capability
from home_platform.profile import Profile
from home_platform.systemd import (
    PROPERTIES,
    REASON_BYTES,
    Observed,
    UnitError,
    arguments,
    headline,
    parse,
    reason,
    run,
    show,
    span,
)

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
    argv = arguments(unit.name for unit in known().units)

    assert argv[:3] == ["systemctl", "show", "--no-pager"]
    assert argv[3] == f"--property={','.join(PROPERTIES)}"
    assert argv[4:] == [unit.name for unit in known().units]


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


def granted(capability: Capability, profile: Profile) -> None:
    return None


async def test_a_failed_systemctl_returns_its_status_and_its_stderr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(systemd, "require", granted)
    argv = [
        sys.executable,
        "-c",
        "import sys; print('out'); sys.stderr.write('Failed to stop x: Access denied\\n'); "
        "sys.exit(4)",
    ]

    assert await run(Profile.PRODUCTION, argv) == (4, b"out\n", "Failed to stop x: Access denied")


async def test_a_failed_show_carries_the_reason_in_its_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def refused(profile: Profile, argv: list[str]) -> tuple[int, bytes, str]:
        return 1, b"", "Access denied"

    monkeypatch.setattr(systemd, "run", refused)

    with pytest.raises(UnitError, match=r"^systemctl exited with 1: Access denied$"):
        await show(Profile.PRODUCTION, ["briefing-agent.service"])


def test_stderr_is_kept_to_a_fixed_number_of_bytes_and_never_fails_to_decode() -> None:
    kept = reason(b"\xff" + b"x" * (REASON_BYTES * 2))

    assert kept.startswith("\ufffd")
    assert len(kept) == REASON_BYTES


@pytest.mark.parametrize(
    ("text", "first"),
    [
        ("Failed to stop x: Access denied\nSee system logs.", "Failed to stop x: Access denied"),
        ("\n  \nonly line  ", "only line"),
        ("", ""),
    ],
)
def test_the_headline_is_the_first_line_with_words_on_it(text: str, first: str) -> None:
    assert headline(text) == first
