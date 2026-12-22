from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from home_platform.bus.contracts import (
    Notification,
    ServiceState,
    Severity,
    SystemStatus,
    notification,
    service_status,
)
from home_platform.bus.memory import Delivery, MemoryBus
from home_platform.bus.topics import decode
from home_platform.capabilities import CapabilityError
from home_platform.profile import Profile
from home_platform.updates.reader import EEPROM, QUERY, UPGRADABLE, Commands, Paths
from home_platform.updates.sent import FILENAME, REMIND_AFTER, Sent, write
from home_platform.updates.sent import read as recalled
from home_platform.updates.service import UpdatesService
from home_platform.updates.state import SERVICE, STALE_AFTER, Reason

NOW = datetime(2026, 10, 10, 6, 40, tzinfo=UTC)
RELEASE = "6.18.50+rpt-rpi-2712"
METAPACKAGE = (*QUERY, "linux-image-rpi-2712")

CURRENT_EEPROM = "   CURRENT: x (1790351949)\n    LATEST: y (1790351949)\n"
BEHIND_EEPROM = "   CURRENT: x (1765222194)\n    LATEST: y (1790351949)\n"

SECURITY_LINE = "xz-utils/stable-security 5.8.1-1+deb13u2 arm64 [upgradable from: 5.8.1-1+deb13u1]"
PLAIN_LINE = "pipewire/stable 1.4.2-1+rpt3 arm64 [upgradable from: 1.4.2-1+rpt2]"


class Uname:
    def __init__(self, release: str) -> None:
        self.release = release


