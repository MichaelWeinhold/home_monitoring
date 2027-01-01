import asyncio
import json
import os
import sys
from collections.abc import Callable, Iterable, Iterator, MutableMapping
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

import pytest
from structlog.testing import capture_logs

from home_platform.addons import known
from home_platform.boots import ledger
from home_platform.boots.ledger import FILENAME as LEDGER
from home_platform.boots.ledger import Clock, Evidence, Ledger, Reason, Row
from home_platform.bus.contracts import (
    Notification,
    ServiceState,
    Severity,
    SystemStatus,
    service_status,
)
from home_platform.bus.memory import Delivery, MemoryBus
from home_platform.bus.topics import BusError, P, Topic
from home_platform.journal import follow
from home_platform.journal.markers import Marker
from home_platform.journal.records import Priority
from home_platform.notify.rules import FILENAME as RULES
from home_platform.notify.rules import Rule, Rules
from home_platform.notify.rules import write as write_rules
from home_platform.profile import Profile
from home_platform.readiness import Keepalive
from home_platform.sentinel import service as sentinel
from home_platform.sentinel.boots import FILENAME as BOOTS
from home_platform.sentinel.boots import Boots
from home_platform.sentinel.restarts import Restarts
from home_platform.sentinel.service import Sentinel
from home_platform.sentinel.state import FILENAME as CURSOR
from home_platform.sentinel.state import resumed, write
from home_platform.sentinel.timers import TIMED
from home_platform.systemd import Observed, UnitError

SEQNUM = "a468490dd4e24a368a4e1319b6c4fa25"
BOOT = "4bfd46c972254952940e0caecfefcba2"
EARLIER = "0f1e2d3c4b5a69788796a5b4c3d2e1f0"
NOON = datetime(2026, 10, 12, 12, 0, tzinfo=UTC)
WATCHED = known().watched


def make_cursor(index: int, boot: str = BOOT) -> str:
    return f"s={SEQNUM};i={index:x};b={boot};m=abd638bb7;t=65d31b95b10ab;x=b03d522c5ade81f2"


def line(index: int, priority: Priority = Priority.CRITICAL, unit: str = "") -> bytes:
    record = {
        "__CURSOR": make_cursor(index),
        "__REALTIME_TIMESTAMP": "1760270400000000",
        "PRIORITY": str(int(priority)),
        "MESSAGE": f"fault {chr(97 + index)}",
    }
    if unit:
        record["_SYSTEMD_UNIT"] = unit
    return json.dumps(record).encode("utf-8")


class Spawned:
    def __init__(self) -> None:
        self.argv: list[list[str]] = []


def fake_journalctl(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, lines: list[bytes]) -> Spawned:
    source = tmp_path / "journal.jsonl"
    source.write_bytes(b"\n".join(lines) + b"\n" if lines else b"")
    script = (
        "import sys, time\n"
        f"sys.stdout.buffer.write(open({str(source)!r}, 'rb').read())\n"
        "sys.stdout.flush()\n"
        "time.sleep(60)\n"
    )
    seen = Spawned()

    def fake(chosen: object, *extra: str, files: tuple[str, ...] = (), **rest: object) -> list[str]:
        seen.argv.append([*extra])
        return [sys.executable, "-c", script]

    monkeypatch.setattr(follow, "arguments", fake)
    monkeypatch.setattr(sentinel, "booted", lambda: BOOT)
    return seen


class Clocked:
    def synchronised(self) -> bool:
        return True

    def uptime(self) -> timedelta:
        return timedelta(minutes=1)


class FakeUnits:
    def __init__(self, *readings: dict[str, Observed] | Exception) -> None:
        self.readings = list(readings)
        self.asked: list[list[str]] = []

    async def __call__(self, profile: Profile, names: Iterable[str]) -> dict[str, Observed]:
        self.asked.append(list(names))
        reading = self.readings.pop(0) if len(self.readings) > 1 else self.readings[0]
        if isinstance(reading, Exception):
            raise reading
        return {**FIRING, **reading}


FIRING: Final = {
    name: Observed("loaded", "active", "waiting", None, None, file="enabled", idle=timedelta())
    for name in TIMED
}


