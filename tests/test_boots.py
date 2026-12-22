import json
import shutil
import stat
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from home_platform import clock as system_clock
from home_platform.boots import intent, recorder
from home_platform.boots import ledger as ledger_module
from home_platform.boots.evidence import POWER_KEY, SHUTDOWN, Pi, Tail, clock, tail
from home_platform.boots.ledger import (
    FILE_MODE,
    KEPT_BOOTS,
    Clock,
    Ledger,
    LedgerError,
    Reason,
    Route,
    Row,
    Rtc,
    Source,
    logs,
    path,
    read,
    write,
)
from home_platform.capabilities import CapabilityError
from home_platform.journal.archive import Boot
from home_platform.journal.records import JournalError
from home_platform.profile import Profile, layout

FIRST = "0a80544c0000400080000000000000a1"
SECOND = "30be78b30000400080000000000000b2"
THIRD = "ff9113e00000400080000000000000c3"
STARTED = datetime(2026, 10, 9, 10, 40, 8, tzinfo=UTC)
LOST = Clock(rtc=Rtc.LOST, anchor=datetime(2026, 10, 9, 10, 31, 28, tzinfo=UTC))
HELD = Clock(rtc=Rtc.HELD)


@dataclass
class FakeHost:
    boot: str
    at: datetime = STARTED
    up: timedelta = timedelta(seconds=20)
    synced: bool = True
    evidence: Clock = field(default_factory=Clock)
    tails: dict[str, Tail] = field(default_factory=dict)
    read: list[str] = field(default_factory=list)

    def booted(self) -> str:
        return self.boot

    def now(self) -> datetime:
        return self.at

    def uptime(self) -> timedelta:
        return self.up

    def synchronised(self) -> bool:
        return self.synced

    def clock(self) -> Clock:
        return self.evidence

    def tail(self, boot: Boot) -> Tail | None:
        self.read.append(boot.id)
        return self.tails.get(boot.id)


def ledger_file(tmp_path: Path) -> Path:
    return tmp_path / "journal" / "boot-ledger.json"


def intent_file(tmp_path: Path) -> Path:
    return tmp_path / "pi-sleep" / "halt-intent.json"


def archive(tmp_path: Path, boot: str) -> None:
    (tmp_path / "journal" / boot).mkdir(parents=True)


def lived(
    tmp_path: Path,
    boot: str = FIRST,
    *,
    orderly: bool = False,
    halting: bool = False,
    archived: Tail | None = None,
    synced: bool = True,
) -> FakeHost:
    host = FakeHost(boot, synced=synced)
    recorder.opened(ledger_file(tmp_path), tmp_path / "journal", host, intent_file(tmp_path))
    if halting:
        recorder.intended(intent_file(tmp_path), host, datetime(2026, 10, 10, 6, 30))
    if orderly:
        host.at = STARTED + timedelta(hours=1)
        host.up = timedelta(hours=1, seconds=20)
        recorder.shut(ledger_file(tmp_path), host)
    if archived is not None:
        archive(tmp_path, boot)
        host.tails[boot] = archived
    return host


def next_boot(
    tmp_path: Path, previous: FakeHost, evidence: Clock, boot: str = SECOND
) -> tuple[Ledger, Row]:
    host = FakeHost(
        boot, at=STARTED + timedelta(hours=3), up=timedelta(seconds=30), evidence=evidence
    )
    host.tails = previous.tails
    row = recorder.opened(ledger_file(tmp_path), tmp_path / "journal", host, intent_file(tmp_path))
    return read(ledger_file(tmp_path)), row


def resolved(ledger: Ledger, boot: str = FIRST) -> Row:
    row = ledger.find(boot)
    assert row is not None
    return row


def ended(route: Route | None) -> Tail:
    return Tail(STARTED + timedelta(hours=1), timedelta(hours=1, seconds=20), route)


def snapshot(hours: int = 4) -> Tail:
    return Tail(STARTED + timedelta(hours=hours), timedelta(hours=hours, seconds=20), None)


def line(**fields: object) -> bytes:
    return json.dumps({key: str(value) for key, value in fields.items()}).encode()


