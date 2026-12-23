import asyncio
import re
import tempfile
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route
from starlette.testclient import TestClient

from home_platform.audit import FILENAME, Audit
from home_platform.boots.ledger import (
    Clock,
    End,
    Evidence,
    Ledger,
    Reason,
    Row,
    Rtc,
    Shutdown,
    Source,
    write,
)
from home_platform.bus.contracts import Notification, ServiceState, SystemStatus, service_status
from home_platform.bus.memory import MemoryBus
from home_platform.capabilities import CapabilityError
from home_platform.host import Usage
from home_platform.journal.markers import Kind
from home_platform.journal.records import UNITS as JOURNAL_UNITS
from home_platform.journal.records import Entry, JournalError, Priority, cursor
from home_platform.metrics.store import INTERVAL, Readings, Sample, Store
from home_platform.notify.rules import FILENAME as RULES
from home_platform.presence import offline_will
from home_platform.profile import Profile
from home_platform.registry import UNITS
from home_platform.systemd import Observed, parse
from home_platform.ui.api.common import event
from home_platform.ui.app import (
    HUES,
    STATIC,
    ago,
    build_app,
    gauge_grid,
    hue,
    since,
    status_strip,
)
from home_platform.ui.boots import Boots
from home_platform.ui.control import Controller
from home_platform.ui.history import Past
from home_platform.ui.identity import HEADER, privileged
from home_platform.ui.journal import PAGE, SEARCH, Filter, Include, Order
from home_platform.ui.monitor import Monitor, Sources, duration
from home_platform.ui.notifications import Notifications
from home_platform.ui.parts import Parts
from home_platform.ui.power import Power
from home_platform.ui.server import HOST, PORT, server_config
from home_platform.ui.status import StatusBoard

EXAMPLE_CONFIG = Path(__file__).resolve().parents[1] / "config.example.toml"
NO_SCHEDULE = Path(__file__).resolve().parent / "no-such-directory" / "sleep-schedule.json"
AT = datetime(2026, 10, 1, 7, 30, tzinfo=UTC)
LOCAL_AT = AT.astimezone()
LATER_TODAY = LOCAL_AT.replace(hour=23, minute=59)
IN_TWO_DAYS = LATER_TODAY + timedelta(days=2)


def status(state: ServiceState = ServiceState.ONLINE, detail: str = "") -> SystemStatus:
    return SystemStatus(state=state, detail=detail, at=AT)


BOOT = "4bfd46c972254952940e0caecfefcba2"
NEXT_BOOT = "9c1e0d4f6a7b48c2b3d5e6f708192a3b"


def make_cursor(index: int, boot: str = BOOT) -> str:
    return f"s=a468490dd4e24a368a4e1319b6c4fa25;i={index:x};b={boot};m=1;t=2;x=3"


def log_entry(
    index: int,
    message: str = "",
    priority: Priority = Priority.INFO,
    boot: str = BOOT,
    kind: Kind | None = None,
) -> Entry:
    return Entry(
        cursor=make_cursor(index, boot),
        at=AT,
        unit="platform-ui.service",
        priority=priority,
        message=message or f"message {index}",
        kind=kind,
    )


def boot_starts(text: str) -> list[str]:
    return re.findall(r'data-cursor="([^"]+)"[^>]*data-boot-start', text)


class FakeJournal:
    def __init__(
        self,
        newest: Sequence[Entry] = (),
        older: Sequence[Entry] = (),
        batches: Sequence[list[Entry]] = (),
        missing: bool = False,
        archived: int = 0,
    ) -> None:
        self._newest = list(newest)
        self._archived = archived
        self._older = list(older)
        self._batches = list(batches)
        self._missing = missing
        self.befores: list[str] = []
        self.afters: list[str | None] = []
        self.filters: list[Filter] = []

    def _require(self) -> None:
        if self._missing:
            raise CapabilityError("systemd needs the Raspberry Pi")

    async def newest(self, chosen: Filter) -> list[Entry]:
        self._require()
        self.filters.append(chosen)
        return self._newest

    async def older(self, before: str, chosen: Filter) -> list[Entry]:
        self._require()
        self.befores.append(cursor(before))
        self.filters.append(chosen)
        return self._older

    def follow(self, after: str | None, chosen: Filter) -> AsyncGenerator[list[Entry], None]:
        self._require()
        self.afters.append(after)
        self.filters.append(chosen)
        return self._follow()

    async def _follow(self) -> AsyncGenerator[list[Entry], None]:
        for batch in self._batches:
            yield batch

    def archived(self) -> int:
        self._require()
        return self._archived


class FakeUnits:
    def __init__(self, observed: dict[str, Observed] | None = None) -> None:
        self._observed = observed

    async def observe(self) -> dict[str, Observed]:
        if self._observed is None:
            raise CapabilityError("systemd needs the Raspberry Pi")
        return self._observed

    async def act(self, unit: str, verb: str) -> tuple[int, str]:
        raise CapabilityError("systemd needs the Raspberry Pi")


class Unheard:
    async def notify(self, notification: Notification) -> None:
        return None


def controller(units: FakeUnits) -> Controller:
    return Controller(units, Audit(Path(tempfile.mkdtemp()) / FILENAME), Unheard())


def unwritten() -> Power:
    return Power(NO_SCHEDULE, EXAMPLE_CONFIG)


def settings() -> Notifications:
    return Notifications(Path(tempfile.mkdtemp()) / RULES)


def client(
    board: StatusBoard | None = None,
    journal: FakeJournal | None = None,
    power: Power | None = None,
    units: FakeUnits | None = None,
    monitor: Monitor | None = None,
    boots: Boots | None = None,
) -> TestClient:
    chosen = units or FakeUnits()
    return TestClient(
        build_app(
            Parts(
                board or StatusBoard(),
                journal or FakeJournal(),
                power or unwritten(),
                chosen,
                controller(chosen),
                monitor or Monitor(Profile.DEVELOPMENT),
                settings(),
                boots or Boots(Profile.DEVELOPMENT),
            )
        )
    )


async def act(request: Request, login: str) -> Response:
    return PlainTextResponse(login)


def guarded() -> TestClient:
    return TestClient(Starlette(routes=[Route("/act", privileged(act), methods=["POST"])]))


def test_the_server_binds_loopback_and_nothing_else() -> None:
    units = FakeUnits()
    config = server_config(
        build_app(
            Parts(
                StatusBoard(),
                FakeJournal(),
                unwritten(),
                units,
                controller(units),
                Monitor(Profile.DEVELOPMENT),
                settings(),
                Boots(Profile.DEVELOPMENT),
            )
        )
    )

    assert (HOST, PORT) == ("127.0.0.1", 8080)
    assert (config.host, config.port) == (HOST, PORT)
    assert config.uds is None
    assert config.fd is None


def test_the_page_renders_read_only_without_an_identity() -> None:
    response = client().get("/")

    assert response.status_code == 200
    assert "Read-only" in response.text
    assert "Signed in" not in response.text
    assert response.headers["content-security-policy"].startswith("default-src 'self'")


def test_the_page_does_not_print_the_viewer_from_the_tunnel_header() -> None:
    response = client().get("/", headers={HEADER: "michi@example.com"})

    assert "michi@example.com" not in response.text
    assert "Signed in" not in response.text
    assert "Read-only" not in response.text


@pytest.mark.parametrize(
    "login",
    ["", "michi", "michi @example.com", "@example.com", "michi@", f"{'m' * 65}@example.com"],
)
def test_a_malformed_identity_is_no_identity(login: str) -> None:
    assert "Read-only" in client().get("/", headers={HEADER: login}).text
    assert guarded().post("/act", headers={HEADER: login}).status_code == 404


