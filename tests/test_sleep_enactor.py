import asyncio
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from structlog.testing import capture_logs

from home_platform.capabilities import CapabilityError
from home_platform.commands import CommandError
from home_platform.profile import Profile
from home_platform.readiness import Keepalive
from home_platform.sleep.enactor import (
    CLEARED,
    Decision,
    Enactor,
    Outcome,
    Systemd,
    Vigil,
    epoch,
    pause,
)
from home_platform.sleep.schedule import FILENAME, Schedule, Window, write

NIGHTS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
AWAKE = '[sleep]\nawake_at = ["06:45"]\n'


class Fake:
    def __init__(self, synchronised: bool = True) -> None:
        self._synchronised = synchronised
        self.halts = 0
        self.steps: list[str] = []
        self.intents: list[datetime] = []

    def synchronised(self) -> bool:
        return self._synchronised

    def intend(self, wakes: datetime) -> None:
        self.intents.append(wakes)
        self.steps.append("intend")

    def stay(self) -> None:
        self.steps.append("stay")

    def halt(self) -> None:
        self.halts += 1
        self.steps.append("halt")


def window(**values: object) -> Window:
    return Window.model_validate({"days": NIGHTS, "start": "23:00", "end": "06:30", **values})


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute)


def build(
    tmp_path: Path,
    schedule: Schedule,
    now: datetime,
    host: Fake,
    config: str = AWAKE,
    armed: str = "",
    clock: Callable[[], datetime] | None = None,
) -> Enactor:
    state = tmp_path / FILENAME
    write(state, schedule)
    alarm = tmp_path / "wakealarm"
    alarm.write_text(armed, encoding="ascii")
    settings = tmp_path / "config.toml"
    settings.write_text(config, encoding="utf-8")
    return Enactor(
        Profile.PRODUCTION, state, settings, host, alarm, clock if clock else lambda: now
    )


def tonight(tmp_path: Path, **values: object) -> tuple[Enactor, Fake, Path]:
    host = Fake()
    enactor = build(tmp_path, Schedule(sleep=window(**values)), at(7, 23, 30), host)
    return enactor, host, enactor.alarm


def test_an_unsynchronised_clock_stops_everything(tmp_path: Path) -> None:
    host = Fake(synchronised=False)
    enactor = build(tmp_path, Schedule(sleep=window()), at(7, 23, 30), host, armed="123\n")

    assert enactor.tick() is Decision.UNSYNCHRONISED
    assert host.halts == 0
    assert enactor.alarm.read_text(encoding="ascii") == "123\n"


def test_no_schedule_means_no_halt(tmp_path: Path) -> None:
    host = Fake()
    enactor = build(tmp_path, Schedule(), at(7, 23, 30), host)

    assert enactor.tick() is Decision.AWAKE
    assert host.halts == 0


def test_a_minute_outside_every_window_means_no_halt(tmp_path: Path) -> None:
    host = Fake()
    enactor = build(tmp_path, Schedule(sleep=window()), at(8, 12), host)

    assert enactor.tick() is Decision.AWAKE
    assert host.halts == 0


def test_a_minute_inside_a_window_arms_the_alarm_and_halts(tmp_path: Path) -> None:
    enactor, host, alarm = tonight(tmp_path)

    assert enactor.tick() is Decision.SLEEPING
    assert host.halts == 1
    assert alarm.read_text(encoding="ascii").strip() == str(epoch(at(8, 6, 30)))


def test_the_halt_intent_is_recorded_after_the_alarm_and_just_before_the_halt(
    tmp_path: Path,
) -> None:
    enactor, host, _ = tonight(tmp_path)

    enactor.tick()

    assert host.steps == ["intend", "halt"]
    assert host.intents == [at(8, 6, 30)]


def test_the_alarm_is_written_as_an_epoch_in_the_hosts_own_timezone(tmp_path: Path) -> None:
    enactor, _, alarm = tonight(tmp_path)
    enactor.tick()
    armed = int(alarm.read_text(encoding="ascii").strip())

    assert datetime.fromtimestamp(armed) == at(8, 6, 30)


def test_a_window_covering_an_awake_time_is_refused_by_the_enactor_too(tmp_path: Path) -> None:
    host = Fake()
    enactor = build(tmp_path, Schedule(sleep=window(end="06:40")), at(7, 23, 30), host)

    assert enactor.tick() is Decision.PROTECTED
    assert host.halts == 0
    assert enactor.alarm.read_text(encoding="ascii") == ""


def test_the_awake_times_are_read_from_the_configuration_and_not_assumed(tmp_path: Path) -> None:
    host = Fake()
    enactor = build(
        tmp_path,
        Schedule(sleep=window()),
        at(7, 23, 30),
        host,
        config='[sleep]\nawake_at = ["18:00", "06:35"]\n',
    )

    assert enactor.tick() is Decision.PROTECTED
    assert host.halts == 0