def test_the_first_boot_in_an_empty_ledger_has_no_predecessor_and_is_not_an_exception(
    tmp_path: Path,
) -> None:
    host = FakeHost(FIRST, evidence=HELD)

    row = recorder.opened(ledger_file(tmp_path), tmp_path / "journal", host, intent_file(tmp_path))

    ledger = read(ledger_file(tmp_path))
    assert row.predecessor is None
    assert ledger.cause(row) is Reason.FIRST_BOOT
    assert row.reason is Reason.RUNNING


def test_the_row_for_the_boot_that_is_up_is_running_with_its_true_start(tmp_path: Path) -> None:
    host = FakeHost(FIRST, up=timedelta(seconds=20), evidence=HELD)

    row = recorder.opened(ledger_file(tmp_path), tmp_path / "journal", host, intent_file(tmp_path))

    assert row.reason is Reason.RUNNING
    assert row.started == STARTED - timedelta(seconds=20)
    assert row.clock == HELD
    assert row.evidence is None


def test_a_boot_opened_before_the_clock_is_synchronised_has_no_start(tmp_path: Path) -> None:
    host = FakeHost(FIRST, synced=False)

    row = recorder.opened(ledger_file(tmp_path), tmp_path / "journal", host, intent_file(tmp_path))

    assert row.started is None


def test_a_recorded_halt_intent_resolves_as_a_scheduled_halt(tmp_path: Path) -> None:
    previous = lived(tmp_path, orderly=True, halting=True, archived=ended(Route.HALT))

    ledger, row = next_boot(tmp_path, previous, HELD)

    first = resolved(ledger)
    assert first.reason is Reason.SCHEDULED_HALT
    assert first.route is Route.HALT
    assert first.intent is not None
    assert first.intent.wakes == datetime(2026, 10, 10, 6, 30).astimezone(UTC)
    assert ledger.cause(row) is Reason.SCHEDULED_HALT


def test_an_orderly_ending_with_the_clock_intact_is_orderly_and_keeps_its_route(
    tmp_path: Path,
) -> None:
    previous = lived(tmp_path, orderly=True, archived=ended(Route.REBOOT))

    ledger, row = next_boot(tmp_path, previous, HELD)

    first = resolved(ledger)
    assert first.reason is Reason.ORDERLY
    assert first.route is Route.REBOOT
    assert first.uptime == timedelta(hours=1, seconds=20)
    assert first.ended is not None
    assert first.ended.source is Source.ARCHIVE
    assert first.ended.exact
    gap = ledger.gap(row)
    assert gap is not None
    assert gap.off == timedelta(hours=1, minutes=59, seconds=30)


def test_an_archive_with_a_route_marker_is_orderly_without_a_shutdown_record(
    tmp_path: Path,
) -> None:
    previous = lived(tmp_path, archived=ended(Route.POWEROFF))

    ledger, _ = next_boot(tmp_path, previous, HELD)

    assert resolved(ledger).reason is Reason.ORDERLY
    assert resolved(ledger).route is Route.POWEROFF


def test_an_orderly_ending_followed_by_the_epoch_clock_is_mains_off_after_shutdown(
    tmp_path: Path,
) -> None:
    previous = lived(tmp_path, orderly=True, archived=ended(Route.POWER_KEY))

    ledger, _ = next_boot(tmp_path, previous, LOST)

    first = resolved(ledger)
    assert first.reason is Reason.MAINS_OFF_AFTER_SHUTDOWN
    assert first.route is Route.POWER_KEY


def test_no_orderly_ending_and_the_epoch_clock_is_a_power_loss_bounded_by_the_anchor(
    tmp_path: Path,
) -> None:
    previous = lived(tmp_path)

    ledger, row = next_boot(tmp_path, previous, LOST)

    first = resolved(ledger)
    assert first.reason is Reason.POWER_LOSS
    assert first.route is None
    assert first.uptime is None
    assert first.ended is not None
    assert first.ended.source is Source.ANCHOR
    assert not first.ended.exact
    assert first.evidence is not None
    assert not first.evidence.archive
    assert first.evidence.clock == LOST
    gap = ledger.gap(row)
    assert gap is not None
    assert not gap.end.exact
    assert ledger.cause(row) is Reason.POWER_LOSS