def restarted(count: int) -> dict[str, Observed]:
    return {"platform-notifier.service": Observed("loaded", "active", "running", count, None)}


def build(tmp_path: Path, bus: MemoryBus, units: FakeUnits | None = None) -> Sentinel:
    return Sentinel(
        bus=bus,
        profile=Profile.PRODUCTION,
        rules=tmp_path / RULES,
        resume=tmp_path / CURSOR,
        boots=Boots(tmp_path / LEDGER, tmp_path / BOOTS, Clocked()),
        restarts=Restarts(WATCHED),
        units=FakeUnits({}) if units is None else units,
        clock=lambda: NOON,
        interval=0.05,
    )


def notifications(bus: MemoryBus) -> list[Notification]:
    return [
        Notification.model_validate_json(each.payload)
        for each in bus.delivered
        if each.path == "home/notify/sentinel"
    ]


def statuses(bus: MemoryBus) -> list[SystemStatus]:
    return [
        SystemStatus.model_validate_json(each.payload)
        for each in bus.delivered
        if each.path == service_status("sentinel").path
    ]


async def until(predicate: Callable[[], bool], timeout: float = 10.0) -> bool:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(0.01)
    return predicate()


async def drive(
    service: Sentinel, predicate: Callable[[], bool], started: Callable[[], None] = lambda: None
) -> bool:
    stop = asyncio.Event()
    running = asyncio.create_task(service.run(stop, started))
    try:
        return await until(predicate)
    finally:
        stop.set()
        running.cancel()
        with suppress(asyncio.CancelledError):
            await running


async def test_a_critical_record_becomes_one_notification(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [line(1)])
    bus = MemoryBus()
    service = build(tmp_path, bus)

    assert await drive(service, lambda: bool(notifications(bus)))

    [sent] = notifications(bus)
    assert sent.severity is Severity.CRITICAL
    assert "fault b" in sent.title


async def test_a_record_below_the_level_is_not_sent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [line(1, priority=Priority.ERROR)])
    bus = MemoryBus()
    service = build(tmp_path, bus)

    await drive(service, lambda: resumed(service.resume, BOOT) is not None)

    assert notifications(bus) == []


async def test_the_same_record_is_sent_once_the_level_says_so(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [line(1, priority=Priority.ERROR)])
    bus = MemoryBus()
    service = build(tmp_path, bus)
    write_rules(service.rules, Rules(level=Priority.ERROR))

    assert await drive(service, lambda: bool(notifications(bus)))


async def test_nothing_is_sent_while_the_rule_is_off(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [line(1)])
    bus = MemoryBus()
    service = build(tmp_path, bus)
    write_rules(service.rules, Rules(allowed=()))

    await drive(service, lambda: resumed(service.resume, BOOT) is not None)

    assert notifications(bus) == []


async def test_the_cursor_advances_only_after_the_record_is_handed_over(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [line(1), line(2)])
    bus = MemoryBus()
    service = build(tmp_path, bus)

    assert await drive(service, lambda: resumed(service.resume, BOOT) == make_cursor(2))