def test_a_configuration_without_awake_times_still_sleeps(tmp_path: Path) -> None:
    host = Fake()
    enactor = build(tmp_path, Schedule(sleep=window()), at(7, 23, 30), host, config="[general]\n")

    assert enactor.tick() is Decision.SLEEPING
    assert host.halts == 1


def test_an_unusable_sleep_table_halts_nothing(tmp_path: Path) -> None:
    host = Fake()
    config = '[sleep]\nawake_at = ["noon"]\n'
    enactor = build(tmp_path, Schedule(sleep=window()), at(7, 23, 30), host, config=config)

    assert enactor.tick() is Decision.UNAVAILABLE
    assert host.halts == 0


def test_a_stale_alarm_is_cleared_on_a_tick_that_stays_up(tmp_path: Path) -> None:
    host = Fake()
    enactor = build(tmp_path, Schedule(), at(7, 23, 30), host, armed="2000000000\n")

    assert enactor.tick() is Decision.AWAKE
    assert enactor.alarm.read_text(encoding="ascii").strip() == CLEARED


def test_a_tick_that_stays_up_withdraws_the_halt_intent_and_one_that_halts_never_does(
    tmp_path: Path,
) -> None:
    host = Fake()
    awake = build(tmp_path, Schedule(), at(7, 23, 30), host)
    awake.tick()
    enactor, halting, _ = tonight(tmp_path / "tonight")
    enactor.tick()

    assert host.steps == ["stay"]
    assert "stay" not in halting.steps


def test_an_alarm_already_set_is_cleared_before_the_new_one_is_written(tmp_path: Path) -> None:
    enactor, _, alarm = tonight(tmp_path)
    alarm.write_text("2000000000\n", encoding="ascii")

    assert enactor.tick() is Decision.SLEEPING
    assert alarm.read_text(encoding="ascii").strip() == str(epoch(at(8, 6, 30)))


def test_a_window_that_closes_while_the_tick_runs_is_not_slept_into(tmp_path: Path) -> None:
    host = Fake()
    moments = iter([at(7, 23, 30), at(8, 6, 30)])
    enactor = build(
        tmp_path, Schedule(sleep=window()), at(7, 23, 30), host, clock=lambda: next(moments)
    )

    assert enactor.tick() is Decision.UNARMED
    assert host.halts == 0
    assert enactor.alarm.read_text(encoding="ascii") == ""


def test_an_alarm_that_does_not_take_is_never_halted_into(tmp_path: Path) -> None:
    enactor, host, alarm = tonight(tmp_path)
    alarm.unlink()
    alarm.mkdir()

    assert enactor.tick() is Decision.UNAVAILABLE
    assert host.halts == 0