def test_no_orderly_ending_with_the_clock_intact_is_a_crash_or_reset(tmp_path: Path) -> None:
    previous = lived(tmp_path)

    ledger, _ = next_boot(tmp_path, previous, HELD)

    assert resolved(ledger).reason is Reason.CRASH_OR_RESET


def test_no_record_no_archive_and_no_clock_evidence_is_unexplained(tmp_path: Path) -> None:
    previous = lived(tmp_path)

    ledger, row = next_boot(tmp_path, previous, Clock())

    first = resolved(ledger)
    assert first.reason is Reason.UNEXPLAINED
    assert first.ended is None
    assert ledger.gap(row) is None


def test_a_snapshot_after_a_cut_is_no_shutdown_and_bounds_the_end_from_below(
    tmp_path: Path,
) -> None:
    previous = lived(tmp_path, archived=snapshot(), synced=False)

    ledger, row = next_boot(tmp_path, previous, LOST)

    first = resolved(ledger)
    assert first.reason is Reason.POWER_LOSS
    assert first.route is None
    assert first.ended is not None
    assert first.ended.source is Source.SNAPSHOT
    assert first.ended.at == STARTED + timedelta(hours=4)
    assert not first.ended.exact
    assert first.started == STARTED - timedelta(seconds=20)
    assert first.uptime == timedelta(hours=4, seconds=20)
    assert first.evidence is not None
    assert not first.evidence.archive
    gap = ledger.gap(row)
    assert gap is not None
    assert not gap.end.exact
    assert logs(first, tmp_path / "journal") == Boot(FIRST, tmp_path / "journal" / FIRST)


def test_an_anchor_later_than_the_snapshot_is_the_end_and_uptime_runs_to_it(
    tmp_path: Path,
) -> None:
    previous = lived(tmp_path, archived=snapshot(), synced=False)
    anchor = STARTED + timedelta(hours=5)

    ledger, _ = next_boot(tmp_path, previous, Clock(rtc=Rtc.LOST, anchor=anchor))

    first = resolved(ledger)
    assert first.ended is not None
    assert first.ended.source is Source.ANCHOR
    assert first.ended.at == anchor
    assert first.started == STARTED - timedelta(seconds=20)
    assert first.uptime == timedelta(hours=5, seconds=20)


def test_a_snapshot_with_the_clock_intact_is_a_crash_or_reset_ending_at_the_snapshot(
    tmp_path: Path,
) -> None:
    previous = lived(tmp_path, archived=snapshot(), synced=False)

    ledger, _ = next_boot(tmp_path, previous, HELD)

    first = resolved(ledger)
    assert first.reason is Reason.CRASH_OR_RESET
    assert first.ended is not None
    assert first.ended.source is Source.SNAPSHOT


def test_a_snapshot_with_no_clock_evidence_is_unexplained_and_still_dates_its_life(
    tmp_path: Path,
) -> None:
    previous = lived(tmp_path, archived=snapshot(), synced=False)

    ledger, _ = next_boot(tmp_path, previous, Clock())

    first = resolved(ledger)
    assert first.reason is Reason.UNEXPLAINED
    assert first.ended is not None
    assert first.ended.source is Source.SNAPSHOT
    assert first.uptime == timedelta(hours=4, seconds=20)


def test_a_start_recorded_at_boot_is_kept_over_the_snapshots(tmp_path: Path) -> None:
    previous = lived(tmp_path, archived=snapshot())

    ledger, _ = next_boot(tmp_path, previous, LOST)

    first = resolved(ledger)
    assert first.started == STARTED - timedelta(seconds=20)
    assert first.uptime == timedelta(hours=4, seconds=20)


def test_a_snapshot_under_a_halt_intent_reads_as_if_no_directory_were_there(
    tmp_path: Path,
) -> None:
    previous = lived(tmp_path, orderly=True, halting=True, archived=snapshot(hours=0))

    ledger, _ = next_boot(tmp_path, previous, HELD)

    first = resolved(ledger)
    assert first.reason is Reason.SCHEDULED_HALT
    assert first.route is None