def test_a_repeated_identity_header_is_no_identity() -> None:
    headers = [(HEADER, "michi@example.com"), (HEADER, "other@example.com")]

    assert guarded().post("/act", headers=headers).status_code == 404


def test_a_privileged_route_does_not_exist_without_an_identity() -> None:
    assert guarded().post("/act").status_code == 404


def test_a_privileged_route_receives_the_viewer() -> None:
    response = guarded().post("/act", headers={HEADER: "michi@example.com"})

    assert response.status_code == 200
    assert response.text == "michi@example.com"


@pytest.mark.parametrize("site", ["cross-site", "same-site", "none"])
def test_a_privileged_route_refuses_a_request_another_page_sent(site: str) -> None:
    headers = {HEADER: "michi@example.com", "sec-fetch-site": site}

    assert guarded().post("/act", headers=headers).status_code == 403


async def test_the_status_strip_lists_services_in_order() -> None:
    board = StatusBoard()
    await board.record("notifier", status())
    await board.record("briefing", status(ServiceState.DEGRADED, "slow"))

    text = client(board).get("/").text

    assert text.index("briefing") < text.index("notifier")
    assert 'data-state="degraded"' in text
    assert 'data-state="online"' in text
    assert 'datetime="2026-10-01T07:30:00+00:00"' in text


def test_the_status_strip_escapes_what_a_service_reports() -> None:
    rendered = status_strip({"notifier": status(detail="<script>alert(1)</script>")}, AT)

    assert "<script>" not in rendered
    assert "&lt;script&gt;" in rendered


def test_the_status_strip_says_when_nothing_has_reported() -> None:
    assert "No service has reported" in status_strip({}, AT)


REFUSAL = "broker at localhost:1883 refused this account: MqttCodeError: [code:135] Not authorized"


async def test_the_dashboard_says_the_states_are_stale_when_the_bus_is_unreachable() -> None:
    board = StatusBoard()
    await board.record("notifier", status())
    await board.link(REFUSAL)

    text = client(board).get("/").text

    assert "bus-unavailable" in text
    assert "these states may be stale" in text
    assert "[code:135] Not authorized" in text
    assert "notifier" in text


async def test_the_dashboard_drops_the_notice_once_the_bus_is_reached() -> None:
    board = StatusBoard()
    await board.link(REFUSAL)
    await board.link(None)

    assert "bus-unavailable" not in client(board).get("/").text


def test_the_status_strip_escapes_what_the_broker_said() -> None:
    rendered = status_strip({}, AT, "<script>alert(1)</script>")

    assert "<script>" not in rendered
    assert "&lt;script&gt;" in rendered


async def test_losing_the_bus_pushes_the_notice_down_every_change_stream() -> None:
    board = StatusBoard()
    changes = board.changes(60)

    await anext(changes)
    pending = asyncio.ensure_future(anext(changes))
    await asyncio.sleep(0)
    assert not pending.done()
    await board.link(REFUSAL)
    await asyncio.wait_for(pending, timeout=1)

    assert board.unreachable == REFUSAL


async def test_the_board_follows_the_retained_status_topics() -> None:
    bus = MemoryBus()
    board = StatusBoard()
    await board.start(bus)

    await bus.publish(service_status("notifier"), status())
    await bus.publish(service_status("notifier"), status(ServiceState.OFFLINE))

    assert {name: item.state for name, item in board.snapshot().items()} == {
        "notifier": ServiceState.OFFLINE
    }


async def test_the_board_names_a_status_by_its_topic() -> None:
    bus = MemoryBus()
    board = StatusBoard()
    await board.start(bus)

    await bus.publish(service_status("metrics"), status())

    assert list(board.snapshot()) == ["metrics"]
    assert "<strong>metrics</strong>" in status_strip(board.snapshot(), AT)


async def test_a_change_stream_starts_with_the_current_board_and_follows_it() -> None:
    board = StatusBoard()
    await board.record("notifier", status())
    changes = board.changes(60)

    first = await anext(changes)
    pending = asyncio.ensure_future(anext(changes))
    await asyncio.sleep(0)
    assert not pending.done()
    await board.record("briefing", status())
    second = await asyncio.wait_for(pending, timeout=1)

    assert list(first) == ["notifier"]
    assert list(second) == ["briefing", "notifier"]


def test_an_event_carries_every_line_of_its_data() -> None:
    assert event("status", "<p>\none</p>") == "event: status\ndata: <p>\ndata: one</p>\n\n"


@pytest.mark.parametrize(
    ("name", "marker"),
    [
        ("htmx.min.js", 'version:"2.0.4"'),
        ("sse.js", "Server Sent Events Extension"),
        ("pico.classless.min.css", "Pico CSS ✨ v2.1.1"),
    ],
)
def test_the_vendored_assets_are_the_pinned_versions(name: str, marker: str) -> None:
    assert marker in Path(STATIC / name).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "name",
    [
        "htmx.min.js",
        "sse.js",
        "pico.classless.min.css",
        "platform.css",
        "logview.js",
        "drawer.js",
        "filters.js",
    ],
)
def test_the_app_serves_its_own_assets(name: str) -> None:
    response = client().get(f"/static/{name}")

    assert response.status_code == 200
    assert response.content == (STATIC / name).read_bytes()


@pytest.mark.parametrize("path", ["/", "/logs", "/monitor", "/config"])
def test_every_asset_a_page_links_is_versioned_by_its_content(path: str) -> None:
    html = client().get(path).text
    urls = re.findall(r'(?:href|src)="([^"]*/static/[^"]*)"', html)

    assert urls
    for url in urls:
        name, _, version = url.partition("/static/")[2].partition("?v=")
        assert version == sha256((STATIC / name).read_bytes()).hexdigest()[:12], url


def test_a_versioned_asset_is_cached_as_immutable() -> None:
    html = client().get("/").text
    url = re.findall(r'href="(/static/platform\.css[^"]*)"', html)[0]

    response = client().get(url)

    assert response.status_code == 200
    assert "immutable" in response.headers["cache-control"]


def test_an_unversioned_asset_is_revalidated() -> None:
    response = client().get("/static/platform.css")

    assert response.headers["cache-control"] == "no-cache"


async def test_closing_the_board_ends_every_change_stream() -> None:
    board = StatusBoard()
    changes = board.changes(60)
    await anext(changes)
    pending = asyncio.ensure_future(anext(changes))
    await asyncio.sleep(0)

    await board.close()

    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(pending, timeout=1)


@pytest.mark.parametrize(
    ("elapsed", "text"),
    [
        (timedelta(seconds=-5), "just now"),
        (timedelta(seconds=59), "just now"),
        (timedelta(minutes=12), "12 min ago"),
        (timedelta(minutes=59, seconds=59), "59 min ago"),
        (timedelta(hours=3, minutes=30), "3 h ago"),
        (timedelta(days=2, hours=5), "2 d ago"),
    ],
)
def test_a_status_says_how_long_ago_it_was_reported(elapsed: timedelta, text: str) -> None:
    assert ago(AT, AT + elapsed) == text


def test_a_degraded_service_shows_its_age_and_keeps_the_exact_time_in_a_tooltip() -> None:
    rendered = status_strip({"notifier": status(ServiceState.DEGRADED)}, AT + timedelta(minutes=12))

    assert ">12 min ago</time>" in rendered
    assert 'title="2026-10-01 ' in rendered


def test_an_online_service_reads_as_when_it_started_rather_than_as_an_age() -> None:
    rendered = status_strip({"notifier": status()}, LATER_TODAY)

    assert "ago" not in rendered
    assert f">since {LOCAL_AT:%H:%M}</time>" in rendered
    assert 'title="2026-10-01 ' in rendered


