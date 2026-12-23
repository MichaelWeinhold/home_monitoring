import asyncio
import json
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import parse_qs

import pytest
from pydantic import ValidationError

from home_platform.capabilities import CapabilityError
from home_platform.journal import follow
from home_platform.journal.follow import BACKLOG, BATCH, arguments, drain
from home_platform.journal.markers import KINDS, Kind, Marker
from home_platform.journal.records import (
    MESSAGE_LIMIT,
    UNITS,
    Entry,
    JournalError,
    Priority,
    cursor,
    entry,
)
from home_platform.profile import Profile
from home_platform.ui.journal import Around, Filter, Include, Journalctl, Order, matches

DEPLOY = Path(__file__).resolve().parents[1] / "deploy" / "systemd"
SEQNUM = "a468490dd4e24a368a4e1319b6c4fa25"
BOOT = "4bfd46c972254952940e0caecfefcba2"


def make_cursor(index: int) -> str:
    return f"s={SEQNUM};i={index:x};b={BOOT};m=abd638bb7;t=65d31b95b10ab;x=b03d522c5ade81f2"


def record(index: int, **fields: object) -> dict[str, object]:
    return {
        "__CURSOR": make_cursor(index),
        "__REALTIME_TIMESTAMP": "1791270004123456",
        "__MONOTONIC_TIMESTAMP": "46131100599",
        "__SEQNUM": str(index),
        "__SEQNUM_ID": SEQNUM,
        "_BOOT_ID": BOOT,
        "_SYSTEMD_UNIT": "platform-ui.service",
        "PRIORITY": "6",
        "MESSAGE": f"message {index}",
        **fields,
    }


def line(index: int, **fields: object) -> bytes:
    return json.dumps(record(index, **fields)).encode()


def item(index: int) -> Entry:
    return entry(line(index))


def test_a_record_is_projected_to_the_five_fields() -> None:
    projected = entry(line(1))

    assert projected == Entry(
        cursor=make_cursor(1),
        at=datetime(2026, 10, 6, 7, 0, 4, 123456, tzinfo=UTC),
        unit="platform-ui.service",
        priority=Priority.INFO,
        message="message 1",
    )


def test_systemd_reporting_on_a_unit_is_attributed_to_that_unit() -> None:
    projected = entry(line(1, _SYSTEMD_UNIT="init.scope", UNIT="briefing-agent.service"))

    assert projected.unit == "briefing-agent.service"


def test_systemd_reporting_on_a_unit_is_a_lifecycle_marker() -> None:
    projected = entry(line(1, _SYSTEMD_UNIT="init.scope", UNIT="briefing-agent.service"))

    assert projected.kind is Kind.LIFECYCLE


def logged(event: object) -> str:
    return json.dumps({"event": event, "level": "info", "timestamp": "2026-10-27T00:00:00Z"})


@pytest.mark.parametrize(
    ("marker", "kind"),
    [
        (Marker.UNIT_CONTROL, Kind.ACTION),
        (Marker.NOTIFICATION_RULES_SAVED, Kind.ACTION),
        (Marker.JOURNAL_FAULT, Kind.ALERT),
        (Marker.CARD_FILLING, Kind.ALERT),
        (Marker.HALTING, Kind.POWER),
        (Marker.BOOT_REASONED, Kind.POWER),
    ],
)
def test_a_logged_marker_carries_its_kind(marker: Marker, kind: Kind) -> None:
    assert entry(line(1, MESSAGE=logged(marker.value))).kind is kind


def test_every_marker_has_a_kind() -> None:
    assert set(KINDS) == set(Marker)


@pytest.mark.parametrize(
    "message",
    [
        "Started platform-ui.service.",
        logged("staying up"),
        logged(["unit control"]),
        json.dumps({"level": "info"}),
        json.dumps(["unit control"]),
        json.dumps("unit control"),
    ],
)
def test_anything_but_a_marker_is_a_plain_line(message: str) -> None:
    assert entry(line(1, MESSAGE=message)).kind is None


def test_a_unit_logging_for_itself_is_not_a_lifecycle_marker() -> None:
    projected = entry(line(1, UNIT="platform-ui.service", MESSAGE=logged(Marker.UNIT_CONTROL)))

    assert projected.kind is Kind.ACTION


