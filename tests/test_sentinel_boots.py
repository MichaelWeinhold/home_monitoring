import os
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

import pytest
from structlog.testing import capture_logs

from home_platform.boots import ledger
from home_platform.boots.ledger import FILENAME, Clock, End, Evidence, Ledger, Reason, Row, Source
from home_platform.bus.contracts import Severity
from home_platform.capabilities import CapabilityError
from home_platform.notify.rules import Rule
from home_platform.sentinel.boots import ALERTED, PATIENCE, Boots, remember, reported, spoken

BOOT: Final = "4bfd46c972254952940e0caecfefcba2"
EARLIER: Final = "0f1e2d3c4b5a69788796a5b4c3d2e1f0"
NOON: Final = datetime(2026, 10, 12, 12, 0, tzinfo=UTC)
RESOLVABLE: Final = tuple(
    reason for reason in Reason if reason not in {Reason.RUNNING, Reason.FIRST_BOOT}
)


def resolved(reason: Reason, ended: End | None = None) -> Row:
    return Row(
        boot=EARLIER,
        reason=reason,
        ended=ended,
        evidence=Evidence(archive=False, clock=Clock()),
    )


def write(tmp_path: Path, *rows: Row) -> None:
    ledger.write(tmp_path / FILENAME, Ledger(rows=rows))


def after(
    reason: Reason, ended: End | None = None, started: datetime | None = None
) -> tuple[Row, Row]:
    return resolved(reason, ended), Row(boot=BOOT, predecessor=EARLIER, started=started)


@dataclass(slots=True)
class FakeHost:
    clocked: bool | CapabilityError = True
    up: timedelta | CapabilityError = timedelta(minutes=2)
    asked: list[str] = field(default_factory=list)

    def synchronised(self) -> bool:
        self.asked.append("synchronised")
        if isinstance(self.clocked, CapabilityError):
            raise self.clocked
        return self.clocked

    def uptime(self) -> timedelta:
        self.asked.append("uptime")
        if isinstance(self.up, CapabilityError):
            raise self.up
        return self.up


def boots(tmp_path: Path, host: FakeHost | None = None) -> Boots:
    return Boots(
        tmp_path / FILENAME, tmp_path / "sentinel-boot.json", FakeHost() if host is None else host
    )


@pytest.mark.parametrize("reason", RESOLVABLE)
def test_only_a_power_loss_or_a_crash_alerts(tmp_path: Path, reason: Reason) -> None:
    write(tmp_path, *after(reason))

    sent = boots(tmp_path).observe(BOOT, NOON)

    assert len(sent) == (1 if reason in ALERTED else 0)
    assert reported(tmp_path / "sentinel-boot.json") == BOOT


def test_the_alerting_reasons_are_the_two_adr_0022_names() -> None:
    assert {Reason.POWER_LOSS, Reason.CRASH_OR_RESET} == ALERTED


@pytest.mark.parametrize(
    ("reason", "rule", "title"),
    [
        (Reason.CRASH_OR_RESET, Rule.BOOT_UNEXPECTED, "The Pi came back from a crash or reset"),
        (Reason.POWER_LOSS, Rule.BOOT_POWER_LOSS, "The Pi came back from a power loss"),
    ],
)
def test_each_reason_alerts_under_its_own_rule_and_says_which_it_was(
    tmp_path: Path, reason: Reason, rule: Rule, title: str
) -> None:
    write(tmp_path, *after(reason))

    [sent] = boots(tmp_path).observe(BOOT, NOON)

    assert sent.rule is rule
    assert sent.message.title == title


def test_the_running_boot_starts_at_now_minus_the_uptime(tmp_path: Path) -> None:
    ended = End(at=NOON - timedelta(minutes=40), source=Source.ANCHOR)
    write(tmp_path, *after(Reason.POWER_LOSS, ended))
    host = FakeHost(up=timedelta(minutes=10))

    [sent] = boots(tmp_path, host).observe(BOOT, NOON)

    assert "It was off for at most 30 minutes." in sent.message.body