@pytest.mark.parametrize(
    ("now", "text"),
    [
        (LATER_TODAY, f"since {LOCAL_AT:%H:%M}"),
        (IN_TWO_DAYS, f"since {LOCAL_AT.day} {LOCAL_AT:%b} {LOCAL_AT:%H:%M}"),
    ],
)
def test_a_start_time_gains_its_date_once_it_is_not_today(now: datetime, text: str) -> None:
    assert since(AT, now) == text


def test_a_status_the_broker_reported_says_its_time_is_unknown() -> None:
    rendered = status_strip({"notifier": offline_will("notifier").payload}, AT)

    assert "time unknown" in rendered
    assert "<time" not in rendered


async def test_a_change_stream_repeats_the_board_when_nothing_changes() -> None:
    board = StatusBoard()
    await board.record("notifier", status())
    changes = board.changes(0.01)

    first = await anext(changes)
    second = await asyncio.wait_for(anext(changes), timeout=1)

    assert first == second


def test_an_event_carries_its_id_first() -> None:
    assert (
        event("log", "<li>", make_cursor(1)) == f"id: {make_cursor(1)}\nevent: log\ndata: <li>\n\n"
    )


def test_the_page_renders_the_newest_records_and_streams_from_the_last() -> None:
    journal = FakeJournal(newest=[log_entry(1), log_entry(2, "<b>bold</b>")])

    text = client(journal=journal).get("/logs").text

    assert text.index("message 1") < text.index("&lt;b&gt;bold&lt;/b&gt;")
    assert "<b>bold</b>" not in text
    assert f'sse-connect="/logs/stream?after={quote(make_cursor(2), safe="")}"' in text
    assert f'data-cursor="{make_cursor(1)}"' in text


def test_a_short_first_page_is_already_the_start_of_the_boot() -> None:
    text = client(journal=FakeJournal(newest=[log_entry(1)])).get("/logs").text

    assert 'hx-trigger="click, intersect root:#log-box" hidden>Load older</button>' in text
    assert '<small class="log-start">Start of the boot</small>' in text


def test_a_full_first_page_offers_older_records() -> None:
    journal = FakeJournal(newest=[log_entry(index) for index in range(PAGE)])

    text = client(journal=journal).get("/logs").text

    assert (
        'hx-swap="afterbegin" hx-trigger="click, intersect root:#log-box">Load older</button>'
        in text
    )
    assert '<small class="log-start" hidden>' in text


def test_an_empty_journal_streams_from_now() -> None:
    assert 'sse-connect="/logs/stream"' in client().get("/logs").text


def test_without_the_journal_the_page_says_so_and_opens_no_stream() -> None:
    text = client(journal=FakeJournal(missing=True)).get("/logs").text

    assert "The journal is not available: systemd needs the Raspberry Pi" in text
    assert "/logs/stream" not in text


def test_the_stream_sends_the_cursor_of_each_batch_as_its_id() -> None:
    journal = FakeJournal(batches=[[log_entry(1), log_entry(2)], [log_entry(3)]])

    response = client(journal=journal).get("/logs/stream")

    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-store"
    frames = response.text.split("\n\n")
    assert frames[0] == "retry: 500"
    assert frames[1].startswith(f"id: {make_cursor(2)}\nevent: log\n")
    assert "message 1" in frames[1]
    assert "message 2" in frames[1]
    assert frames[2].startswith(f"id: {make_cursor(3)}\nevent: log\n")
    assert journal.afters == [None]


def test_the_stream_resumes_from_the_last_event_id_before_the_url() -> None:
    journal = FakeJournal()

    client(journal=journal).get(
        "/logs/stream", params={"after": make_cursor(1)}, headers={"Last-Event-ID": make_cursor(7)}
    )
    client(journal=journal).get("/logs/stream", params={"after": make_cursor(1)})

    assert journal.afters == [make_cursor(7), make_cursor(1)]


@pytest.mark.parametrize("hostile", ["--reverse", f"{make_cursor(1)};x", "s=1"])
def test_a_hostile_resume_point_is_refused(hostile: str) -> None:
    journal = FakeJournal()

    by_header = client(journal=journal).get("/logs/stream", headers={"Last-Event-ID": hostile})
    by_url = client(journal=journal).get("/logs/stream", params={"after": hostile})

    assert (by_header.status_code, by_url.status_code) == (400, 400)
    assert journal.afters == []


def test_the_stream_does_not_exist_without_the_journal() -> None:
    assert client(journal=FakeJournal(missing=True)).get("/logs/stream").status_code == 404


def test_an_older_page_prepends_rows_and_replaces_the_control() -> None:
    journal = FakeJournal(older=[log_entry(index) for index in range(PAGE)])

    response = client(journal=journal).get("/logs/older", params={"before": make_cursor(500)})

    assert response.status_code == 200
    assert journal.befores == [make_cursor(500)]
    assert response.text.index("message 0") < response.text.index('id="log-more"')
    assert 'id="log-more" hx-swap-oob="true"' in response.text
    assert '<small class="log-start" hidden>' in response.text


def test_a_short_older_page_reaches_the_start_of_the_boot() -> None:
    journal = FakeJournal(older=[log_entry(1)])

    text = client(journal=journal).get("/logs/older", params={"before": make_cursor(2)}).text

    assert '<small class="log-start">Start of the boot</small>' in text


@pytest.mark.parametrize("before", ["", "garbage", f"{make_cursor(1)}\n"])
def test_an_older_page_needs_a_real_cursor(before: str) -> None:
    journal = FakeJournal()

    assert client(journal=journal).get("/logs/older", params={"before": before}).status_code == 400
    assert journal.befores == []


def test_a_journal_failure_on_an_older_page_is_a_bad_request() -> None:
    class Failing(FakeJournal):
        async def older(self, before: str, chosen: Filter) -> list[Entry]:
            raise JournalError("journalctl exited with 1")

    response = client(journal=Failing()).get("/logs/older", params={"before": make_cursor(1)})

    assert response.status_code == 400


def test_a_record_carries_its_priority_for_the_stylesheet() -> None:
    journal = FakeJournal(newest=[log_entry(1, priority=Priority.ERROR)])

    assert 'data-priority="3"' in client(journal=journal).get("/logs").text


def test_a_marker_row_carries_its_kind_and_a_plain_row_none() -> None:
    journal = FakeJournal(newest=[log_entry(1, kind=Kind.ACTION), log_entry(2)])

    text = client(journal=journal).get("/logs").text

    assert text.count("data-kind=") == 1
    assert f'data-cursor="{make_cursor(1)}" data-priority="6" data-kind="action">' in text


def test_a_fresh_page_marks_the_first_row_of_the_second_boot() -> None:
    journal = FakeJournal(
        newest=[
            log_entry(1),
            log_entry(2),
            log_entry(3, boot=NEXT_BOOT),
            log_entry(4, boot=NEXT_BOOT),
        ]
    )

    text = client(journal=journal).get("/logs").text

    assert boot_starts(text) == [make_cursor(3, NEXT_BOOT)]


def test_a_full_read_compares_its_first_row_with_the_record_read_past_it() -> None:
    read = [log_entry(0), *(log_entry(index, boot=NEXT_BOOT) for index in range(1, PAGE + 1))]

    fresh = client(journal=FakeJournal(newest=read)).get("/logs").text
    older = (
        client(journal=FakeJournal(older=read))
        .get("/logs/older", params={"before": make_cursor(900, NEXT_BOOT)})
        .text
    )

    for text in (fresh, older):
        assert f'data-cursor="{make_cursor(0)}"' not in text
        assert boot_starts(text) == [make_cursor(1, NEXT_BOOT)]
        assert '<small class="log-start" hidden>' in text