@pytest.fixture(autouse=True)
def _running_on_a_pi_kernel(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("platform.uname", lambda: Uname(RELEASE))


class Fake:
    def __init__(self, answers: dict[tuple[str, ...], str]) -> None:
        self.answers = answers

    def run(self, command: tuple[str, ...]) -> str:
        return self.answers[command]


class Refusing:
    def run(self, command: tuple[str, ...]) -> str:
        raise CapabilityError("packages needs the Raspberry Pi")


def answers(upgradable: str, eeprom: str = CURRENT_EEPROM, booting: str = RELEASE) -> Fake:
    return Fake(
        {
            UPGRADABLE: f"Listing...\n{upgradable}",
            METAPACKAGE: f"linux-image-{booting}",
            EEPROM: eeprom,
        }
    )


def paths(tmp_path: Path, attended: datetime | None = NOW - timedelta(days=1)) -> Paths:
    history = tmp_path / "history.log"
    if attended is None:
        history.write_text("", encoding="utf-8")
    else:
        stamp = attended.astimezone().strftime("%Y-%m-%d  %H:%M:%S")
        history.write_text(f"Start-Date: {stamp}\nCommandline: apt upgrade\n", encoding="utf-8")
    return Paths(history=history, stamp=tmp_path / "stamp", flag=tmp_path / "flag")


def service(
    bus: MemoryBus,
    commands: Commands,
    tmp_path: Path,
    attended: datetime | None = NOW - timedelta(days=1),
    now: datetime = NOW,
) -> UpdatesService:
    return UpdatesService(
        bus=bus,
        profile=Profile.PRODUCTION,
        commands=commands,
        record=record(tmp_path),
        paths=paths(tmp_path, attended),
        clock=lambda: now,
    )


def record(tmp_path: Path) -> Path:
    return tmp_path / "state" / FILENAME


def recorded(tmp_path: Path, reasons: frozenset[Reason], at: datetime) -> None:
    write(record(tmp_path), Sent(reasons=reasons, at=at))


def statuses(bus: MemoryBus) -> list[SystemStatus]:
    path = service_status(SERVICE).path
    return [decode(SystemStatus, one.payload) for one in bus.delivered if one.path == path]


def alerts(bus: MemoryBus) -> list[Notification]:
    path = notification(SERVICE).path
    return [decode(Notification, one.payload) for one in bus.delivered if one.path == path]


def retained(bus: MemoryBus) -> list[Delivery]:
    path = service_status(SERVICE).path
    return [one for one in bus.delivered if one.path == path and one.retain]


async def test_a_quiet_host_publishes_a_status_and_no_alert(tmp_path: Path) -> None:
    bus = MemoryBus()

    state = await service(bus, answers(PLAIN_LINE), tmp_path).tick()

    assert state is ServiceState.ONLINE
    assert alerts(bus) == []
    assert len(statuses(bus)) == 1
    assert statuses(bus)[0].state is ServiceState.ONLINE
    assert "1 pending" in statuses(bus)[0].detail


async def test_the_status_is_retained_so_it_outlives_the_oneshot(tmp_path: Path) -> None:
    bus = MemoryBus()

    await service(bus, answers(PLAIN_LINE), tmp_path).tick()

    assert len(retained(bus)) == 1


async def test_nothing_offline_is_published_when_the_run_ends(tmp_path: Path) -> None:
    bus = MemoryBus()

    await service(bus, answers(PLAIN_LINE), tmp_path).tick()

    assert [one.state for one in statuses(bus)] == [ServiceState.ONLINE]


async def test_a_pending_security_update_sends_a_critical_alert(tmp_path: Path) -> None:
    bus = MemoryBus()

    await service(bus, answers(SECURITY_LINE), tmp_path).tick()

    sent = alerts(bus)
    assert len(sent) == 1
    assert sent[0].severity is Severity.CRITICAL
    assert Reason.SECURITY.value in sent[0].body
    assert sent[0].at == NOW


async def test_a_stale_host_sends_a_warning(tmp_path: Path) -> None:
    bus = MemoryBus()
    old = NOW - STALE_AFTER - timedelta(days=2)

    await service(bus, answers(PLAIN_LINE), tmp_path, attended=old).tick()

    sent = alerts(bus)
    assert len(sent) == 1
    assert sent[0].severity is Severity.WARNING
    assert Reason.STALE.value in sent[0].body


async def test_a_bootloader_behind_its_release_sends_a_warning(tmp_path: Path) -> None:
    bus = MemoryBus()

    await service(bus, answers(PLAIN_LINE, eeprom=BEHIND_EEPROM), tmp_path).tick()

    sent = alerts(bus)
    assert len(sent) == 1
    assert Reason.FIRMWARE.value in sent[0].body


async def test_a_kernel_waiting_for_a_reboot_sends_a_warning(tmp_path: Path) -> None:
    bus = MemoryBus()

    await service(bus, answers(PLAIN_LINE, booting="6.19.0+rpt-rpi-2712"), tmp_path).tick()

    sent = alerts(bus)
    assert len(sent) == 1
    assert Reason.REBOOT.value in sent[0].body


async def test_an_unreadable_host_is_degraded_and_not_silent(tmp_path: Path) -> None:
    bus = MemoryBus()
    broken = Fake({UPGRADABLE: "Listing...\n", METAPACKAGE: "initramfs-tools", EEPROM: ""})

    state = await service(bus, broken, tmp_path).tick()

    assert state is ServiceState.DEGRADED
    assert statuses(bus)[0].state is ServiceState.DEGRADED
    assert "versioned image" in statuses(bus)[0].detail
    assert alerts(bus) == []


async def test_a_missing_capability_is_raised_and_not_reported_as_a_count(tmp_path: Path) -> None:
    bus = MemoryBus()

    with pytest.raises(CapabilityError):
        await service(bus, Refusing(), tmp_path).tick()

    assert bus.delivered == []


SECURITY = frozenset({Reason.SECURITY})


async def test_an_alert_is_recorded_once_it_is_sent(tmp_path: Path) -> None:
    await service(MemoryBus(), answers(SECURITY_LINE), tmp_path).tick()

    assert recalled(record(tmp_path), NOW) == Sent(reasons=SECURITY, at=NOW)


async def test_the_same_set_inside_a_week_sends_nothing(tmp_path: Path) -> None:
    recorded(tmp_path, SECURITY, NOW - REMIND_AFTER + timedelta(hours=1))
    bus = MemoryBus()

    state = await service(bus, answers(SECURITY_LINE), tmp_path).tick()

    assert state is ServiceState.ONLINE
    assert alerts(bus) == []
    assert len(statuses(bus)) == 1


async def test_the_same_set_after_a_week_sends_a_reminder(tmp_path: Path) -> None:
    recorded(tmp_path, SECURITY, NOW - REMIND_AFTER)
    bus = MemoryBus()

    await service(bus, answers(SECURITY_LINE), tmp_path).tick()

    assert len(alerts(bus)) == 1
    assert recalled(record(tmp_path), NOW).at == NOW


async def test_a_new_reason_sends_at_once(tmp_path: Path) -> None:
    recorded(tmp_path, frozenset({Reason.FIRMWARE}), NOW - timedelta(hours=1))
    bus = MemoryBus()

    await service(bus, answers(SECURITY_LINE, eeprom=BEHIND_EEPROM), tmp_path).tick()

    assert [one.severity for one in alerts(bus)] == [Severity.CRITICAL]


async def test_a_reason_that_goes_while_another_stays_sends(tmp_path: Path) -> None:
    recorded(tmp_path, frozenset({Reason.SECURITY, Reason.FIRMWARE}), NOW - timedelta(hours=1))
    bus = MemoryBus()

    await service(bus, answers(SECURITY_LINE), tmp_path).tick()

    assert len(alerts(bus)) == 1


async def test_a_changed_count_within_a_reason_is_not_a_change(tmp_path: Path) -> None:
    recorded(tmp_path, SECURITY, NOW - timedelta(hours=1))
    bus = MemoryBus()

    await service(bus, answers(f"{SECURITY_LINE}\n{SECURITY_LINE}"), tmp_path).tick()

    assert alerts(bus) == []


async def test_nothing_due_empties_the_record_so_a_return_is_news(tmp_path: Path) -> None:
    recorded(tmp_path, SECURITY, NOW - timedelta(hours=2))
    later = NOW + timedelta(hours=1)

    await service(MemoryBus(), answers(PLAIN_LINE), tmp_path).tick()
    bus = MemoryBus()
    await service(bus, answers(SECURITY_LINE), tmp_path, now=later).tick()

    assert len(alerts(bus)) == 1
    assert recalled(record(tmp_path), later).reasons == SECURITY


async def test_a_quiet_host_with_an_empty_record_leaves_it_alone(tmp_path: Path) -> None:
    earlier = NOW - timedelta(days=3)
    recorded(tmp_path, frozenset(), earlier)

    await service(MemoryBus(), answers(PLAIN_LINE), tmp_path).tick()

    assert recalled(record(tmp_path), NOW).at == earlier


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("not json", id="not JSON"),
        pytest.param('{"reasons": ["security updates are pending"]}', id="no date"),
        pytest.param(
            '{"reasons": [], "at": "2026-10-10T06:00:00Z", "by": "x"}', id="an unknown field"
        ),
        pytest.param('{"reasons": ["nope"], "at": "2026-10-10T06:00:00Z"}', id="no such reason"),
        pytest.param(
            '{"reasons": ["security updates are pending"], "at": "2026-10-11T06:00:00Z"}',
            id="dated after now",
        ),
    ],
)
async def test_a_record_that_cannot_be_used_sends(tmp_path: Path, content: str) -> None:
    record(tmp_path).parent.mkdir()
    record(tmp_path).write_text(content, encoding="utf-8")
    bus = MemoryBus()

    state = await service(bus, answers(SECURITY_LINE), tmp_path).tick()

    assert state is ServiceState.ONLINE
    assert len(alerts(bus)) == 1
    assert recalled(record(tmp_path), NOW) == Sent(reasons=SECURITY, at=NOW)


async def test_a_record_that_cannot_be_written_fails_the_run_after_sending(
    tmp_path: Path,
) -> None:
    record(tmp_path).parent.write_text("a file where the directory should be", encoding="utf-8")
    bus = MemoryBus()

    state = await service(bus, answers(SECURITY_LINE), tmp_path).tick()

    assert state is ServiceState.DEGRADED
    assert len(alerts(bus)) == 1
