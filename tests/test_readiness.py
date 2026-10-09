import asyncio
import platform
import socket
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn
from starlette.applications import Starlette

from briefing_agent.__main__ import answered
from briefing_agent.adapters.telegram import TelegramClient
from home_platform.readiness import VARIABLE, address, ready
from home_platform.ui.server import Server

POSIX_ONLY = pytest.mark.skipif(platform.system() == "Windows", reason="AF_UNIX datagrams")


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


@POSIX_ONLY
def test_ready_sends_exactly_the_readiness_datagram(listener: socket.socket) -> None:
    assert ready() is True
    assert listener.recv(64) == b"READY=1"


@POSIX_ONLY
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

    assert complaint == "getMe: HTTP 401"


async def test_an_unreachable_telegram_is_named_by_the_error_type_only() -> None:
    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to https://telegram.test/bottoken/getMe")

    assert await answered(client(unreachable)) == "ConnectError"