def test_a_shutdown_record_whose_copy_failed_ends_at_the_record_not_the_snapshot(
    tmp_path: Path,
) -> None:
    previous = lived(tmp_path, orderly=True, archived=snapshot(hours=0))

    ledger, _ = next_boot(tmp_path, previous, LOST)

    first = resolved(ledger)
    assert first.reason is Reason.MAINS_OFF_AFTER_SHUTDOWN
    assert first.ended is not None
    assert first.ended.source is Source.SHUTDOWN
    assert first.ended.at == STARTED + timedelta(hours=1)
    assert first.ended.exact
    assert first.uptime == timedelta(hours=1, seconds=20)
    assert first.evidence is not None
    assert not first.evidence.archive


def test_a_shutdown_record_with_no_time_never_ends_at_the_snapshot(tmp_path: Path) -> None:
    previous = lived(tmp_path, archived=snapshot())
    previous.synced = False
    recorder.shut(ledger_file(tmp_path), previous)

    ledger, _ = next_boot(tmp_path, previous, HELD)

    first = resolved(ledger)
    assert first.reason is Reason.ORDERLY
    assert first.ended is None


def test_a_halt_intent_a_later_tick_of_its_boot_outlives_is_withdrawn(tmp_path: Path) -> None:
    host = lived(tmp_path, halting=True)

    withdrawn = recorder.stood(intent_file(tmp_path), host)
    ledger, _ = next_boot(tmp_path, host, HELD)

    assert withdrawn
    assert not intent_file(tmp_path).exists()
    assert resolved(ledger).intent is None
    assert resolved(ledger).reason is Reason.CRASH_OR_RESET


def test_a_tick_that_stays_up_leaves_another_boots_intent_for_the_recorder(
    tmp_path: Path,
) -> None:
    previous = lived(tmp_path, orderly=True, halting=True, archived=ended(Route.HALT))

    withdrawn = recorder.stood(intent_file(tmp_path), FakeHost(SECOND))
    ledger, _ = next_boot(tmp_path, previous, HELD)

    assert not withdrawn
    assert resolved(ledger).reason is Reason.SCHEDULED_HALT


def test_a_halt_intent_is_attached_to_the_boot_it_names_and_never_to_the_next(
    tmp_path: Path,
) -> None:
    previous = lived(tmp_path, orderly=True, halting=True, archived=ended(Route.HALT))
    next_boot(tmp_path, previous, HELD)

    ledger, row = next_boot(tmp_path, FakeHost(SECOND), HELD, THIRD)

    assert row.intent is None
    second = ledger.find(SECOND)
    assert second is not None
    assert second.intent is None


def test_a_halt_intent_the_ledger_holds_for_the_running_boot_is_withdrawn(
    tmp_path: Path,
) -> None:
    host = lived(tmp_path)
    found = read(ledger_file(tmp_path))
    row = found.find(FIRST)
    assert row is not None
    planned = recorder.intended(intent_file(tmp_path), host, datetime(2026, 10, 10, 6, 30))
    write(ledger_file(tmp_path), found.put(recorder.revised(row, intent=planned.intent)))

    again = recorder.opened(
        ledger_file(tmp_path), tmp_path / "journal", host, intent_file(tmp_path)
    )

    assert again.intent is None


@pytest.mark.parametrize(
    "content",
    [b"not json", b'{"boot": "nope"}', b"x" * 2048],
    ids=["garbled", "short", "long"],
)
def test_an_unreadable_halt_intent_is_ignored_and_the_boot_still_opens(
    tmp_path: Path, content: bytes
) -> None:
    previous = lived(tmp_path, orderly=True, archived=ended(Route.HALT))
    intent_file(tmp_path).parent.mkdir(parents=True)
    intent_file(tmp_path).write_bytes(content)

    ledger, row = next_boot(tmp_path, previous, HELD)

    assert row.boot == SECOND
    assert resolved(ledger).intent is None