def test_an_older_page_marks_its_seam_in_newest_first_order_too() -> None:
    read = [log_entry(1), log_entry(2, boot=NEXT_BOOT), log_entry(3, boot=NEXT_BOOT)]
    journal = FakeJournal(older=read)

    text = (
        client(journal=journal)
        .get("/logs/older", params={"before": make_cursor(4, NEXT_BOOT), "order": "newest"})
        .text
    )

    assert boot_starts(text) == [make_cursor(2, NEXT_BOOT)]
    assert text.index("message 3") < text.index("message 2") < text.index("message 1")


def test_a_short_page_leaves_its_first_row_unmarked() -> None:
    journal = FakeJournal(newest=[log_entry(1, boot=NEXT_BOOT)])

    assert boot_starts(client(journal=journal).get("/logs").text) == []


def test_the_stream_marks_a_seam_against_its_resume_point_and_each_previous_batch() -> None:
    journal = FakeJournal(
        batches=[
            [log_entry(2, boot=NEXT_BOOT), log_entry(3, boot=NEXT_BOOT)],
            [log_entry(4, boot=NEXT_BOOT)],
            [log_entry(5)],
        ]
    )

    text = client(journal=journal).get("/logs/stream", params={"after": make_cursor(1)}).text

    assert boot_starts(text) == [make_cursor(2, NEXT_BOOT), make_cursor(5)]


def test_the_dashboard_carries_no_log() -> None:
    text = client(journal=FakeJournal(newest=[log_entry(1)])).get("/").text

    assert "message 1" not in text
    assert "/logs/stream" not in text
    assert "logview.js" not in text


async def test_the_dashboard_tallies_the_services_by_state() -> None:
    board = StatusBoard()
    await board.record("a", status())
    await board.record("b", status())
    await board.record("c", status(ServiceState.OFFLINE))

    text = client(board).get("/").text

    assert '<div data-state="online"><dt>Online</dt><dd>2</dd></div>' in text
    assert '<div data-state="degraded"><dt>Degraded</dt><dd>0</dd></div>' in text
    assert '<div data-state="offline"><dt>Offline</dt><dd>1</dd></div>' in text


@pytest.mark.parametrize("path", ["/", "/logs", "/monitor", "/config"])
def test_every_page_links_every_page_from_the_drawer_and_marks_its_own(path: str) -> None:
    text = client().get(path).text
    drawer = text[text.index('<dialog id="drawer"') : text.index("</dialog>")]

    assert re.findall(r'<a href="([^"]+)"', drawer) == ["/", "/logs", "/monitor", "/config"]
    assert re.findall(r'<a href="([^"]+)" aria-current="page">', drawer) == [path]
    assert "<span>Dashboard</span>" in drawer
    assert "<span>Logs</span>" in drawer
    assert "<span>Monitor</span>" in drawer
    assert "<span>Config</span>" in drawer


def test_the_burger_opens_the_drawer_from_the_left_of_the_bar() -> None:
    text = client().get("/").text
    bar = text[text.index('<header class="bar">') : text.index("</header>")]

    assert bar.index('class="burger"') < bar.index('class="brand"')
    assert 'aria-controls="drawer"' in bar
    assert "drawer.js" in text
    assert "<details" not in bar


def test_the_log_page_fills_the_window_and_scrolls_inside_its_box() -> None:
    text = client(journal=FakeJournal(newest=[log_entry(1)])).get("/logs").text

    assert '<body class="page fill">' in text
    assert '<div id="log-box" class="log-box" role="table"' in text
    assert "logview.js" in text


def test_a_log_row_has_a_cell_per_column_and_a_short_unit() -> None:
    text = (
        client(journal=FakeJournal(newest=[log_entry(1, priority=Priority.WARNING)]))
        .get("/logs")
        .text
    )

    assert text.count('role="columnheader"') == 4
    assert '<span role="cell" class="level">warning</span>' in text
    assert (
        '<span role="cell" class="unit" data-hue="1" title="platform-ui.service">platform-ui</span>'
        in text
    )


def test_a_log_row_shows_the_date_as_well_as_the_time() -> None:
    text = client(journal=FakeJournal(newest=[log_entry(1)])).get("/logs").text

    assert f">{LOCAL_AT:%Y-%m-%d %H:%M:%S}." in text


def test_a_log_row_carries_its_priority_for_the_level_colour() -> None:
    entries = [log_entry(1, priority=Priority.ERROR), log_entry(2, priority=Priority.INFO)]
    text = client(journal=FakeJournal(newest=entries)).get("/logs").text

    assert 'data-priority="3"' in text
    assert 'data-priority="6"' in text


def test_every_shipped_unit_has_its_own_stable_hue() -> None:
    hues = [hue(name) for name in JOURNAL_UNITS]

    assert hues == list(range(len(JOURNAL_UNITS)))
    assert hue("sshd.service") is None


def test_the_stylesheet_colours_every_level_and_hue() -> None:
    css = (STATIC / "platform.css").read_text(encoding="utf-8")

    assert all(f'.row[data-priority="{level}"]' in css for level in range(7))
    assert all(
        f'[data-hue="{index}"] {{ --hue: var(--hue-{index}); }}' in css for index in range(HUES)
    )


def test_the_stylesheet_is_mobile_first() -> None:
    css = (STATIC / "platform.css").read_text(encoding="utf-8")

    assert re.findall(r"@media[^{]*max-width", css) == []
    assert "@media (min-width" in css


def test_the_filter_bar_is_sized_as_a_control_not_as_a_touch_target() -> None:
    css = (STATIC / "platform.css").read_text(encoding="utf-8")
    rules = re.findall(r"([^{}]+)\{([^{}]*)\}", css)
    filter_rules = [
        body for selector, body in rules if ".filters" in selector or ".pick" in selector
    ]

    assert "--control: 36px;" in css
    assert filter_rules
    assert not [body for body in filter_rules if "--touch" in body]
    assert any("height: var(--control)" in body for body in filter_rules)


HOSTILE_FILTERS = [
    {"last": (date.today() + timedelta(days=1)).isoformat()},
    {"unit": "sshd.service"},
    {"level": "loud"},
    {"include": "both"},
    {"order": "random"},
    {"since": "2026-10-07T21:00"},
    {"first": "yesterday"},
    {"first": "2026-10-08", "last": "2026-10-07"},
    {"grep": "token"},
    {"level": ["info", "error"]},
    {"search": "x" * 65},
    {"search": "line\nbreak"},
    {"search": ["a", "b"]},
]


@pytest.mark.parametrize("params", HOSTILE_FILTERS)
def test_a_filter_outside_the_allowlist_is_a_bad_request_on_every_route(
    params: dict[str, str | list[str]],
) -> None:
    journal = FakeJournal(newest=[log_entry(1)])

    page = client(journal=journal).get("/logs", params=params)
    stream = client(journal=journal).get("/logs/stream", params=params)
    older = client(journal=journal).get("/logs/older", params={**params, "before": make_cursor(1)})

    assert (page.status_code, stream.status_code, older.status_code) == (400, 400, 400)
    assert journal.filters == []


FILTER = {"unit": "briefing-agent.service", "level": "warning", "include": "severe"}


def test_the_filter_reaches_the_journal_on_every_route() -> None:
    journal = FakeJournal(newest=[log_entry(1)], older=[log_entry(0)], batches=[[log_entry(2)]])
    expected = Filter.model_validate({**FILTER, "unit": (FILTER["unit"],)})

    client(journal=journal).get("/logs", params=FILTER)
    client(journal=journal).get("/logs/stream", params={**FILTER, "after": make_cursor(1)})
    client(journal=journal).get("/logs/older", params={**FILTER, "before": make_cursor(1)})

    assert journal.filters == [expected, expected, expected]
    assert journal.afters == [make_cursor(1)]
    assert journal.befores == [make_cursor(1)]


