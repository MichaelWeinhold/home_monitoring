import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route
from starlette.testclient import TestClient

from home_platform.bus.contracts import ServiceState, SystemStatus, service_status
from home_platform.bus.memory import MemoryBus
from home_platform.presence import offline_will
from home_platform.ui.app import PACKAGE, ago, build_app, event, since, status_strip
from home_platform.ui.identity import HEADER, privileged
from home_platform.ui.server import HOST, PORT, server_config
from home_platform.ui.status import StatusBoard

AT = datetime(2026, 10, 1, 7, 30, tzinfo=UTC)
LOCAL_AT = AT.astimezone()
LATER_TODAY = LOCAL_AT.replace(hour=23, minute=59)
IN_TWO_DAYS = LATER_TODAY + timedelta(days=2)
STATIC = PACKAGE / "static"


def status(
    service: str, state: ServiceState = ServiceState.ONLINE, detail: str = ""
) -> SystemStatus:
    return SystemStatus(service=service, state=state, detail=detail, at=AT)


def client(board: StatusBoard | None = None) -> TestClient:
    return TestClient(build_app(board or StatusBoard()))


async def act(request: Request, login: str) -> Response:
    return PlainTextResponse(login)


def guarded() -> TestClient:
    return TestClient(Starlette(routes=[Route("/act", privileged(act), methods=["POST"])]))


def test_the_server_binds_loopback_and_nothing_else() -> None:
    config = server_config(build_app(StatusBoard()))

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


def test_the_page_names_the_viewer_from_the_tunnel_header() -> None:
    response = client().get("/", headers={HEADER: "michi@example.com"})

    assert "Signed in as <strong>michi@example.com</strong>" in response.text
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


async def test_the_status_strip_lists_services_in_order() -> None:
    board = StatusBoard()
    await board.record("notifier", status("notifier"))
    await board.record("briefing", status("briefing", ServiceState.DEGRADED, "slow"))

    text = client(board).get("/").text

    assert text.index("briefing") < text.index("notifier")
    assert 'data-state="degraded"' in text
    assert 'data-state="online"' in text
    assert 'datetime="2026-10-01T07:30:00+00:00"' in text


def test_the_status_strip_escapes_what_a_service_reports() -> None:
    rendered = status_strip([status("notifier", detail="<script>alert(1)</script>")], AT)

    assert "<script>" not in rendered
    assert "&lt;script&gt;" in rendered


def test_the_status_strip_says_when_nothing_has_reported() -> None:
    assert "No service has reported" in status_strip([], AT)


async def test_the_board_follows_the_retained_status_topics() -> None:
    bus = MemoryBus()
    board = StatusBoard()
    await board.start(bus)

    await bus.publish(service_status("notifier"), status("notifier"))
    await bus.publish(service_status("notifier"), status("notifier", ServiceState.OFFLINE))

    assert [(item.service, item.state) for item in board.snapshot()] == [
        ("notifier", ServiceState.OFFLINE)
    ]


async def test_a_change_stream_starts_with_the_current_board_and_follows_it() -> None:
    board = StatusBoard()
    await board.record("notifier", status("notifier"))
    changes = board.changes(60)

    first = await anext(changes)
    pending = asyncio.ensure_future(anext(changes))
    await asyncio.sleep(0)
    assert not pending.done()
    await board.record("briefing", status("briefing"))
    second = await asyncio.wait_for(pending, timeout=1)

    assert [item.service for item in first] == ["notifier"]
    assert [item.service for item in second] == ["briefing", "notifier"]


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
    "name", ["htmx.min.js", "sse.js", "pico.classless.min.css", "platform.css"]
)
def test_the_app_serves_its_own_assets(name: str) -> None:
    response = client().get(f"/static/{name}")

    assert response.status_code == 200
    assert response.content == (STATIC / name).read_bytes()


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
    rendered = status_strip([status("notifier", ServiceState.DEGRADED)], AT + timedelta(minutes=12))

    assert ">12 min ago</time>" in rendered
    assert 'title="2026-10-01 ' in rendered


def test_an_online_service_reads_as_when_it_started_rather_than_as_an_age() -> None:
    rendered = status_strip([status("notifier")], LATER_TODAY)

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
    rendered = status_strip([offline_will("notifier").payload], AT)

    assert "time unknown" in rendered
    assert "<time" not in rendered


async def test_a_change_stream_repeats_the_board_when_nothing_changes() -> None:
    board = StatusBoard()
    await board.record("notifier", status("notifier"))
    changes = board.changes(0.01)

    first = await anext(changes)
    second = await asyncio.wait_for(anext(changes), timeout=1)

    assert first == second
