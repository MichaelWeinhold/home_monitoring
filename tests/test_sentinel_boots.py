from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

import pytest

from home_platform.boots import ledger
from home_platform.boots.ledger import FILENAME, Clock, End, Evidence, Ledger, Reason, Row, Source
from home_platform.bus.contracts import Severity
from home_platform.sentinel.boots import ALERTED, Boots, remember, reported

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


def boots(tmp_path: Path) -> Boots:
    return Boots(tmp_path / FILENAME, tmp_path / "sentinel-boot.json")


@pytest.mark.parametrize("reason", RESOLVABLE)
def test_only_a_power_loss_or_a_crash_alerts(tmp_path: Path, reason: Reason) -> None:
    write(tmp_path, *after(reason))

    sent = boots(tmp_path).observe(BOOT, NOON)

    assert len(sent) == (1 if reason in ALERTED else 0)
    assert reported(tmp_path / "sentinel-boot.json") == BOOT


def test_the_alerting_reasons_are_the_two_adr_0022_names() -> None:
    assert {Reason.POWER_LOSS, Reason.CRASH_OR_RESET} == ALERTED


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

    assert sent.severity is Severity.WARNING
    assert sent.service == "sentinel"
    assert "a power loss" in sent.body
    assert "off for 47 minutes" in sent.body


def test_an_anchored_end_is_an_upper_bound(tmp_path: Path) -> None:
    ended = End(at=NOON - timedelta(minutes=30), source=Source.ANCHOR)
    write(tmp_path, *after(Reason.CRASH_OR_RESET, ended, started=NOON))

    [sent] = boots(tmp_path).observe(BOOT, NOON)

    assert "off for at most 30 minutes" in sent.body


def test_an_unknown_end_says_so(tmp_path: Path) -> None:
    write(tmp_path, *after(Reason.POWER_LOSS))

    [sent] = boots(tmp_path).observe(BOOT, NOON)

    assert "not known" in sent.body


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