def test_a_halt_intent_behind_a_link_is_refused(tmp_path: Path) -> None:
    host = lived(tmp_path)
    target = tmp_path / "elsewhere.json"
    recorder.intended(target, host, datetime(2026, 10, 10, 6, 30))
    intent_file(tmp_path).parent.mkdir(parents=True)
    intent_file(tmp_path).symlink_to(target)

    with pytest.raises(LedgerError):
        intent.read(intent_file(tmp_path))


def test_a_halt_intent_is_written_group_readable_and_names_its_boot(tmp_path: Path) -> None:
    host = lived(tmp_path, halting=True)

    found = intent.read(intent_file(tmp_path))

    assert found is not None
    assert found.boot == FIRST
    assert found.intent.wakes == datetime(2026, 10, 10, 6, 30).astimezone(UTC)
    assert stat.S_IMODE(intent_file(tmp_path).stat().st_mode) == intent.FILE_MODE
    assert not recorder.stood(intent_file(tmp_path), FakeHost(SECOND))
    assert recorder.stood(intent_file(tmp_path), host)


def test_a_halt_intent_the_route_contradicts_is_not_a_scheduled_halt(tmp_path: Path) -> None:
    previous = lived(tmp_path, orderly=True, halting=True, archived=ended(Route.POWER_KEY))

    ledger, _ = next_boot(tmp_path, previous, LOST)

    assert resolved(ledger).reason is Reason.MAINS_OFF_AFTER_SHUTDOWN


def test_a_pruned_predecessor_keeps_its_reason_and_loses_its_logs(tmp_path: Path) -> None:
    previous = lived(tmp_path, orderly=True, archived=ended(Route.REBOOT))
    ledger, _ = next_boot(tmp_path, previous, HELD)
    first = resolved(ledger)
    assert logs(first, tmp_path / "journal") == Boot(FIRST, tmp_path / "journal" / FIRST)

    shutil.rmtree(tmp_path / "journal" / FIRST)
    later, _ = next_boot(tmp_path, FakeHost(SECOND), HELD, boot=THIRD)

    assert resolved(later).reason is Reason.ORDERLY
    assert logs(resolved(later), tmp_path / "journal") is None


def test_a_predecessor_pruned_before_it_was_resolved_is_unexplained(tmp_path: Path) -> None:
    previous = lived(tmp_path, archived=ended(Route.REBOOT))
    shutil.rmtree(tmp_path / "journal" / FIRST)

    ledger, _ = next_boot(tmp_path, previous, Clock())

    assert resolved(ledger).reason is Reason.UNEXPLAINED
    assert previous.read == []


def test_a_resolved_row_is_never_recomputed(tmp_path: Path) -> None:
    previous = lived(tmp_path, orderly=True, archived=ended(Route.REBOOT))
    next_boot(tmp_path, previous, HELD)
    before = resolved(read(ledger_file(tmp_path)))
    archive(tmp_path, SECOND)
    third = FakeHost(THIRD, evidence=LOST, tails={FIRST: ended(Route.HALT)})

    recorder.opened(ledger_file(tmp_path), tmp_path / "journal", third, intent_file(tmp_path))

    ledger = read(ledger_file(tmp_path))
    assert resolved(ledger) == before
    assert third.read == [SECOND]
    assert resolved(ledger, SECOND).reason is Reason.POWER_LOSS


def test_only_the_last_row_is_resolved_with_this_boots_clock(tmp_path: Path) -> None:
    write(
        ledger_file(tmp_path),
        Ledger(rows=(Row(boot=FIRST), Row(boot=SECOND, predecessor=FIRST))),
    )

    ledger, _ = next_boot(tmp_path, FakeHost(SECOND), LOST, boot=THIRD)

    assert resolved(ledger, FIRST).reason is Reason.UNEXPLAINED
    assert resolved(ledger, SECOND).reason is Reason.POWER_LOSS