def test_a_long_time_off_is_spoken_in_hours_and_minutes() -> None:
    assert spoken(timedelta(hours=9, minutes=12, seconds=40)) == "9 h 12 min"
    assert spoken(timedelta(minutes=59)) == "59 minutes"


def test_an_unsynchronised_clock_holds_the_alert_back_and_records_nothing(
    tmp_path: Path,
) -> None:
    ended = End(at=NOON - timedelta(minutes=40), source=Source.ANCHOR)
    write(tmp_path, *after(Reason.CRASH_OR_RESET, ended))
    host = FakeHost(clocked=False, up=timedelta(seconds=20))
    tracker = boots(tmp_path, host)

    assert tracker.observe(BOOT, NOON) == []
    assert not tracker.settled
    assert reported(tmp_path / "sentinel-boot.json") is None

    host.clocked, host.up = True, timedelta(seconds=50)
    [sent] = tracker.observe(BOOT, NOON)

    assert "off for at most 39 minutes" in sent.message.body
    assert reported(tmp_path / "sentinel-boot.json") == BOOT


def test_after_fifteen_minutes_unsynchronised_it_sends_without_the_time_off(
    tmp_path: Path,
) -> None:
    ended = End(at=NOON - timedelta(minutes=40), source=Source.ANCHOR)
    write(tmp_path, *after(Reason.POWER_LOSS, ended))
    host = FakeHost(clocked=False, up=PATIENCE)

    [sent] = boots(tmp_path, host).observe(BOOT, NOON)

    assert "How long it was off is not known." in sent.message.body


def test_a_clock_that_cannot_be_asked_waits_like_an_unsynchronised_one(tmp_path: Path) -> None:
    write(tmp_path, *after(Reason.POWER_LOSS))
    host = FakeHost(clocked=CapabilityError("timedatectl failed"), up=timedelta(minutes=1))
    tracker = boots(tmp_path, host)

    assert tracker.observe(BOOT, NOON) == []

    host.up = PATIENCE
    assert len(tracker.observe(BOOT, NOON)) == 1


def test_an_unreadable_uptime_sends_without_the_time_off(tmp_path: Path) -> None:
    ended = End(at=NOON - timedelta(minutes=40), source=Source.ANCHOR)
    write(tmp_path, *after(Reason.CRASH_OR_RESET, ended))
    host = FakeHost(up=CapabilityError("/proc/uptime could not be read"))

    [sent] = boots(tmp_path, host).observe(BOOT, NOON)

    assert "How long it was off is not known." in sent.message.body


def test_a_recorded_start_is_used_without_asking_the_host(tmp_path: Path) -> None:
    ended = End(at=NOON - timedelta(minutes=47), source=Source.SHUTDOWN)
    write(tmp_path, *after(Reason.POWER_LOSS, ended, started=NOON))
    host = FakeHost(clocked=False, up=timedelta(seconds=5))

    [sent] = boots(tmp_path, host).observe(BOOT, NOON)

    assert "off for 47 minutes" in sent.message.body
    assert host.asked == []


@pytest.mark.parametrize("reason", sorted(set(RESOLVABLE) - ALERTED))
def test_a_silent_reason_settles_without_waiting_for_the_clock(
    tmp_path: Path, reason: Reason
) -> None:
    write(tmp_path, *after(reason))
    host = FakeHost(clocked=False, up=timedelta(seconds=5))
    tracker = boots(tmp_path, host)

    assert tracker.observe(BOOT, NOON) == []
    assert tracker.settled
    assert host.asked == []


def test_a_first_boot_is_silent(tmp_path: Path) -> None:
    write(tmp_path, Row(boot=BOOT))

    assert boots(tmp_path).observe(BOOT, NOON) == []


def test_a_pruned_predecessor_is_unexplained_and_silent(tmp_path: Path) -> None:
    write(tmp_path, Row(boot=BOOT, predecessor=EARLIER))

    assert boots(tmp_path).observe(BOOT, NOON) == []