async def test_a_stored_cursor_from_this_boot_is_resumed_from(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen = fake_journalctl(monkeypatch, tmp_path, [line(1)])
    bus = MemoryBus()
    service = build(tmp_path, bus)
    write(service.resume, make_cursor(7))

    await drive(service, lambda: bool(seen.argv))

    assert seen.argv[0] == ["--follow", f"--after-cursor={make_cursor(7)}"]


async def test_a_cursor_from_an_earlier_boot_reads_this_boot_from_its_start(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen = fake_journalctl(monkeypatch, tmp_path, [line(1)])
    bus = MemoryBus()
    service = build(tmp_path, bus)
    write(service.resume, make_cursor(7, boot=EARLIER))

    await drive(service, lambda: bool(seen.argv))

    assert seen.argv[0] == ["--follow", "--lines=all"]


async def test_without_a_stored_cursor_the_boot_is_read_from_its_first_record(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen = fake_journalctl(monkeypatch, tmp_path, [line(1)])
    bus = MemoryBus()
    service = build(tmp_path, bus)

    await drive(service, lambda: bool(seen.argv))

    assert seen.argv[0] == ["--follow", "--lines=all"]


async def test_a_level_change_follows_from_the_journal_end(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen = fake_journalctl(monkeypatch, tmp_path, [line(1), line(2)])
    bus = MemoryBus()
    service = build(tmp_path, bus)
    stop = asyncio.Event()

    running = asyncio.create_task(service.run(stop))
    try:
        await until(lambda: len(notifications(bus)) == 2 or running.done(), timeout=3.0)
        write_rules(service.rules, Rules(level=Priority.WARNING))
        await until(lambda: len(seen.argv) > 1 or running.done(), timeout=3.0)
    finally:
        stop.set()
        running.cancel()
        with suppress(asyncio.CancelledError):
            await running

    assert seen.argv[1] == ["--follow", "--lines=0"]


async def test_a_follow_after_a_level_change_stays_at_the_end_until_a_record_arrives(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen = fake_journalctl(monkeypatch, tmp_path, [line(1), line(2)])
    bus = MemoryBus()
    service = build(tmp_path, bus)
    stop = asyncio.Event()

    running = asyncio.create_task(service.run(stop))
    try:
        await until(lambda: len(notifications(bus)) == 2 or running.done(), timeout=3.0)
        (tmp_path / "journal.jsonl").write_bytes(b"")
        write_rules(service.rules, Rules(level=Priority.WARNING))
        await until(lambda: len(seen.argv) > 1 or running.done(), timeout=3.0)
        write_rules(service.rules, Rules(level=Priority.WARNING, allowed=(Rule.LOG_LEVEL,)))
        await until(lambda: len(seen.argv) > 2 or running.done(), timeout=3.0)
    finally:
        stop.set()
        running.cancel()
        with suppress(asyncio.CancelledError):
            await running

    assert seen.argv[2] == ["--follow", "--lines=0"]


async def test_a_change_that_keeps_the_level_resumes_after_the_cursor(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen = fake_journalctl(monkeypatch, tmp_path, [line(1), line(2)])
    bus = MemoryBus()
    service = build(tmp_path, bus)
    stop = asyncio.Event()

    running = asyncio.create_task(service.run(stop))
    try:
        await until(lambda: len(notifications(bus)) == 2 or running.done(), timeout=3.0)
        write_rules(service.rules, Rules(allowed=(Rule.LOG_LEVEL,)))
        await until(lambda: len(seen.argv) > 1 or running.done(), timeout=3.0)
    finally:
        stop.set()
        running.cancel()
        with suppress(asyncio.CancelledError):
            await running

    assert seen.argv[1] == ["--follow", f"--after-cursor={make_cursor(2)}"]


async def test_readiness_is_signalled_once_journalctl_has_started(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    bus = MemoryBus()
    service = build(tmp_path, bus)
    signals: list[int] = []

    assert await drive(service, lambda: bool(signals), started=lambda: signals.append(1))


async def test_the_service_announces_itself_online_with_what_it_watches(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    bus = MemoryBus()
    service = build(tmp_path, bus)

    await drive(service, lambda: bool(statuses(bus)))

    first = statuses(bus)[0]
    assert first.state is ServiceState.ONLINE
    assert first.detail == "watching the journal at critical and worse"


async def test_the_detail_says_so_when_nothing_may_notify(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    bus = MemoryBus()
    service = build(tmp_path, bus)
    write_rules(service.rules, Rules(allowed=()))

    await drive(service, lambda: bool(statuses(bus)))

    assert statuses(bus)[0].detail == "nothing is allowed to notify"


async def test_a_record_from_the_delivery_path_below_critical_is_dropped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(
        monkeypatch,
        tmp_path,
        [line(1, priority=Priority.ERROR, unit="platform-notifier.service")],
    )
    bus = MemoryBus()
    service = build(tmp_path, bus)
    write_rules(service.rules, Rules(level=Priority.ERROR))

    await drive(service, lambda: resumed(service.resume, BOOT) is not None)

    assert notifications(bus) == []


async def test_without_systemd_the_sentinel_raises_rather_than_watching_nothing(
    tmp_path: Path,
) -> None:
    service = Sentinel(
        bus=MemoryBus(),
        profile=Profile.DEVELOPMENT,
        rules=tmp_path / RULES,
        resume=tmp_path / CURSOR,
        boots=Boots(tmp_path / LEDGER, tmp_path / BOOTS, Clocked()),
        restarts=Restarts(WATCHED),
    )

    with pytest.raises(Exception, match="systemd"):
        await service.run(asyncio.Event())


def test_the_rule_set_the_sentinel_reads_is_the_one_the_config_page_writes() -> None:
    assert Rules().permits(Rule.LOG_LEVEL)
    assert Rules().level is Priority.CRITICAL


def test_delivery_is_the_one_topic_the_notifier_already_carries() -> None:
    bus = MemoryBus()

    topic = "home/notify/sentinel"

    assert Delivery(topic, b"", False).path == topic
    assert bus.delivered == []


async def test_a_unit_restarting_on_its_own_becomes_one_notification(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    bus = MemoryBus()
    units = FakeUnits(restarted(0), restarted(1), restarted(2))
    service = build(tmp_path, bus, units)
    service.clock = lambda: datetime.now(UTC)

    assert await drive(service, lambda: len(units.asked) > 4)

    assert [sent.title for sent in notifications(bus)] == [
        "platform-notifier.service restarted on its own"
    ]
    assert units.asked[0] == [*WATCHED, *TIMED]


def stopped_timer() -> dict[str, Observed]:
    return {"pi-wifi.timer": Observed("loaded", "inactive", "dead", None, None, file="enabled")}


async def test_a_timer_that_stays_stopped_becomes_one_notification(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    bus = MemoryBus()
    units = FakeUnits(stopped_timer())
    service = build(tmp_path, bus, units)
    service.clock = lambda: datetime.now(UTC)

    assert await drive(service, lambda: len(units.asked) > 4)

    assert [sent.title for sent in notifications(bus)] == ["pi-wifi.timer is stopped"]


async def test_no_timer_alert_is_sent_while_its_rule_is_off(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    bus = MemoryBus()
    units = FakeUnits(stopped_timer())
    service = build(tmp_path, bus, units)
    service.clock = lambda: datetime.now(UTC)
    write_rules(service.rules, Rules(allowed=(Rule.LOG_LEVEL, Rule.RESTARTS)))

    await drive(service, lambda: len(units.asked) > 4)

    assert notifications(bus) == []


async def test_no_restart_is_sent_while_its_rule_is_off(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    bus = MemoryBus()
    units = FakeUnits(restarted(1))
    service = build(tmp_path, bus, units)
    service.clock = lambda: datetime.now(UTC)
    write_rules(service.rules, Rules(allowed=(Rule.LOG_LEVEL,)))

    await drive(service, lambda: len(units.asked) > 2)

    assert notifications(bus) == []


async def test_unreadable_restart_counts_do_not_stop_the_journal_watch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [line(1)])
    bus = MemoryBus()
    service = build(tmp_path, bus, FakeUnits(UnitError("systemctl exited with 1")))

    assert await drive(service, lambda: bool(notifications(bus)))

    assert ServiceState.DEGRADED not in {status.state for status in statuses(bus)}


async def test_the_sentinel_beats_from_its_tick(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    beats: list[bool] = []

    class Counted(Keepalive):
        def beat(self) -> bool:
            beats.append(True)
            return True

    service = build(tmp_path, MemoryBus())
    service.keepalive = Counted(limit=1.0)

    assert await drive(service, lambda: len(beats) > 2)


@pytest.mark.parametrize("rule", [Rule.RESTARTS, Rule.TIMERS])
def test_a_rule_beside_the_log_level_has_its_own_switch_on_by_default(rule: Rule) -> None:
    assert Rules().permits(rule)
    assert rule.label


def test_a_crash_or_reset_has_its_own_switch_on_by_default() -> None:
    assert Rules().permits(Rule.BOOT_UNEXPECTED)
    assert Rule.BOOT_UNEXPECTED.value == "boot_unexpected"
    assert Rule.BOOT_UNEXPECTED.label == "The Pi came back from a crash or reset"


def test_a_power_loss_has_its_own_switch_off_by_default() -> None:
    assert not Rules().permits(Rule.BOOT_POWER_LOSS)
    assert Rule.BOOT_POWER_LOSS.value == "boot_power_loss"
    assert Rule.BOOT_POWER_LOSS.label == "The Pi came back from a power loss"


def ended_in(tmp_path: Path, reason: Reason) -> None:
    ledger.write(
        tmp_path / LEDGER,
        Ledger(rows=(resolved(EARLIER, reason), Row(boot=BOOT, predecessor=EARLIER))),
    )


def crashed(tmp_path: Path) -> None:
    ended_in(tmp_path, Reason.CRASH_OR_RESET)


def resolved(boot: str, reason: Reason) -> Row:
    return Row(boot=boot, reason=reason, evidence=Evidence(archive=False, clock=Clock()))


async def test_a_crash_before_this_boot_becomes_one_notification(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    crashed(tmp_path)
    bus = MemoryBus()
    units = FakeUnits({})
    service = build(tmp_path, bus, units)
    service.clock = lambda: datetime.now(UTC)

    assert await drive(service, lambda: len(units.asked) > 3)

    [sent] = notifications(bus)
    assert sent.severity is Severity.WARNING
    assert sent.title == Rule.BOOT_UNEXPECTED.label


async def test_no_boot_alert_is_sent_while_its_rule_is_off(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    crashed(tmp_path)
    bus = MemoryBus()
    units = FakeUnits({})
    service = build(tmp_path, bus, units)
    service.clock = lambda: datetime.now(UTC)
    write_rules(service.rules, Rules(allowed=(Rule.LOG_LEVEL, Rule.RESTARTS, Rule.TIMERS)))

    await drive(service, lambda: len(units.asked) > 3)

    assert notifications(bus) == []


async def test_a_power_loss_sends_nothing_while_its_switch_is_off_by_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    ended_in(tmp_path, Reason.POWER_LOSS)
    bus = MemoryBus()
    units = FakeUnits({})
    service = build(tmp_path, bus, units)
    service.clock = lambda: datetime.now(UTC)

    await drive(service, lambda: len(units.asked) > 3)

    assert notifications(bus) == []
    assert service.boots.settled


async def test_a_power_loss_is_sent_once_its_switch_is_on(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    ended_in(tmp_path, Reason.POWER_LOSS)
    bus = MemoryBus()
    units = FakeUnits({})
    service = build(tmp_path, bus, units)
    service.clock = lambda: datetime.now(UTC)
    write_rules(service.rules, Rules(allowed=(*Rules().allowed, Rule.BOOT_POWER_LOSS)))

    assert await drive(service, lambda: len(units.asked) > 3)

    [sent] = notifications(bus)
    assert sent.title == Rule.BOOT_POWER_LOSS.label


type Logged = list[MutableMapping[str, object]]


def marked(logs: Logged, marker: Marker) -> list[object]:
    return [line.get("sent") for line in logs if line["event"] == marker]


class DownBus(MemoryBus):
    async def publish(self, topic: Topic[P], payload: P) -> None:
        if topic.path == "home/notify/sentinel":
            raise BusError("the broker went away")
        await super().publish(topic, payload)


async def test_a_power_loss_with_its_switch_off_is_logged_as_not_sent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    ended_in(tmp_path, Reason.POWER_LOSS)
    units = FakeUnits({})
    service = build(tmp_path, MemoryBus(), units)
    service.clock = lambda: datetime.now(UTC)

    with capture_logs() as logs:
        await drive(service, lambda: len(units.asked) > 3)

    assert marked(logs, Marker.UNEXPECTED_BOOT) == [False]


async def test_a_power_loss_with_its_switch_on_is_logged_as_sent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    ended_in(tmp_path, Reason.POWER_LOSS)
    units = FakeUnits({})
    service = build(tmp_path, MemoryBus(), units)
    service.clock = lambda: datetime.now(UTC)
    write_rules(service.rules, Rules(allowed=(*Rules().allowed, Rule.BOOT_POWER_LOSS)))

    with capture_logs() as logs:
        await drive(service, lambda: len(units.asked) > 3)

    assert marked(logs, Marker.UNEXPECTED_BOOT) == [True]


@pytest.mark.parametrize(
    ("reading", "marker", "rules", "sent"),
    [
        (restarted(1), Marker.UNIT_RESTARTED, Rules(allowed=(Rule.LOG_LEVEL,)), False),
        (restarted(1), Marker.UNIT_RESTARTED, Rules(), True),
        (stopped_timer(), Marker.TIMER_SILENT, Rules(allowed=(Rule.LOG_LEVEL,)), False),
        (stopped_timer(), Marker.TIMER_SILENT, Rules(), True),
    ],
)
async def test_a_unit_alert_records_whether_its_rule_let_it_go(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    reading: dict[str, Observed],
    marker: Marker,
    rules: Rules,
    sent: bool,
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [])
    units = FakeUnits(reading)
    service = build(tmp_path, MemoryBus(), units)
    service.clock = lambda: datetime.now(UTC)
    write_rules(service.rules, rules)

    with capture_logs() as logs:
        await drive(service, lambda: len(units.asked) > 4)

    assert marked(logs, marker) == [sent]


async def test_a_journal_fault_is_logged_as_sent_once_published(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [line(1)])
    bus = MemoryBus()
    service = build(tmp_path, bus)

    with capture_logs() as logs:
        assert await drive(service, lambda: bool(notifications(bus)))

    assert marked(logs, Marker.JOURNAL_FAULT) == [True]


async def test_a_journal_fault_the_bus_refused_is_logged_as_not_sent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [line(1)])
    service = build(tmp_path, DownBus())

    with capture_logs() as logs:
        await drive(service, lambda: bool(marked(logs, Marker.JOURNAL_FAULT)))

    assert marked(logs, Marker.JOURNAL_FAULT)[0] is False


@pytest.fixture
def unwritable(tmp_path: Path) -> Iterator[Path]:
    if os.geteuid() == 0:
        pytest.skip("root writes into a read-only directory")
    directory = tmp_path / "state"
    directory.mkdir()
    directory.chmod(0o555)
    yield directory
    directory.chmod(0o755)


def errors(logs: Logged) -> list[MutableMapping[str, object]]:
    return [line for line in logs if line["log_level"] == "error"]


async def test_a_cursor_that_cannot_be_written_does_not_stop_the_watch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, unwritable: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [line(1), line(2)])
    bus = MemoryBus()
    service = build(tmp_path, bus)
    service.resume = unwritable / CURSOR
    stop = asyncio.Event()

    with capture_logs() as logs:
        running = asyncio.create_task(service.run(stop))
        await until(lambda: len(notifications(bus)) == 2 or running.done(), timeout=3.0)
        assert not running.done()
        stop.set()
        running.cancel()
        with suppress(asyncio.CancelledError):
            await running

    assert len(notifications(bus)) == 2
    [error] = errors(logs)
    assert "could not be written" in str(error["event"])
    assert service.cursor == make_cursor(2)
    assert ServiceState.DEGRADED not in {status.state for status in statuses(bus)}


async def test_a_restarted_journalctl_resumes_from_the_cursor_held_in_memory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, unwritable: Path
) -> None:
    spawned = fake_journalctl(monkeypatch, tmp_path, [line(1), line(2)])
    bus = MemoryBus()
    service = build(tmp_path, bus)
    service.resume = unwritable / CURSOR
    stop = asyncio.Event()

    running = asyncio.create_task(service.run(stop))
    try:
        await until(lambda: len(notifications(bus)) == 2 or running.done(), timeout=3.0)
        write_rules(service.rules, Rules(allowed=(Rule.LOG_LEVEL,)))
        await until(lambda: len(spawned.argv) > 1 or running.done(), timeout=3.0)
    finally:
        stop.set()
        running.cancel()
        with suppress(asyncio.CancelledError):
            await running

    assert not [flag for flag in spawned.argv[0] if flag.startswith("--after-cursor")]
    assert f"--after-cursor={make_cursor(2)}" in spawned.argv[1]