def test_opening_the_running_boot_again_changes_nothing(tmp_path: Path) -> None:
    host = FakeHost(FIRST, evidence=HELD)
    first = recorder.opened(
        ledger_file(tmp_path), tmp_path / "journal", host, intent_file(tmp_path)
    )

    again = recorder.opened(
        ledger_file(tmp_path), tmp_path / "journal", host, intent_file(tmp_path)
    )

    assert again == first
    assert len(read(ledger_file(tmp_path)).rows) == 1


def test_a_shutdown_on_an_unsynchronised_clock_records_no_time(tmp_path: Path) -> None:
    host = lived(tmp_path)
    host.synced = False

    row = recorder.shut(ledger_file(tmp_path), host)

    assert row.shutdown is not None
    assert row.shutdown.at is None
    assert row.shutdown.uptime == host.up


def test_a_shutdown_with_no_open_row_opens_one(tmp_path: Path) -> None:
    host = FakeHost(FIRST)

    row = recorder.shut(ledger_file(tmp_path), host)

    assert row.shutdown is not None
    assert row.started == STARTED - host.up


def test_the_shutdown_record_is_marked_archived_afterwards(tmp_path: Path) -> None:
    host = lived(tmp_path, orderly=True)

    row = recorder.archived(ledger_file(tmp_path), host, False)

    assert row is not None
    assert row.shutdown is not None
    assert row.shutdown.archived is False


def test_an_archive_without_a_shutdown_record_is_not_written(tmp_path: Path) -> None:
    host = lived(tmp_path)
    before = ledger_file(tmp_path).read_bytes()

    assert recorder.archived(ledger_file(tmp_path), host, True) is None
    assert ledger_file(tmp_path).read_bytes() == before


def test_the_ledger_keeps_the_last_64_boots(tmp_path: Path) -> None:
    rows = tuple(Row(boot=f"{index:032x}") for index in range(KEPT_BOOTS))
    write(ledger_file(tmp_path), Ledger(rows=rows))

    next_boot(tmp_path, FakeHost(rows[-1].boot), HELD, boot=THIRD)

    ledger = read(ledger_file(tmp_path))
    assert len(ledger.rows) == KEPT_BOOTS
    assert ledger.find(rows[0].boot) is None
    assert ledger.rows[-1].boot == THIRD


def test_a_predecessor_trimmed_from_the_ledger_is_unexplained(tmp_path: Path) -> None:
    ledger = Ledger(rows=(Row(boot=SECOND, predecessor=FIRST),))

    assert ledger.cause(ledger.rows[0]) is Reason.UNEXPLAINED


def test_the_ledger_is_written_staged_and_readable_by_the_group_only(tmp_path: Path) -> None:
    file = ledger_file(tmp_path)

    write(file, Ledger(rows=(Row(boot=FIRST),)))

    assert stat.S_IMODE(file.stat().st_mode) == FILE_MODE
    assert not file.with_name(f"{file.name}.new").exists()
    assert read(file).rows == (Row(boot=FIRST),)


def test_a_missing_ledger_is_empty(tmp_path: Path) -> None:
    assert read(ledger_file(tmp_path)) == Ledger()


def test_the_ledger_lives_beside_the_journal_archive() -> None:
    assert path(Profile.DEVELOPMENT) == layout(Profile.DEVELOPMENT).journal / "boot-ledger.json"


@pytest.mark.parametrize(
    "document",
    [
        {"rows": [{"boot": FIRST, "secret": "hunter2"}]},
        {"rows": [{"boot": FIRST, "reason": "first_boot", "note": "hunter2"}]},
        {"rows": [{"boot": FIRST, "reason": "orderly"}], "extra": "hunter2"},
        {"rows": [{"boot": FIRST}, {"boot": FIRST}]},
    ],
)
def test_a_ledger_outside_the_schema_is_refused_without_its_contents(
    tmp_path: Path, document: object
) -> None:
    file = ledger_file(tmp_path)
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(LedgerError, match="was refused") as caught:
        read(file)

    assert "hunter2" not in str(caught.value)


def test_a_ledger_that_is_not_json_is_refused(tmp_path: Path) -> None:
    file = ledger_file(tmp_path)
    file.parent.mkdir(parents=True)
    file.write_text("{", encoding="utf-8")

    with pytest.raises(LedgerError, match="is not JSON"):
        read(file)