@pytest.mark.parametrize("order", [Order.OLDEST, Order.NEWEST])
def test_the_time_of_a_row_redirects_to_every_unit_around_it(order: Order) -> None:
    params = {"at": AT.isoformat()} | ({"order": order.value} if order is Order.NEWEST else {})

    response = client().get("/logs/around", params=params, follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == f"/logs?{Filter.around(AT, order).query()}"


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"at": "noon"},
        {"at": "2026-10-01T07:30:00"},
        {"at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat()},
        {"at": [AT.isoformat(), AT.isoformat()]},
        {"at": AT.isoformat(), "search": "token"},
    ],
)
def test_an_instant_that_is_not_an_aware_past_datetime_is_a_bad_request(
    params: dict[str, str | list[str]],
) -> None:
    response = client().get("/logs/around", params=params, follow_redirects=False)

    assert response.status_code == 400


def test_the_time_of_a_row_says_it_opens_the_moment_around_it() -> None:
    text = client(journal=FakeJournal(newest=[log_entry(1)])).get("/logs").text

    assert 'title="everything around this time"' in text


def test_a_filtered_page_streams_and_pages_inside_its_filter() -> None:
    journal = FakeJournal(newest=[log_entry(index) for index in range(PAGE)])

    text = client(journal=journal).get("/logs", params=FILTER).text
    query = "unit=briefing-agent.service&amp;level=warning&amp;include=severe"

    assert f'sse-connect="/logs/stream?{query}&amp;after=' in text
    assert f'hx-get="/logs/older?{query}"' in text
    assert f'data-query="{query}"' in text


def test_a_search_reaches_every_route_and_survives_a_reconnect() -> None:
    journal = FakeJournal(
        newest=[log_entry(index) for index in range(PAGE)],
        older=[log_entry(0)],
        batches=[[log_entry(2)]],
    )
    params = {"search": "token & co"}
    expected = Filter(search="token & co")

    text = client(journal=journal).get("/logs", params=params).text
    client(journal=journal).get("/logs/stream", params={**params, "after": make_cursor(1)})
    client(journal=journal).get("/logs/older", params={**params, "before": make_cursor(1)})

    assert journal.filters == [expected, expected, expected]
    assert 'sse-connect="/logs/stream?search=token+%26+co&amp;after=' in text
    assert 'hx-get="/logs/older?search=token+%26+co"' in text
    assert 'data-query="search=token+%26+co"' in text
    assert 'name="search" value="token &amp; co"' in text
    assert f'maxlength="{SEARCH}"' in text


def test_the_filter_bar_shows_the_active_filter() -> None:
    text = client().get("/logs", params=FILTER).text

    assert '<option value="warning" selected>warning</option>' in text
    assert 'value="briefing-agent.service" checked' in text
    assert "<summary>briefing-agent</summary>" in text
    assert '<a class="reset" href="/logs">Reset</a>' in text
    assert "filters.js" in text


def test_without_a_level_there_is_no_direction_and_nothing_is_reset() -> None:
    text = client().get("/logs").text

    assert 'name="include"' not in text
    assert "<summary>All units</summary>" in text
    assert "<summary>Today</summary>" in text
    assert 'class="reset"' not in text


def test_the_day_pickers_open_on_today() -> None:
    text = client().get("/logs").text
    today = date.today().isoformat()

    assert f'<input type="date" name="first" value="{today}" max="{today}">' in text
    assert f'<input type="date" name="last" value="{today}" max="{today}">' in text
    assert '<input type="time" name="start" value="">' in text


@pytest.mark.parametrize(
    ("params", "summary"),
    [
        ({"first": "2026-10-07", "last": "2026-10-07"}, "7 Oct"),
        ({"first": "2026-10-06", "last": "2026-10-07"}, "6 Oct \N{EN DASH} 7 Oct"),
        (
            {"first": "2026-10-06", "last": "2026-10-07", "start": "08:00"},
            "6 Oct \N{EN DASH} 7 Oct, 08:00 \N{EN DASH} 24:00",
        ),
        ({"end": "09:30"}, "Today, 00:00 \N{EN DASH} 09:30"),
    ],
)
def test_the_window_summary_names_the_days_then_the_times(
    params: dict[str, str], summary: str
) -> None:
    text = client().get("/logs", params=params).text

    assert f"<summary>{summary}</summary>" in text


@pytest.mark.parametrize(
    ("include", "title", "following", "after"),
    [
        ("exact", "Exactly this level", "and more severe", "severe"),
        ("severe", "And more severe", "and less severe", "mild"),
        ("mild", "And less severe", "exactly this level", "exact"),
    ],
)
def test_with_a_level_the_direction_is_one_button_that_cycles(
    include: str, title: str, following: str, after: str
) -> None:
    text = client().get("/logs", params={"level": "warning", "include": include}).text

    assert f'<input type="hidden" name="include" value="{include}">' in text
    assert (
        f'<a class="toggle" href="/logs?level=warning&amp;include={after}" title="{title}" '
        f'aria-label="{title}, switch to {following}">'
    ) in text
    assert text.count("<select") == 1


def test_the_cycle_keeps_every_other_filter() -> None:
    params = {**FILTER, "include": "exact", "order": "newest"}
    text = client().get("/logs", params=params).text

    assert (
        'href="/logs?unit=briefing-agent.service&amp;level=warning&amp;include=severe'
        '&amp;order=newest"'
    ) in text


@pytest.mark.parametrize(
    ("params", "title", "checked"),
    [({}, "Oldest first", ""), ({"order": "newest"}, "Newest first", " checked")],
)
def test_the_order_is_an_icon_toggle(params: dict[str, str], title: str, checked: str) -> None:
    text = client().get("/logs", params=params).text

    assert f'<label class="toggle" title="{title}">' in text
    assert (
        f'name="order" value="newest" aria-label="Newest first" data-apply="change"{checked}>'
        in text
    )
    assert text.count("<select") == 1


def test_a_level_without_a_direction_falls_back_to_exactly_that_level() -> None:
    journal = FakeJournal()

    client(journal=journal).get("/logs", params={"level": "warning"})

    assert journal.filters == [Filter(level=Priority.WARNING, include=Include.EXACT)]


def test_newest_first_puts_the_newest_row_on_top_and_older_pages_below() -> None:
    journal = FakeJournal(newest=[log_entry(index) for index in range(PAGE)])

    text = client(journal=journal).get("/logs", params={"order": "newest"}).text

    assert text.index(f'data-cursor="{make_cursor(PAGE - 1)}"') < text.index(
        f'data-cursor="{make_cursor(0)}"'
    )
    assert 'data-order="newest"' in text
    assert 'sse-swap="log" hx-swap="afterbegin"' in text
    assert text.index('id="log"') < text.index('id="log-more"')
    assert (
        'hx-swap="beforeend" hx-trigger="click, intersect root:#log-box">Load older</button>'
        in text
    )
    assert f'after={quote(make_cursor(PAGE - 1), safe="")}"' in text


def test_newest_first_streams_and_pages_rows_newest_first() -> None:
    journal = FakeJournal(
        older=[log_entry(1), log_entry(2)], batches=[[log_entry(3), log_entry(4)]]
    )

    stream = client(journal=journal).get("/logs/stream", params={"order": "newest"}).text
    older = (
        client(journal=journal)
        .get("/logs/older", params={"order": "newest", "before": make_cursor(5)})
        .text
    )

    assert stream.index("message 4") < stream.index("message 3")
    assert older.index("message 2") < older.index("message 1")
    assert 'hx-swap="beforeend"' in older


def test_the_log_page_says_how_much_history_it_holds() -> None:
    current = client(journal=FakeJournal()).get("/logs").text
    archived = client(journal=FakeJournal(archived=3)).get("/logs").text

    assert "This boot only" in current
    assert "With 3 earlier boots archived." in archived
    assert "keeps only its last four-hourly snapshot" in archived


