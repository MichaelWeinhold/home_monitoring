import asyncio
import os
import socket
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn
from starlette.applications import Starlette
from structlog.testing import capture_logs

from briefing_agent.__main__ import answered
from briefing_agent.adapters.telegram import TelegramClient
from home_platform.readiness import (
    VARIABLE,
    WATCHDOG,
    WATCHDOG_PID,
    Keepalive,
    Unanswered,
    address,
    alive,
    ready,
    watchdog,
)
from home_platform.ui.server import Server


@pytest.fixture
def listener(monkeypatch: pytest.MonkeyPatch) -> Iterator[socket.socket]:
    with tempfile.TemporaryDirectory() as directory:
        path = str(Path(directory) / "notify")
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as receiver:
            receiver.bind(path)
            receiver.settimeout(1)
            monkeypatch.setenv(VARIABLE, path)
            yield receiver


def test_without_a_notify_socket_nothing_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(VARIABLE, raising=False)

    assert ready() is False


def test_an_abstract_socket_name_is_addressed_with_a_leading_nul() -> None:
    assert address("@/org/freedesktop/systemd1/notify") == "\0/org/freedesktop/systemd1/notify"
    assert address("/run/systemd/notify") == "/run/systemd/notify"


def test_ready_sends_exactly_the_readiness_datagram(listener: socket.socket) -> None:
    assert ready() is True
    assert listener.recv(64) == b"READY=1"


def test_a_socket_with_no_listener_is_logged_and_not_raised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with tempfile.TemporaryDirectory() as directory:
        monkeypatch.setenv(VARIABLE, str(Path(directory) / "gone"))
        with capture_logs() as logs:
            signalled = [ready(), alive()]

    assert signalled == [False, False]
    assert [(entry["log_level"], entry["state"]) for entry in logs] == [
        ("warning", "READY=1"),
        ("warning", "WATCHDOG=1"),
    ]


async def test_the_ui_is_ready_once_it_listens_and_not_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    listening: list[bool] = []
    server = Server(uvicorn.Config(Starlette(), host="127.0.0.1", port=0, log_config=None))

    def signalled() -> bool:
        listening.append(bool(server.servers))
        return True

    monkeypatch.setattr("home_platform.ui.server.ready", signalled)
    serving = asyncio.create_task(server.serve())
    async with asyncio.timeout(5):
        while not server.started:
            await asyncio.sleep(0.01)
    server.should_exit = True
    await serving

    assert listening == [True]


def client(handler: Callable[[httpx.Request], httpx.Response]) -> TelegramClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return TelegramClient("token", client=http, api_base="https://telegram.test")


async def test_the_agent_counts_telegram_as_answering_only_on_an_ok_get_me() -> None:
    def ok(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/bottoken/getMe"
        return httpx.Response(200, json={"ok": True, "result": {"id": 1}})

    assert await answered(client(ok)) is None


async def test_a_rejected_token_is_named_and_the_token_is_not() -> None:
    def rejected(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"ok": False, "description": "Unauthorized"})

    complaint = await answered(client(rejected))

    assert complaint == Unanswered("getMe: HTTP 401", lasting=True)


async def test_an_unreachable_telegram_is_named_by_the_error_type_only() -> None:
    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to https://telegram.test/bottoken/getMe")

    assert await answered(client(unreachable)) == Unanswered("ConnectError", lasting=False)


def test_without_a_watchdog_there_is_no_interval(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(WATCHDOG, raising=False)

    assert watchdog() is None


@pytest.mark.parametrize("value", ["0", "", "soon", "-5"])
def test_a_watchdog_value_that_is_not_a_positive_count_is_no_interval(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(WATCHDOG, value)

    assert watchdog() is None


def test_the_interval_is_read_from_watchdog_usec_in_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(WATCHDOG, "120000000")
    monkeypatch.setenv(WATCHDOG_PID, str(os.getpid()))

    assert watchdog() == 120.0


def test_a_watchdog_meant_for_another_process_is_not_ours(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(WATCHDOG, "120000000")
    monkeypatch.setenv(WATCHDOG_PID, str(os.getpid() + 1))

    assert watchdog() is None


def test_without_a_watchdog_a_beat_sends_nothing(listener: socket.socket) -> None:
    assert Keepalive(limit=None).beat() is False


def test_a_beat_is_sent_at_most_once_per_half_interval(listener: socket.socket) -> None:
    now = [100.0]
    keepalive = Keepalive(limit=10.0, clock=lambda: now[0])

    sent = [keepalive.beat()]
    now[0] = 104.9
    sent.append(keepalive.beat())
    now[0] = 105.0
    sent.append(keepalive.beat())

    assert sent == [True, False, True]
    assert listener.recv(64) == b"WATCHDOG=1"
    assert listener.recv(64) == b"WATCHDOG=1"


async def test_the_ui_beats_from_the_server_tick() -> None:
    beats: list[bool] = []

    class Counted(Keepalive):
        def beat(self) -> bool:
            beats.append(True)
            return True

    server = Server(uvicorn.Config(Starlette(), log_config=None), Counted(limit=1.0))
    await server.on_tick(0)
    await server.on_tick(1)

    assert len(beats) == 2