@pytest.mark.parametrize("content", [b"", b"{", b"\xff\xfe", b'{"rows": [{"boot": "not-a-boot"}]}'])
def test_an_unreadable_ledger_is_set_aside_and_a_new_one_started(
    tmp_path: Path, content: bytes
) -> None:
    file = ledger_file(tmp_path)
    file.parent.mkdir(parents=True)
    file.write_bytes(content)

    row = recorder.opened(file, tmp_path / "journal", FakeHost(SECOND), intent_file(tmp_path))

    aside = sorted(file.parent.glob("boot-ledger.json.unreadable-*"))
    assert [each.read_bytes() for each in aside] == [content]
    assert read(file).rows == (row,)


def test_a_shutdown_on_an_unreadable_ledger_is_still_recorded(tmp_path: Path) -> None:
    file = ledger_file(tmp_path)
    file.parent.mkdir(parents=True)
    file.write_text("{", encoding="utf-8")

    row = recorder.shut(file, FakeHost(FIRST))

    assert row.shutdown is not None
    assert read(file).rows == (row,)
    assert len(list(file.parent.glob("boot-ledger.json.unreadable-*"))) == 1


def test_a_ledger_set_aside_twice_at_the_same_time_overwrites_neither(tmp_path: Path) -> None:
    file = ledger_file(tmp_path)
    file.parent.mkdir(parents=True)
    for content in ("{", "["):
        file.write_text(content, encoding="utf-8")
        recorder.opened(file, tmp_path / "journal", FakeHost(FIRST), intent_file(tmp_path))

    aside = file.parent.glob("boot-ledger.json.unreadable-*")
    assert sorted(each.read_text(encoding="utf-8") for each in aside) == ["[", "{"]


def test_a_ledger_that_cannot_be_opened_is_left_where_it_is(tmp_path: Path) -> None:
    file = ledger_file(tmp_path)
    file.mkdir(parents=True)

    with pytest.raises(LedgerError, match="could not be read"):
        recorder.opened(file, tmp_path / "journal", FakeHost(FIRST), intent_file(tmp_path))

    assert list(file.parent.glob("boot-ledger.json.unreadable-*")) == []
    assert file.is_dir()


def test_a_ledger_write_is_synced_before_and_after_the_rename(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    synced: list[Path] = []
    monkeypatch.setattr(ledger_module, "fsync", synced.append, raising=False)
    file = ledger_file(tmp_path)

    write(file, Ledger(rows=(Row(boot=FIRST),)))

    assert synced == [file.with_name(f"{file.name}.new"), file.parent]


def test_a_resolved_row_without_its_evidence_is_refused() -> None:
    with pytest.raises(ValueError, match="evidence"):
        Row(boot=FIRST, reason=Reason.ORDERLY)


def test_the_tail_takes_the_end_and_uptime_from_the_last_record() -> None:
    lines = [
        line(
            MESSAGE="Power key pressed short.",
            MESSAGE_ID=POWER_KEY,
            __REALTIME_TIMESTAMP=1,
            __MONOTONIC_TIMESTAMP=1,
        ),
        line(
            MESSAGE="The system will power off now!",
            MESSAGE_ID=SHUTDOWN,
            __REALTIME_TIMESTAMP=1_760_000_000_000_000,
            __MONOTONIC_TIMESTAMP=3_600_000_000,
        ),
    ]

    found = tail(lines)

    assert found == Tail(
        datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=1_760_000_000),
        timedelta(hours=1),
        Route.POWER_KEY,
    )


@pytest.mark.parametrize(
    ("message", "route"),
    [
        ("The system will halt now!", Route.HALT),
        ("The system will reboot now!", Route.REBOOT),
        ("The system will power off now!", Route.POWEROFF),
    ],
)
def test_the_route_is_read_from_loginds_shutdown_line(message: str, route: Route) -> None:
    lines = [
        line(MESSAGE=message, MESSAGE_ID=SHUTDOWN, __REALTIME_TIMESTAMP=5, __MONOTONIC_TIMESTAMP=5)
    ]

    found = tail(lines)

    assert found is not None
    assert found.route is route