UNIT_STATES = """Id=briefing-agent.service
LoadState=loaded
ActiveState=active
SubState=running
NRestarts=0
ExecMainStartTimestampMonotonic=400000000

Id=mosquitto.service
LoadState=not-found
ActiveState=inactive
SubState=dead

Id=platform-ui.service
LoadState=loaded
ActiveState=activating
SubState=auto-restart
NRestarts=4
ExecMainStartTimestampMonotonic=990000000

Id=journal-archive.service
LoadState=loaded
ActiveState=active
SubState=running
NRestarts=0
ExecMainStartTimestampMonotonic=990000000
"""


def test_the_dashboard_shows_systemd_and_bus_side_by_side_and_marks_the_disagreement() -> None:
    running = Observed("loaded", "active", "running", 0, timedelta(minutes=10))
    observed = parse(UNIT_STATES, 1000.0) | {"platform-ui.service": running}

    text = client(units=FakeUnits(observed)).get("/").text

    assert all(unit.name in text for unit in UNITS)
    assert "active (running)" in text
    assert "10 min" in text
    assert "declared, not installed" in text
    assert 'data-reading="off_bus" data-attention' in text
    assert "absent" in text


def test_the_dashboard_reads_a_crash_loop_with_its_restart_count() -> None:
    text = client(units=FakeUnits(parse(UNIT_STATES, 1000.0))).get("/").text

    assert "activating (auto-restart) · 4 restarts" in text
    assert "crash-looping" in text


def test_off_the_pi_the_dashboard_lists_the_registry_and_says_why_it_shows_no_state() -> None:
    text = client().get("/").text

    assert "systemd was not read" in text
    assert "systemd needs the Raspberry Pi" in text
    assert all(unit.name in text for unit in UNITS)
    assert "active (" not in text


def test_the_page_renders_the_gauges_and_streams_them() -> None:
    text = client().get("/monitor").text

    assert "<h1>Monitor</h1>" in text
    assert 'sse-connect="/monitor/stream"' in text
    assert 'data-level="unknown"' in text
    assert "CPU temperature" in text


GIB = 1 << 30
BOOT_A = "0f3c2a1b4d5e6f708192a3b4c5d6e7f8"
BOOT_B = "a3b4c5d6e7f80f3c2a1b4d5e6f708192"


def recorded(root: Path, ledger: Ledger | None = None) -> Monitor:
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    readings = Readings(
        temperature=55.0,
        memory=Usage(total=4 * GIB, free=3 * GIB),
        storage=Usage(total=58 * GIB, free=45 * GIB),
        load=0.5,
        fan=3200,
    )
    spans = [(-120, -100, BOOT_A), (-90, -60, BOOT_A), (-40, -20, BOOT_B)]
    Store(root / "metrics.db").append(
        [
            Sample(now + minute * INTERVAL, boot, readings)
            for first, last, boot in spans
            for minute in range(first, last)
        ]
    )
    if ledger is not None:
        write(root / "boot-ledger.json", ledger)
    past = Past(Profile.PRODUCTION, root / "metrics.db", root / "boot-ledger.json")
    return Monitor(Profile.PRODUCTION, Sources(storage=root / "absent"), past)


def test_the_monitor_draws_a_day_with_its_gaps_named(tmp_path: Path) -> None:
    halted = Row(
        boot=BOOT_A,
        reason=Reason.SCHEDULED_HALT,
        evidence=Evidence(archive=True, clock=Clock()),
    )
    monitor = recorded(tmp_path, Ledger(rows=(halted, Row(boot=BOOT_B, predecessor=BOOT_A))))

    response = client(monitor=monitor).get("/monitor")
    text = response.text

    assert text.count("<polyline") == 3 * 5
    assert "the sampler was not running" in text
    assert "the Pi was off — the scheduled halt" in text
    assert "recorded until" in text
    assert "the temperature, not the firmware&#39;s throttle flag" in text
    assert 'href="/monitor/temperature"' in text
    assert response.headers["content-security-policy"] == (
        "default-src 'self'; frame-ancestors 'none'"
    )


def test_the_streamed_gauges_carry_the_sparklines(tmp_path: Path) -> None:
    grid = gauge_grid(recorded(tmp_path).gauges())

    assert "<polyline" in grid
    assert "the Pi was off," in grid


def test_the_monitor_on_the_pi_with_no_rows_says_nothing_is_recorded_yet(tmp_path: Path) -> None:
    past = Past(Profile.PRODUCTION, tmp_path / "metrics.db", tmp_path / "boot-ledger.json")
    monitor = Monitor(Profile.PRODUCTION, Sources(storage=tmp_path / "absent"), past)

    text = client(monitor=monitor).get("/monitor").text

    assert text.count("no history recorded yet") == 5
    assert "<polyline" not in text


def test_the_monitor_off_the_pi_says_why_it_has_no_history() -> None:
    text = client().get("/monitor").text

    assert (
        text.count(
            "no history — the host&#39;s readings are not available on the development profile"
        )
        == 5
    )


@pytest.mark.parametrize(("days", "name"), [("7", "7 days"), ("90", "90 days")])
def test_a_range_renders_on_request_with_its_gaps_listed(
    tmp_path: Path, days: str, name: str
) -> None:
    response = client(monitor=recorded(tmp_path)).get(f"/monitor/load?days={days}")

    assert response.status_code == 200
    assert "<h1>Load</h1>" in response.text
    assert f"over the last {name}" in response.text
    assert "<td>the sampler was not running</td>" in response.text
    assert "sse-connect" not in response.text
    assert response.headers["content-security-policy"] == (
        "default-src 'self'; frame-ancestors 'none'"
    )


@pytest.mark.parametrize(
    ("path", "says"),
    [
        pytest.param("/monitor/fan", "The last 7 days", id="a range defaults to a week"),
        pytest.param(
            "/logs",
            "no boot history — the journal archive is not available on the development profile",
            id="the logs page off the pi says why it has no boots",
        ),
    ],
)
def test_a_page_with_no_parameters_says_what_it_shows(path: str, says: str) -> None:
    assert says in client().get(path).text


WINDOW_START = datetime(2026, 10, 20, 9, 0).astimezone()
SHORT = {"first": "2026-10-20", "last": "2026-10-20", "start": "09:00", "end": "09:30"}


def sampled(root: Path, minutes: range) -> Monitor:
    Store(root / "metrics.db").append(
        [
            Sample(
                WINDOW_START + minute * INTERVAL,
                BOOT_A,
                Readings(
                    temperature=40.0 + minute,
                    memory=Usage(total=4 * GIB, free=3 * GIB),
                    storage=Usage(total=58 * GIB, free=45 * GIB),
                    load=0.5,
                    fan=3200,
                ),
            )
            for minute in minutes
        ]
    )
    past = Past(Profile.PRODUCTION, root / "metrics.db", root / "boot-ledger.json")
    return Monitor(Profile.PRODUCTION, Sources(storage=root / "absent"), past)


def test_a_window_of_an_hour_or_less_shows_each_readings_range(tmp_path: Path) -> None:
    text = client(monitor=sampled(tmp_path, range(-5, 40))).get("/logs", params=SHORT).text

    assert "40.0 °C to 69.0 °C" in text
    assert "22%" in text
    assert "3200 rpm" in text
    assert 'href="/monitor/temperature?days=7"' not in text