def test_an_alarm_whose_write_did_not_take_is_never_halted_into(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    enactor, host, alarm = tonight(tmp_path)
    monkeypatch.setattr(Path, "write_text", lambda *_, **__: 0)

    assert enactor.tick() is Decision.UNARMED
    assert host.halts == 0
    assert host.intents == []
    assert alarm.read_text(encoding="ascii") == ""


def test_the_wake_is_the_wall_clock_minute_on_the_right_day(tmp_path: Path) -> None:
    host = Fake()
    daytime = Schedule(sleep=window(start="13:00", end="14:00"))
    enactor = build(tmp_path, daytime, at(8, 13, 5), host)

    assert enactor.tick() is Decision.SLEEPING
    assert datetime.fromtimestamp(int(enactor.alarm.read_text(encoding="ascii").strip())) == at(
        8, 14
    )


def test_a_window_only_opens_on_a_day_it_names(tmp_path: Path) -> None:
    host = Fake()
    weekdays = window(days=("monday", "tuesday", "wednesday", "thursday", "friday"))
    enactor = build(tmp_path, Schedule(sleep=weekdays), at(10, 23, 30), host)

    assert enactor.tick() is Decision.AWAKE
    assert host.halts == 0


def test_the_hardware_is_a_capability_and_an_absent_one_raises(tmp_path: Path) -> None:
    host = Fake()
    enactor = build(tmp_path, Schedule(sleep=window()), at(7, 23, 30), host)
    away = Enactor(
        Profile.DEVELOPMENT, enactor.state, enactor.config, host, enactor.alarm, lambda: at(7, 23)
    )

    assert away.tick() is Decision.UNAVAILABLE
    assert host.halts == 0


def test_systemd_is_a_capability_and_an_absent_one_raises() -> None:
    with pytest.raises(CapabilityError, match="needs the Raspberry Pi"):
        Systemd(Profile.DEVELOPMENT).synchronised()
    with pytest.raises(CapabilityError, match="needs the Raspberry Pi"):
        Systemd(Profile.DEVELOPMENT).halt()


def test_a_halt_intent_that_cannot_be_recorded_never_stops_the_halt() -> None:
    with capture_logs() as logs:
        Systemd(Profile.DEVELOPMENT).intend(at(8, 6, 30))

    assert [entry["event"] for entry in logs] == ["the boot ledger was not written"]


def test_a_halt_intent_that_cannot_be_withdrawn_never_stops_the_tick() -> None:
    with capture_logs() as logs:
        Systemd(Profile.DEVELOPMENT).stay()

    assert [entry["event"] for entry in logs] == ["the boot ledger was not written"]


def test_the_margin_is_what_separates_a_refused_window_from_an_allowed_one(
    tmp_path: Path,
) -> None:
    allowed = build(tmp_path / "a", Schedule(sleep=window(end="06:35")), at(7, 23, 30), Fake())
    refused = build(tmp_path / "b", Schedule(sleep=window(end="06:36")), at(7, 23, 30), Fake())

    assert allowed.tick() is Decision.SLEEPING
    assert refused.tick() is Decision.PROTECTED


@pytest.mark.parametrize("minute", [26, 29])
def test_a_wake_under_five_minutes_away_is_never_halted_into(tmp_path: Path, minute: int) -> None:
    host = Fake()
    enactor = build(
        tmp_path, Schedule(sleep=window()), at(8, 6, minute), host, armed="2000000000\n"
    )

    assert enactor.tick() is Decision.IMMINENT
    assert host.halts == 0
    assert host.intents == []
    assert enactor.alarm.read_text(encoding="ascii").strip() == CLEARED


def test_a_wake_five_minutes_away_is_still_halted_into(tmp_path: Path) -> None:
    host = Fake()
    enactor = build(tmp_path, Schedule(sleep=window()), at(8, 6, 25), host)

    assert enactor.tick() is Decision.SLEEPING
    assert host.halts == 1


class Refused(Fake):
    def halt(self) -> None:
        super().halt()
        raise CommandError("systemctl halt failed: Access denied")


class Stopping(Fake):
    def __init__(self, stop: asyncio.Event) -> None:
        super().__init__()
        self.stop = stop
        self.asked = 0

    def synchronised(self) -> bool:
        self.asked += 1
        self.stop.set()
        return True


@pytest.mark.parametrize(("now", "wait"), [(120.0, 61.0), (120.5, 60.5), (179.0, 2.0)])
def test_the_loop_waits_until_just_after_the_next_whole_minute(now: float, wait: float) -> None:
    assert pause(now) == pytest.approx(wait)


def test_the_loop_logs_a_decision_only_when_it_changes(tmp_path: Path) -> None:
    moments = iter([at(8, 12), at(8, 12, 1), at(8, 12, 2)])
    host = Fake(synchronised=True)
    vigil = Vigil(
        build(tmp_path, Schedule(sleep=window()), at(8, 12), host, clock=lambda: next(moments))
    )

    with capture_logs() as logs:
        outcomes = [vigil.once(), vigil.once()]
    host._synchronised = False
    with capture_logs() as later:
        vigil.once()

    assert outcomes == [Outcome(Decision.AWAKE), Outcome(Decision.AWAKE)]
    assert [entry["event"] for entry in logs] == ["staying up"]
    assert [entry["decision"] for entry in later] == [Decision.UNSYNCHRONISED.value]


def test_a_halt_that_is_refused_leaves_the_loop_running(tmp_path: Path) -> None:
    host = Refused()
    vigil = Vigil(build(tmp_path, Schedule(sleep=window()), at(7, 23, 30), host))

    with capture_logs() as logs:
        first = vigil.once()
        second = vigil.once()

    assert first.decision is second.decision is Decision.UNAVAILABLE
    assert host.halts == 2
    assert [entry["event"] for entry in logs if entry["log_level"] == "warning"].count(
        "the sleep schedule was not enacted"
    ) == 1


def test_an_unreadable_alarm_leaves_the_loop_running(tmp_path: Path) -> None:
    enactor, host, alarm = tonight(tmp_path)
    alarm.unlink()
    vigil = Vigil(enactor)

    assert vigil.once().decision is Decision.UNAVAILABLE
    assert vigil.once().decision is Decision.UNAVAILABLE
    assert host.halts == 0


async def test_the_loop_ticks_and_beats_until_it_is_stopped(tmp_path: Path) -> None:
    stop = asyncio.Event()
    host = Stopping(stop)
    keepalive = Keepalive(limit=180.0)
    vigil = Vigil(build(tmp_path, Schedule(), at(8, 12), host), keepalive, wall=lambda: 0.0)

    await asyncio.wait_for(vigil.run(stop), 1.0)

    assert host.asked == 1
    assert keepalive.last is not None


def test_the_shortest_window_halts_at_the_tick_just_after_it_opens(tmp_path: Path) -> None:
    host = Fake()
    opened = datetime(2026, 10, 7, 23, 0, 1)
    enactor = build(tmp_path, Schedule(sleep=window(end="23:06")), opened, host)

    assert enactor.tick() is Decision.SLEEPING
    assert host.intents == [at(7, 23, 6)]