def test_a_tail_without_a_route_marker_has_no_route() -> None:
    found = tail([line(MESSAGE="hello", __REALTIME_TIMESTAMP=5, __MONOTONIC_TIMESTAMP=5)])

    assert found is not None
    assert found.route is None


def test_an_empty_tail_is_no_tail() -> None:
    assert tail([]) is None


def test_a_tail_that_is_not_json_is_refused() -> None:
    with pytest.raises(JournalError):
        tail([b"not json"])


def test_the_epoch_rtc_line_and_the_anchor_say_the_mains_were_off() -> None:
    anchor = datetime(2026, 10, 9, 10, 31, 28, tzinfo=UTC)
    micros = int(anchor.timestamp()) * 1_000_000
    lines = [
        line(
            MESSAGE="rpi-rtc soc:rpi_rtc: setting system clock to 1970-01-01T00:00:13 UTC (13)",
            __REALTIME_TIMESTAMP=13_000_000,
        ),
        line(
            MESSAGE="System time advanced to timestamp on /var/lib/systemd/timesync/clock: x",
            __REALTIME_TIMESTAMP=micros,
        ),
    ]

    assert clock(lines) == Clock(rtc=Rtc.LOST, anchor=anchor)


def test_a_correct_rtc_line_says_the_rail_held() -> None:
    lines = [
        line(
            MESSAGE="rpi-rtc soc:rpi_rtc: setting system clock to "
            "2026-10-22T13:00:08 UTC (1792674008)",
            __REALTIME_TIMESTAMP=1,
        )
    ]

    assert clock(lines) == Clock(rtc=Rtc.HELD)


def test_no_rtc_line_is_no_clock_evidence() -> None:
    assert clock([line(MESSAGE="Linux version 6.12", __REALTIME_TIMESTAMP=1)]) == Clock()


def test_the_pi_reads_the_timesync_flag_when_timedatectl_fails_at_shutdown(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def refused(command: tuple[str, ...], **_: object) -> None:
        raise subprocess.CalledProcessError(1, command)

    flag = tmp_path / "synchronized"
    flag.touch()
    monkeypatch.setattr(system_clock, "TIMESYNC", flag)
    monkeypatch.setattr(subprocess, "run", refused)

    assert Pi(Profile.PRODUCTION).synchronised() is True


def test_the_pi_adapter_raises_on_the_development_profile() -> None:
    pi = Pi(Profile.DEVELOPMENT)

    for ask in (pi.booted, pi.now, pi.uptime, pi.synchronised, pi.clock):
        with pytest.raises(CapabilityError):
            ask()
    with pytest.raises(CapabilityError):
        pi.tail(Boot(FIRST, Path("nowhere")))


def test_every_write_path_raises_on_the_development_profile() -> None:
    with pytest.raises(CapabilityError):
        recorder.boot(Profile.DEVELOPMENT)
    with pytest.raises(CapabilityError):
        recorder.shutdown(Profile.DEVELOPMENT)
    with pytest.raises(CapabilityError):
        recorder.archive(Profile.DEVELOPMENT, True)
    with pytest.raises(CapabilityError):
        recorder.halting(Profile.DEVELOPMENT, datetime(2026, 10, 10, 6, 30))
    with pytest.raises(CapabilityError):
        recorder.staying(Profile.DEVELOPMENT)


@pytest.mark.parametrize(
    "failure",
    [LedgerError("unreadable"), CapabilityError("absent"), PermissionError("read-only")],
)
def test_a_ledger_write_that_fails_is_logged_and_returns_nothing(failure: Exception) -> None:
    def write() -> Row:
        raise failure

    assert recorder.recorded(write) is None


def test_a_ledger_write_that_succeeds_returns_its_row(tmp_path: Path) -> None:
    host = FakeHost(FIRST)

    row = recorder.recorded(lambda: recorder.shut(ledger_file(tmp_path), host))

    assert row is not None
    assert row.shutdown is not None