def test_an_empty_short_window_names_its_gap(tmp_path: Path) -> None:
    monitor = sampled(tmp_path, range(-10, -5))
    Store(tmp_path / "metrics.db").append(
        [
            Sample(WINDOW_START + minute * INTERVAL, BOOT_A, Readings(None, None, None, None, None))
            for minute in range(45, 50)
        ]
    )

    text = client(monitor=monitor).get("/logs", params=SHORT).text

    assert text.count("the sampler was not running") == 5


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({}, id="the unfiltered page is the whole of today"),
        pytest.param({**SHORT, "end": "10:01"}, id="an hour and a minute"),
    ],
)
def test_a_longer_window_links_each_reading_to_its_range_view(
    tmp_path: Path, params: dict[str, str]
) -> None:
    text = client(monitor=sampled(tmp_path, range(0, 40))).get("/logs", params=params).text

    assert 'href="/monitor/temperature?days=7"' in text
    assert 'href="/monitor/fan?days=7"' in text
    assert "40.0 °C" not in text


def test_a_short_window_off_the_pi_says_why_it_has_no_readings() -> None:
    text = client().get("/logs", params=SHORT).text

    assert text.count("not available on the development profile") >= 5


@pytest.mark.parametrize("path", ["/monitor/uptime", "/monitor/fan?days=3", "/monitor/fan?days=x"])
def test_a_range_outside_the_allowlist_is_not_found(path: str) -> None:
    assert client().get(path).status_code == 404


BOOT_C = "6f708192a3b4c5d6e7f80f3c2a1b4d5e"
BOOT_D = "c5d6e7f80f3c2a1b4d5e6f708192a3b4"
FIRST_START = datetime(2026, 10, 20, 8, 0).astimezone()
FIRST_END = FIRST_START + timedelta(hours=2)
SECOND_START = FIRST_END + timedelta(hours=1, minutes=30)
SECOND_END = SECOND_START + timedelta(hours=3, seconds=20)
THIRD_START = SECOND_END + timedelta(hours=9, minutes=12)
FOURTH_START = THIRD_START + timedelta(hours=1)


def four_boots() -> Ledger:
    return Ledger(
        rows=(
            Row(
                boot=BOOT_A,
                reason=Reason.ORDERLY,
                shutdown=Shutdown(at=FIRST_END, uptime=timedelta(hours=2), archived=True),
                ended=End(at=FIRST_END, source=Source.ARCHIVE),
                uptime=timedelta(hours=2),
                evidence=Evidence(archive=True, clock=Clock(rtc=Rtc.HELD)),
            ),
            Row(
                boot=BOOT_B,
                predecessor=BOOT_A,
                started=SECOND_START,
                reason=Reason.POWER_LOSS,
                ended=End(at=SECOND_END, source=Source.ANCHOR),
                evidence=Evidence(archive=False, clock=Clock(rtc=Rtc.LOST, anchor=SECOND_END)),
            ),
            Row(
                boot=BOOT_C,
                predecessor=BOOT_B,
                started=THIRD_START,
                reason=Reason.UNEXPLAINED,
                evidence=Evidence(archive=False, clock=Clock()),
            ),
            Row(boot=BOOT_D, predecessor=BOOT_C, started=FOURTH_START),
        )
    )


@dataclass
class FakeHost:
    boot: str | CapabilityError = BOOT_D
    up: timedelta | CapabilityError = timedelta(hours=2)
    clocked: bool | CapabilityError = True

    def booted(self) -> str:
        if isinstance(self.boot, CapabilityError):
            raise self.boot
        return self.boot

    def uptime(self) -> timedelta:
        if isinstance(self.up, CapabilityError):
            raise self.up
        return self.up

    def synchronised(self) -> bool:
        if isinstance(self.clocked, CapabilityError):
            raise self.clocked
        return self.clocked


NOW = FOURTH_START + timedelta(hours=5)


def kept(
    root: Path,
    ledger: Ledger | None = None,
    archived: tuple[str, ...] = (),
    sampled: dict[str, datetime] | None = None,
    host: FakeHost | None = None,
) -> Boots:
    archive = root / "journal"
    for boot in archived:
        (archive / boot).mkdir(parents=True)
    if ledger is not None:
        write(archive / "boot-ledger.json", ledger)
    if sampled is not None:
        readings = Readings(temperature=55.0, memory=None, storage=None, load=None, fan=None)
        Store(root / "metrics.db").append(
            [
                Sample(at - minute * INTERVAL, boot, readings)
                for boot, at in sampled.items()
                for minute in range(3)
            ]
        )
    return Boots(
        Profile.PRODUCTION,
        archive,
        archive / "boot-ledger.json",
        root / "metrics.db",
        FakeHost() if host is None else host,
        lambda: NOW,
    )


def reset_then_booted(anchor: datetime | None) -> Ledger:
    return Ledger(
        rows=(
            Row(
                boot=BOOT_A,
                started=FIRST_START,
                reason=Reason.CRASH_OR_RESET if anchor is None else Reason.POWER_LOSS,
                ended=None if anchor is None else End(at=anchor, source=Source.ANCHOR),
                evidence=Evidence(
                    archive=False,
                    clock=Clock(rtc=Rtc.HELD)
                    if anchor is None
                    else Clock(rtc=Rtc.LOST, anchor=anchor),
                ),
            ),
            Row(boot=BOOT_B, predecessor=BOOT_A, started=SECOND_START),
        )
    )


def gap_shown(boots: Boots) -> str | None:
    return boots.section().rows[0].gap


def test_the_logs_page_lists_every_boot_newest_first_with_its_reason(tmp_path: Path) -> None:
    boots = kept(tmp_path, four_boots(), (BOOT_B,))

    text = client(boots=boots).get("/logs").text

    assert '<h2 id="boots-heading">Boots</h2>' in text
    assert text.index("still running") < text.index("unexplained")
    assert text.index("unexplained") < text.index("a power loss")
    assert text.index("a power loss") < text.index("an orderly shutdown or reboot")
    assert f"{SECOND_START:%Y-%m-%d %H:%M}" in text
    assert "2 h 0 min" in text


def test_a_boot_row_bounds_the_gap_it_cannot_measure_exactly(tmp_path: Path) -> None:
    boots = kept(tmp_path, four_boots(), (BOOT_B,))

    text = client(boots=boots).get("/logs").text

    assert "off for 1 h 30 min" in text
    assert (
        f"off for at most 9 h 12 min — last alive {SECOND_END:%H:%M:%S} "
        "by the clock anchor, give or take a few minutes"
    ) in text


def test_a_reset_with_no_anchor_is_bounded_by_its_last_metrics_sample(tmp_path: Path) -> None:
    boots = kept(tmp_path, reset_then_booted(None), sampled={BOOT_A: FIRST_END})

    assert gap_shown(boots) == (
        f"off for at most 1 h 30 min — last alive {FIRST_END:%H:%M:%S} "
        "by the last metrics sample, up to a quarter of an hour early"
    )


def test_an_anchor_later_than_the_last_sample_bounds_the_gap(tmp_path: Path) -> None:
    sampled = {BOOT_A: FIRST_END - timedelta(minutes=12)}
    boots = kept(tmp_path, reset_then_booted(FIRST_END), sampled=sampled)

    assert gap_shown(boots) == (
        f"off for at most 1 h 30 min — last alive {FIRST_END:%H:%M:%S} "
        "by the clock anchor, give or take a few minutes"
    )


def test_a_sample_later_than_the_anchor_bounds_the_gap(tmp_path: Path) -> None:
    anchor = FIRST_END - timedelta(minutes=10)
    boots = kept(tmp_path, reset_then_booted(anchor), sampled={BOOT_A: FIRST_END})

    assert gap_shown(boots) == (
        f"off for at most 1 h 30 min — last alive {FIRST_END:%H:%M:%S} "
        "by the last metrics sample, up to a quarter of an hour early"
    )


def test_a_boot_with_neither_bound_states_no_gap(tmp_path: Path) -> None:
    boots = kept(tmp_path, reset_then_booted(None), sampled={BOOT_B: SECOND_START})

    assert gap_shown(boots) is None