def test_an_entry_names_its_boot_from_the_cursor() -> None:
    assert item(1).boot == BOOT


def test_every_marker_is_spelled_only_in_the_markers_module() -> None:
    source = Path(__file__).resolve().parents[1] / "src"
    spelled = {
        str(path.relative_to(source))
        for path in source.rglob("*.py")
        if path.name != "markers.py"
        for marker in Marker
        if f'"{marker.value}"' in path.read_text(encoding="utf-8")
    }

    assert spelled == set()


def test_a_message_that_is_not_utf8_arrives_as_bytes_and_is_kept() -> None:
    projected = entry(line(1, MESSAGE=[104, 105, 0xFF]))

    assert projected.message == "hi\ufffd"


def test_a_message_is_cut_at_the_limit() -> None:
    assert len(entry(line(1, MESSAGE="x" * (MESSAGE_LIMIT * 2))).message) == MESSAGE_LIMIT


@pytest.mark.parametrize("value", [None, "", "9", "warning", 3])
def test_a_priority_outside_syslog_reads_as_info(value: object) -> None:
    assert entry(line(1, PRIORITY=value)).priority is Priority.INFO


def test_a_syslog_priority_is_kept() -> None:
    assert entry(line(1, PRIORITY="3")).priority is Priority.ERROR


@pytest.mark.parametrize(
    "raw",
    [
        b"not json",
        b"[]",
        json.dumps({k: v for k, v in record(1).items() if k != "__CURSOR"}).encode(),
        json.dumps({k: v for k, v in record(1).items() if k != "__REALTIME_TIMESTAMP"}).encode(),
        line(1, __CURSOR="s=1;i=2"),
    ],
)
def test_a_malformed_record_is_refused(raw: bytes) -> None:
    with pytest.raises(JournalError):
        entry(raw)


def test_a_real_cursor_passes_the_allowlist() -> None:
    real = make_cursor(0x1AF1)

    assert cursor(real) == real


@pytest.mark.parametrize(
    "value",
    [
        "",
        "garbage",
        "--output=export",
        make_cursor(1) + "\nid: forged",
        make_cursor(1) + "\r",
        make_cursor(1) + ";$(reboot)",
        make_cursor(1).upper(),
        make_cursor(1).replace(";", "; "),
        f"s={SEQNUM};i={'1' * 17};b={BOOT};m=1;t=1;x=1",
    ],
)
def test_anything_else_is_not_a_cursor(value: str) -> None:
    with pytest.raises(JournalError):
        cursor(value)


def test_the_correlation_set_is_every_platform_service() -> None:
    assert set(UNITS) == {path.name for path in DEPLOY.glob("*.service")}


def test_journalctl_is_asked_for_this_boot_and_the_platform_units_only() -> None:
    argv = arguments(Filter(), "--follow")

    assert argv[0] == "journalctl"
    assert "--boot" in argv
    assert "--output=json" in argv
    assert "--output-fields=MESSAGE,PRIORITY,UNIT,_SYSTEMD_UNIT" in argv
    assert [flag for flag in argv if flag.startswith("_SYSTEMD_UNIT=")] == [
        f"_SYSTEMD_UNIT={unit}" for unit in UNITS
    ]
    assert "-u" not in argv
    assert argv[-1] == "--follow"


async def test_without_systemd_the_journal_raises_instead_of_reading_empty() -> None:
    development = Journalctl(Profile.DEVELOPMENT)

    with pytest.raises(CapabilityError):
        await development.newest(Filter())
    with pytest.raises(CapabilityError):
        await development.older(make_cursor(1), Filter())
    with pytest.raises(CapabilityError):
        development.follow(None, Filter())


def test_a_hostile_resume_point_is_refused_before_anything_starts() -> None:
    with pytest.raises(JournalError):
        Journalctl(Profile.PRODUCTION).follow("--reverse", Filter())


async def queued(*items: Entry | None) -> asyncio.Queue[Entry | None]:
    queue: asyncio.Queue[Entry | None] = asyncio.Queue()
    for each in items:
        await queue.put(each)
    return queue


