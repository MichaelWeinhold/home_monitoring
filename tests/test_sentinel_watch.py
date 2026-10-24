from datetime import UTC, datetime, timedelta, timezone

import pytest

from home_platform.bus.contracts import Severity
from home_platform.journal.records import Entry, Priority
from home_platform.sentinel.watch import (
    CAP,
    KERNEL,
    Levels,
    Watcher,
    key,
    muted,
    severity_of,
)

SEQNUM = "a468490dd4e24a368a4e1319b6c4fa25"
BOOT = "4bfd46c972254952940e0caecfefcba2"
NOON = datetime(2026, 10, 12, 12, 0, tzinfo=UTC)
LETTERS = "abcdefghijklmno"


def make_cursor(index: int) -> str:
    return f"s={SEQNUM};i={index:x};b={BOOT};m=abd638bb7;t=65d31b95b10ab;x=b03d522c5ade81f2"


def elsewhere(at: datetime) -> datetime:
    offset = at.astimezone().utcoffset() or timedelta()
    return at.astimezone(timezone(offset + timedelta(hours=3)))


def record(
    message: str = "the board browned out",
    unit: str = "",
    priority: Priority = Priority.CRITICAL,
    index: int = 1,
    at: datetime | None = None,
) -> Entry:
    return Entry(
        cursor=make_cursor(index),
        at=at or NOON,
        unit=unit,
        priority=priority,
        message=message,
    )


def test_the_level_becomes_a_range_from_the_most_severe() -> None:
    assert Levels(Priority.CRITICAL).flags() == ["-p", "0..2"]
    assert Levels(Priority.ERROR).flags() == ["-p", "0..3"]
    assert Levels(Priority.DEBUG).flags() == ["-p", "0..7"]


def test_no_unit_filter_is_asked_for_because_the_host_is_the_subject() -> None:
    assert [flag for flag in Levels(Priority.CRITICAL).flags() if flag == "-u"] == []


@pytest.mark.parametrize(
    ("priority", "expected"),
    [
        (Priority.EMERGENCY, Severity.CRITICAL),
        (Priority.CRITICAL, Severity.CRITICAL),
        (Priority.ERROR, Severity.WARNING),
        (Priority.WARNING, Severity.WARNING),
        (Priority.NOTICE, Severity.INFO),
        (Priority.DEBUG, Severity.INFO),
    ],
)
def test_journal_priority_maps_onto_bus_severity(priority: Priority, expected: Severity) -> None:
    assert severity_of(priority) == expected


def test_a_record_with_no_unit_is_the_kernel() -> None:
    assert key(record(unit=""))[0] == KERNEL
    assert key(record(unit="sshd.service"))[0] == "sshd.service"


def test_two_records_differing_only_in_numbers_are_one_fault() -> None:
    assert key(record("Killed process 1234")) == key(record("Killed process 5678"))
    assert key(record("Killed process 1234")) != key(record("Started process 1234"))


def test_the_same_denial_from_two_logins_is_one_fault() -> None:
    denial = "sudo: a password is required"

    assert key(record(denial, unit="session-8.scope")) == key(
        record(denial, unit="session-24.scope")
    )
    assert key(record(denial, unit="session-8.scope")) != key(
        record(denial, unit="briefing-agent.service")
    )


def test_a_second_login_denied_inside_the_window_is_counted_rather_than_sent() -> None:
    denial = "sudo: a password is required"
    watcher = Watcher()
    watcher.observe(record(denial, unit="session-8.scope"), NOON)

    quiet = watcher.observe(record(denial, unit="session-24.scope", index=2), NOON)

    assert quiet == []
    [again] = watcher.due(NOON + timedelta(minutes=16))
    assert again.title == "session-8.scope: sudo: a password is required — 1 more"


def test_the_delivery_path_is_not_alerted_on_below_critical() -> None:
    for unit in ("platform-sentinel.service", "platform-notifier.service"):
        assert muted(record(unit=unit, priority=Priority.ERROR))
        assert not muted(record(unit=unit, priority=Priority.CRITICAL))
    assert not muted(record(unit="briefing-agent.service", priority=Priority.ERROR))


def test_the_first_record_of_a_fault_goes_out_at_once() -> None:
    watcher = Watcher()

    [sent] = watcher.observe(record(), NOON)

    assert sent.severity is Severity.CRITICAL
    assert sent.title == "kernel: the board browned out"
    assert "the board browned out" in sent.body
    assert sent.at == NOON


def test_repeats_inside_the_window_are_counted_rather_than_sent() -> None:
    watcher = Watcher()
    watcher.observe(record(), NOON)

    quiet = [
        watcher.observe(record(index=index), NOON + timedelta(minutes=index))
        for index in range(1, 15)
    ]

    assert quiet == [[] for _ in range(14)]


def test_one_follow_up_says_how_many_there_were_when_the_window_closes() -> None:
    watcher = Watcher()
    watcher.observe(record(), NOON)
    for index in range(1, 4):
        watcher.observe(record(index=index), NOON + timedelta(minutes=index))

    [again] = watcher.due(NOON + timedelta(minutes=16))

    assert again.title == "kernel: the board browned out — 3 more"
    assert "3 more like this in the 15 minutes after the first" in again.body


def test_a_window_that_closes_with_no_repeat_says_nothing() -> None:
    watcher = Watcher()
    watcher.observe(record(), NOON)

    assert watcher.due(NOON + timedelta(minutes=16)) == []


def test_the_same_fault_after_the_window_is_a_new_first() -> None:
    watcher = Watcher()
    watcher.observe(record(), NOON)

    later = watcher.observe(record(index=2), NOON + timedelta(minutes=16))

    assert [sent.title for sent in later] == ["kernel: the board browned out"]


def test_a_storm_is_capped_and_the_rest_counted() -> None:
    watcher = Watcher()

    sent = [
        message
        for index in range(CAP + 5)
        for message in watcher.observe(record(f"fault {LETTERS[index]}", index=index), NOON)
    ]

    assert len(sent) == CAP
    assert watcher.held == 5


def test_the_held_back_count_goes_out_once_the_cap_window_passes() -> None:
    watcher = Watcher()
    for index in range(CAP + 5):
        watcher.observe(record(f"fault {LETTERS[index]}", index=index), NOON)

    [summary] = watcher.due(NOON + timedelta(minutes=11))

    assert summary.title == "5 more alerts held back"
    assert "open /logs" in summary.body
    assert watcher.held == 0


def test_nothing_is_summarised_while_the_cap_is_still_full() -> None:
    watcher = Watcher()
    for index in range(CAP + 5):
        watcher.observe(record(f"fault {LETTERS[index]}", index=index), NOON)

    assert watcher.due(NOON + timedelta(minutes=1)) == []
    assert watcher.held == 5


def test_a_muted_record_does_not_open_a_window_either() -> None:
    watcher = Watcher()

    watcher.observe(record(unit="platform-notifier.service", priority=Priority.ERROR), NOON)

    assert watcher.open == {}


def test_the_body_time_is_local_whatever_zone_the_record_arrives_in() -> None:
    at = elsewhere(NOON)

    [sent] = Watcher().observe(record(at=at), at)

    assert f"critical · {at.astimezone():%H:%M:%S}" in sent.body
    assert f"critical · {at:%H:%M:%S}" not in sent.body