def test_the_alert_is_a_warning_naming_the_reason_and_the_time_off(tmp_path: Path) -> None:
    ended = End(at=NOON - timedelta(minutes=47), source=Source.SHUTDOWN)
    write(tmp_path, *after(Reason.POWER_LOSS, ended, started=NOON))

    [sent] = boots(tmp_path).observe(BOOT, NOON)

    assert sent.message.severity is Severity.WARNING
    assert "a power loss" in sent.message.body
    assert "off for 47 minutes" in sent.message.body


def test_an_anchored_end_is_an_upper_bound(tmp_path: Path) -> None:
    ended = End(at=NOON - timedelta(minutes=30), source=Source.ANCHOR)
    write(tmp_path, *after(Reason.CRASH_OR_RESET, ended, started=NOON))

    [sent] = boots(tmp_path).observe(BOOT, NOON)

    assert "off for at most 30 minutes" in sent.message.body


def test_an_unknown_end_says_so(tmp_path: Path) -> None:
    write(tmp_path, *after(Reason.POWER_LOSS))

    [sent] = boots(tmp_path).observe(BOOT, NOON)

    assert "not known" in sent.message.body


def test_the_same_tracker_sends_once(tmp_path: Path) -> None:
    write(tmp_path, *after(Reason.POWER_LOSS))
    tracker = boots(tmp_path)

    assert len(tracker.observe(BOOT, NOON)) == 1
    assert tracker.observe(BOOT, NOON) == []


def test_a_second_start_in_the_same_boot_sends_nothing(tmp_path: Path) -> None:
    write(tmp_path, *after(Reason.POWER_LOSS))

    assert len(boots(tmp_path).observe(BOOT, NOON)) == 1
    assert boots(tmp_path).observe(BOOT, NOON) == []


def test_a_report_from_an_earlier_boot_does_not_silence_this_one(tmp_path: Path) -> None:
    write(tmp_path, *after(Reason.CRASH_OR_RESET))
    remember(tmp_path / "sentinel-boot.json", EARLIER)

    assert len(boots(tmp_path).observe(BOOT, NOON)) == 1


def test_a_row_written_late_is_sent_once_it_appears(tmp_path: Path) -> None:
    write(tmp_path, resolved(Reason.POWER_LOSS))
    tracker = boots(tmp_path)

    assert tracker.observe(BOOT, NOON) == []
    assert reported(tmp_path / "sentinel-boot.json") is None

    write(tmp_path, *after(Reason.POWER_LOSS))

    assert len(tracker.observe(BOOT, NOON)) == 1
    assert tracker.observe(BOOT, NOON) == []


def test_no_ledger_yet_waits(tmp_path: Path) -> None:
    tracker = boots(tmp_path)

    assert tracker.observe(BOOT, NOON) == []
    assert not tracker.settled


def test_an_unreadable_ledger_sends_nothing_and_records_nothing(tmp_path: Path) -> None:
    (tmp_path / FILENAME).write_text("{", encoding="utf-8")
    tracker = boots(tmp_path)

    assert tracker.observe(BOOT, NOON) == []
    assert tracker.settled
    assert reported(tmp_path / "sentinel-boot.json") is None


def test_a_refused_report_file_reads_as_nothing_reported(tmp_path: Path) -> None:
    (tmp_path / "sentinel-boot.json").write_text('{"boot": "nope", "extra": 1}', encoding="utf-8")

    assert reported(tmp_path / "sentinel-boot.json") is None


def test_a_report_that_cannot_be_written_is_logged_and_held_in_memory(tmp_path: Path) -> None:
    if os.geteuid() == 0:
        pytest.skip("root writes into a read-only directory")
    write(tmp_path, *after(Reason.CRASH_OR_RESET))
    state = tmp_path / "state"
    state.mkdir()
    state.chmod(0o555)
    tracker = Boots(tmp_path / FILENAME, state / "sentinel-boot.json", FakeHost())
    try:
        with capture_logs() as logs:
            first = tracker.observe(BOOT, NOON)
            second = tracker.observe(BOOT, NOON)
    finally:
        state.chmod(0o755)

    assert len(first) == 1
    assert second == []
    [error] = [line for line in logs if line["log_level"] == "error"]
    assert "could not be written" in str(error["event"])
    assert reported(state / "sentinel-boot.json") is None