async def test_a_backlog_drains_in_batches_and_ends_with_the_stream() -> None:
    queue = await queued(*(item(index) for index in range(BATCH * 2 + 50)), None)

    sizes = [len(batch) async for batch in drain(queue)]

    assert sizes == [BATCH, BATCH, 50]


async def test_a_quiet_stream_sends_a_record_once_the_window_closes() -> None:
    queue = await queued(item(1))
    batches = drain(queue, window=0.01)

    first = await asyncio.wait_for(anext(batches), timeout=1)
    await queue.put(None)

    assert [each.cursor for each in first] == [make_cursor(1)]
    with pytest.raises(StopAsyncIteration):
        await anext(batches)


async def test_records_arriving_within_the_window_share_one_batch() -> None:
    queue = await queued(item(1))
    batches = drain(queue, window=0.5)
    pending = asyncio.ensure_future(anext(batches))
    await asyncio.sleep(0.05)
    await queue.put(item(2))
    await queue.put(None)

    first = await asyncio.wait_for(pending, timeout=1)

    assert [each.message for each in first] == ["message 1", "message 2"]


async def test_a_reader_leaving_with_a_full_backlog_still_stops_journalctl(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(
        monkeypatch, tmp_path, [line(index) for index in range(BACKLOG + BATCH * 2)], hang=True
    )
    batches = Journalctl(Profile.PRODUCTION).follow(None, Filter())

    first = await asyncio.wait_for(anext(batches), timeout=10)
    await asyncio.sleep(0.2)
    loop = asyncio.get_running_loop()
    started = loop.time()
    await asyncio.wait_for(batches.aclose(), timeout=5)

    assert len(first) == BATCH
    assert loop.time() - started < 1


def fake_journalctl(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, lines: list[bytes], hang: bool
) -> None:
    source = tmp_path / "journal.jsonl"
    source.write_bytes(b"\n".join(lines) + b"\n")
    script = (
        "import sys, time\n"
        f"sys.stdout.buffer.write(open({str(source)!r}, 'rb').read())\n"
        "sys.stdout.flush()\n"
        f"time.sleep(60 if {hang} else 0)\n"
    )

    def fake(chosen: Filter, *extra: str, files: tuple[str, ...] = ()) -> list[str]:
        return [sys.executable, "-c", script]

    monkeypatch.setattr(follow, "arguments", fake)


async def test_the_newest_page_is_returned_oldest_first(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [line(3), line(2), line(1)], hang=False)

    page = await Journalctl(Profile.PRODUCTION, lambda: BOOT).newest(Filter())

    assert [each.message for each in page] == ["message 1", "message 2", "message 3"]


async def test_following_stops_journalctl_when_the_reader_leaves(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_journalctl(monkeypatch, tmp_path, [line(1), line(2)], hang=True)
    batches = Journalctl(Profile.PRODUCTION).follow(make_cursor(0), Filter())

    received = [each.message for each in await asyncio.wait_for(anext(batches), timeout=10)]
    while len(received) < 2:
        received += [each.message for each in await asyncio.wait_for(anext(batches), timeout=10)]
    await asyncio.wait_for(batches.aclose(), timeout=5)

    assert received == ["message 1", "message 2"]


async def test_a_search_reaches_journalctl_for_the_page_the_paging_and_the_tail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spawned: list[list[str]] = []

    def recording(chosen: Filter, *extra: str, files: tuple[str, ...] = ()) -> list[str]:
        spawned.append(arguments(chosen, *extra, files=files))
        return [sys.executable, "-c", ""]

    monkeypatch.setattr(follow, "arguments", recording)
    journal = Journalctl(Profile.PRODUCTION, lambda: BOOT)
    chosen = Filter(search="token expired")

    await journal.newest(chosen)
    await journal.older(make_cursor(1), chosen)
    async for _ in journal.follow(None, chosen):
        pass

    assert len(spawned) == 3
    assert all(r"--grep=token\ expired" in argv for argv in spawned)
    assert all("--case-sensitive=false" in argv for argv in spawned)


def test_a_search_is_matched_as_literal_text_and_ignoring_case() -> None:
    flags = Filter(search="mqtt (retry .*)").flags()

    assert flags[-2:] == [r"--grep=mqtt\ \(retry\ \.\*\)", "--case-sensitive=false"]


def test_an_empty_search_is_no_search() -> None:
    chosen = Filter.model_validate({"search": ""})

    assert chosen.search is None
    assert not [flag for flag in chosen.flags() if flag.startswith("--grep")]


@pytest.mark.parametrize(
    "search",
    ["x" * 65, "line\nbreak", "tab\there", "nul\x00", "bell\x07", "del\x7f"],
)
def test_a_search_outside_the_length_or_the_characters_is_refused(search: str) -> None:
    with pytest.raises(ValidationError):
        Filter.model_validate({"search": search})


def test_a_search_may_hold_any_printable_text() -> None:
    search = "Größe: 42% [ok] {a|b} ~/x=y? \"q\" 'r' @t #u $v ^w &z *_- \\ `"

    assert Filter.model_validate({"search": search}).search == search


def window(since: datetime, until: datetime) -> list[str]:
    return [f"--since=@{int(since.timestamp())}", f"--until=@{int(until.timestamp())}"]


def local(on: date, at: time = time.min) -> datetime:
    return datetime.combine(on, at).astimezone()


def test_no_filter_asks_for_every_platform_unit_for_today_and_nothing_else() -> None:
    today = date.today()

    assert Filter().flags() == [
        *matches(UNITS),
        *window(local(today), local(today + timedelta(days=1))),
    ]


def test_a_unit_filter_narrows_journalctl_to_that_unit() -> None:
    flags = Filter(unit=("platform-ui.service",)).flags()

    assert flags[:-2] == matches(("platform-ui.service",))


def test_the_units_are_matched_as_journalctl_u_matches_them_in_four_groups() -> None:
    assert matches(("a.service", "b.service")) == [
        "_SYSTEMD_UNIT=a.service",
        "_SYSTEMD_UNIT=b.service",
        "+",
        "_SYSTEMD_CGROUP=/init.scope",
        "UNIT=a.service",
        "UNIT=b.service",
        "+",
        "_UID=0",
        "OBJECT_SYSTEMD_UNIT=a.service",
        "OBJECT_SYSTEMD_UNIT=b.service",
        "+",
        "MESSAGE_ID=fc2e22bc6ee647b6b90729ab34a250b1",
        "COREDUMP_UNIT=a.service",
        "COREDUMP_UNIT=b.service",
    ]


@pytest.mark.parametrize(
    ("level", "include", "levels"),
    [
        ("warning", "exact", "4..4"),
        ("emergency", "exact", "0..0"),
        ("info", "severe", "0..6"),
        ("error", "severe", "0..3"),
        ("emergency", "severe", "0..0"),
        ("warning", "mild", "4..7"),
        ("emergency", "mild", "0..7"),
    ],
)
def test_a_level_and_its_direction_become_a_priority_range(
    level: str, include: str, levels: str
) -> None:
    flags = Filter.model_validate({"level": level, "include": include}).flags()

    assert flags[flags.index("-p") + 1] == levels


def test_a_level_alone_means_exactly_that_level() -> None:
    assert Filter.model_validate({"level": "warning"}).levels() == (Priority.WARNING,)


def test_the_direction_cycles_exact_then_more_then_less_severe() -> None:
    chosen = Filter.model_validate({"level": "warning"})

    seen = [chosen.include]
    for _ in range(3):
        chosen = chosen.cycled()
        seen.append(chosen.include)

    assert seen == [Include.EXACT, Include.SEVERE, Include.MILD, Include.EXACT]
    assert chosen.level is Priority.WARNING


def test_a_day_range_covers_whole_days_in_the_hosts_local_time() -> None:
    chosen = Filter.model_validate({"first": "2026-10-06", "last": "2026-10-07"})

    assert chosen.flags()[-2:] == window(local(date(2026, 10, 6)), local(date(2026, 10, 8)))


def test_the_times_narrow_the_first_and_the_last_day_and_pass_as_epoch_seconds() -> None:
    chosen = Filter.model_validate(
        {"first": "2026-10-06", "last": "2026-10-07", "start": "08:00", "end": "09:30"}
    )

    assert chosen.flags()[-2:] == window(
        local(date(2026, 10, 6), time(8)), local(date(2026, 10, 7), time(9, 30))
    )


def test_without_days_the_window_is_today() -> None:
    chosen = Filter.model_validate({"start": "08:00"})

    assert (chosen.from_day, chosen.to_day) == (date.today(), date.today())
    assert chosen.since == local(date.today(), time(8))


def test_a_last_day_alone_is_a_single_day() -> None:
    chosen = Filter.model_validate({"last": "2026-10-07"})

    assert chosen.from_day == chosen.to_day == date(2026, 10, 7)


@pytest.mark.parametrize(
    "data",
    [
        {"unit": ("sshd.service",)},
        {"unit": ("platform-ui.service", "platform-ui.service")},
        {"level": "loud"},
        {"level": "6"},
        {"include": "both"},
        {"order": "random"},
        {"since": "2026-10-07T21:00"},
        {"first": "yesterday"},
        {"start": "25:00"},
        {"first": "2026-10-08", "last": "2026-10-07"},
        {"first": "2026-10-07", "last": "2026-10-07", "start": "10:00", "end": "09:00"},
        {"first": (date.today() + timedelta(days=1)).isoformat()},
        {"last": (date.today() + timedelta(days=1)).isoformat()},
        {
            "first": (date.today() + timedelta(days=1)).isoformat(),
            "last": (date.today() + timedelta(days=2)).isoformat(),
        },
        {"grep": "token"},
    ],
)
def test_anything_outside_the_allowlist_is_refused(data: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Filter.model_validate(data)


def test_a_filter_survives_its_own_query_string() -> None:
    chosen = Filter.model_validate(
        {
            "unit": ("briefing-agent.service",),
            "level": "warning",
            "include": "mild",
            "order": "newest",
            "first": "2026-10-06",
            "last": "2026-10-07",
            "start": "21:00",
            "end": "06:30",
            "search": "Größe & 50% #3",
        }
    )
    pairs = parse_qs(chosen.query())

    again = Filter.model_validate(
        {key: tuple(values) if key == "unit" else values[0] for key, values in pairs.items()}
    )

    assert again == chosen


def test_the_default_filter_has_an_empty_query() -> None:
    assert Filter().query() == ""


def test_the_window_around_an_instant_runs_two_minutes_either_side_to_whole_minutes() -> None:
    chosen = Filter.around(local(date(2026, 10, 7), time(9, 30, 15)))

    assert (chosen.since, chosen.until) == (
        local(date(2026, 10, 7), time(9, 28)),
        local(date(2026, 10, 7), time(9, 33)),
    )
    assert (chosen.unit, chosen.level, chosen.search) == ((), None, None)


def test_the_window_around_an_instant_on_the_minute_does_not_widen() -> None:
    chosen = Filter.around(local(date(2026, 10, 7), time(9, 30)))

    assert (chosen.since, chosen.until) == (
        local(date(2026, 10, 7), time(9, 28)),
        local(date(2026, 10, 7), time(9, 32)),
    )


def test_the_window_around_an_instant_keeps_the_order() -> None:
    assert Filter.around(local(date(2026, 10, 7), time(9)), Order.NEWEST).newest_first


def test_the_window_around_an_instant_crosses_into_today() -> None:
    chosen = Filter.around(local(date.today() - timedelta(days=1), time(23, 59, 10)))

    assert chosen.until == local(date.today(), time(0, 2))


def test_the_window_around_the_last_minutes_of_today_ends_at_midnight() -> None:
    chosen = Filter.around(local(date.today(), time(23, 59, 10)))

    assert chosen.since == local(date.today(), time(23, 57))
    assert chosen.until == local(date.today() + timedelta(days=1))


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"at": "noon"},
        {"at": "2026-10-07T09:30:00"},
        {"at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat()},
        {"at": "2026-10-07T09:30:00+00:00", "order": "random"},
        {"at": "2026-10-07T09:30:00+00:00", "unit": ("platform-ui.service",)},
    ],
)
def test_an_instant_that_is_not_an_aware_past_datetime_is_refused(data: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Around.model_validate(data)