def test_an_exact_end_is_not_moved_by_a_later_sample(tmp_path: Path) -> None:
    sampled = {BOOT_A: FIRST_END + timedelta(minutes=20)}
    boots = kept(tmp_path, four_boots(), (BOOT_B,), sampled)

    assert boots.section().rows[-1].gap is None
    assert boots.section().rows[-2].gap == "off for 1 h 30 min"


def test_an_unreadable_series_keeps_the_anchor_bound(tmp_path: Path) -> None:
    boots = kept(tmp_path, reset_then_booted(FIRST_END))
    (tmp_path / "metrics.db").write_bytes(b"not a database")

    assert gap_shown(boots) == (
        f"off for at most 1 h 30 min — last alive {FIRST_END:%H:%M:%S} "
        "by the clock anchor, give or take a few minutes"
    )


def running_after(ended: End | None, archive: bool = False) -> Ledger:
    return Ledger(
        rows=(
            Row(
                boot=BOOT_A,
                started=FIRST_START,
                reason=Reason.POWER_LOSS,
                ended=ended,
                evidence=Evidence(archive=archive, clock=Clock(rtc=Rtc.LOST)),
            ),
            Row(boot=BOOT_D, predecessor=BOOT_A),
        )
    )


def test_the_running_boot_starts_at_now_minus_its_uptime_once_the_clock_is_synchronised(
    tmp_path: Path,
) -> None:
    boots = kept(tmp_path, running_after(End(at=FIRST_END, source=Source.ANCHOR)))

    running = boots.section().rows[0]

    assert running.started == NOW - timedelta(hours=2)
    assert running.uptime == "2 h 0 min"
    assert running.gap is not None
    assert running.gap.startswith(
        f"off for at most {duration(NOW - timedelta(hours=2) - FIRST_END)}"
    )
    assert running.query is not None


@pytest.mark.parametrize(
    "pi",
    [
        pytest.param(FakeHost(clocked=False), id="the clock is not synchronised yet"),
        pytest.param(
            FakeHost(clocked=CapabilityError("timedatectl failed")),
            id="the clock cannot be asked",
        ),
    ],
)
def test_the_running_boot_says_its_start_is_not_known_yet_before_the_clock_is_synchronised(
    tmp_path: Path, pi: FakeHost
) -> None:
    boots = kept(tmp_path, running_after(None), host=pi)

    text = client(boots=boots).get("/logs").text

    assert boots.section().rows[0].started is None
    assert boots.section().rows[0].uptime == "2 h 0 min"
    assert '<th scope="row">not known yet</th>' in text


@pytest.mark.parametrize(
    "pi",
    [
        pytest.param(FakeHost(boot=BOOT_C), id="the running row is not this boot"),
        pytest.param(
            FakeHost(up=CapabilityError("/proc/uptime could not be read")),
            id="the uptime cannot be read",
        ),
    ],
)
def test_the_running_boot_takes_no_start_from_a_host_it_cannot_match(
    tmp_path: Path, pi: FakeHost
) -> None:
    boots = kept(tmp_path, running_after(None), host=pi)

    running = boots.section().rows[0]

    assert running.started is None
    assert running.uptime is None


@pytest.mark.parametrize(
    ("source", "words"),
    [
        pytest.param(
            Source.ANCHOR, "by the clock anchor, give or take a few minutes", id="the anchor"
        ),
        pytest.param(
            Source.SNAPSHOT, "by the last snapshot, up to four hours early", id="the snapshot"
        ),
    ],
)
def test_a_cut_boot_reads_up_for_at_least_and_names_what_dated_its_end(
    tmp_path: Path, source: Source, words: str
) -> None:
    boots = kept(tmp_path, running_after(End(at=FIRST_END, source=source)), (BOOT_A,))

    running, cut = boots.section().rows

    bound = f"last alive {FIRST_END:%H:%M:%S} {words}"
    assert cut.uptime == f"up for at least 2 h 0 min — {bound}"
    assert running.gap is not None
    assert running.gap.startswith("off for at most ")
    assert running.gap.endswith(bound)


def test_a_later_metrics_sample_dates_a_cut_boot_s_end(tmp_path: Path) -> None:
    later = FIRST_END + timedelta(minutes=30)
    ledger = running_after(End(at=FIRST_END, source=Source.SNAPSHOT))
    boots = kept(tmp_path, ledger, (BOOT_A,), sampled={BOOT_A: later})

    cut = boots.section().rows[1]

    assert cut.uptime == (
        f"up for at least 2 h 30 min — last alive {later:%H:%M:%S} "
        "by the last metrics sample, up to a quarter of an hour early"
    )


def test_a_boot_resolved_from_a_snapshot_says_its_logs_end_there(tmp_path: Path) -> None:
    boots = kept(tmp_path, running_after(End(at=FIRST_END, source=Source.SNAPSHOT)), (BOOT_A,))

    text = client(boots=boots).get("/logs").text

    assert text.count("which end at its last snapshot") == 1
    assert boots.section().rows[1].snapshot


def test_a_boot_with_its_shutdown_archive_does_not_mention_a_snapshot(tmp_path: Path) -> None:
    ledger = running_after(End(at=FIRST_END, source=Source.ARCHIVE), archive=True)
    boots = kept(tmp_path, ledger, (BOOT_A,))

    text = client(boots=boots).get("/logs").text

    assert "snapshot" not in text.split('id="boots-heading"')[1].split("</section>")[0]
    assert boots.section().rows[1].uptime is None


def test_an_unexplained_boot_prints_the_evidence_that_was_missing(tmp_path: Path) -> None:
    boots = kept(tmp_path, four_boots(), (BOOT_B,))

    text = client(boots=boots).get("/logs").text

    assert (
        "unexplained — no shutdown record, no archive, and the clock evidence for that boot is gone"
    ) in text
    assert "a power loss" in text


def test_a_boot_row_links_to_its_own_window_and_says_when_the_logs_are_gone(
    tmp_path: Path,
) -> None:
    boots = kept(tmp_path, four_boots(), (BOOT_B,))

    text = client(boots=boots).get("/logs").text

    assert (
        f'href="/logs?first={SECOND_START:%Y-%m-%d}&amp;last={SECOND_END:%Y-%m-%d}'
        f"&amp;start={quote(f'{SECOND_START:%H:%M}', safe='')}"
        f'&amp;end={quote(f"{SECOND_END + timedelta(minutes=1):%H:%M}", safe="")}"' in text
    )
    assert f'href="/logs?first={FOURTH_START:%Y-%m-%d}&amp;start=' in text
    assert text.count("the logs are gone") == 2
    assert '<th scope="row">not known</th>' in text


def test_a_boot_row_with_no_start_or_uptime_omits_them(tmp_path: Path) -> None:
    rows = (
        Row(
            boot=BOOT_C, reason=Reason.UNEXPLAINED, evidence=Evidence(archive=False, clock=Clock())
        ),
    )
    boots = kept(tmp_path, Ledger(rows=rows))

    text = client(boots=boots).get("/logs").text

    assert '<th scope="row">not known</th>' in text
    assert '<td class="why">—</td>' in text


def test_the_logs_page_on_the_pi_with_no_ledger_says_nothing_is_recorded_yet(
    tmp_path: Path,
) -> None:
    text = client(boots=kept(tmp_path)).get("/logs").text

    assert "no boot has been recorded yet" in text


def test_the_logs_page_says_an_unreadable_ledger_is_unreadable(tmp_path: Path) -> None:
    archive = tmp_path / "journal"
    archive.mkdir()
    (archive / "boot-ledger.json").write_text("{", encoding="utf-8")

    text = (
        client(boots=Boots(Profile.PRODUCTION, archive, archive / "boot-ledger.json"))
        .get("/logs")
        .text
    )

    assert "the boot history could not be read" in text
    assert "no boot has been recorded yet" not in text
