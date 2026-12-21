import asyncio
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Self

import aiomqtt
import httpx
import pytest
from structlog.testing import capture_logs

from home_platform.bus.settings import BrokerSettings
from home_platform.config_file import ChannelName
from home_platform.notify import __main__ as notifier
from home_platform.notify.settings import SERVICE, NotifierSettings, TelegramSettings
from home_platform.notify.telegram import TelegramChannel
from home_platform.readiness import Keepalive

TOKEN = "123456:secret-token-value"
QUICK = BrokerSettings(identifier=SERVICE, connect_timeout_seconds=0.05, reconnect_min_seconds=0.01)
TELEGRAM = TelegramSettings(bot_token=TOKEN, chat_id=1, timeout_seconds=0.5)
SETTINGS = NotifierSettings(channels=(ChannelName.TELEGRAM,), telegram=TELEGRAM)
UNIT = Path(__file__).parents[1] / "deploy" / "systemd" / "platform-notifier.service"


class IdleBroker:
    def __call__(self, **_: object) -> Self:
        return self

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> bool:
        return False

    async def subscribe(self, *_: object, **__: object) -> None: ...

    async def publish(self, *_: object, **__: object) -> None: ...

    @property
    def messages(self) -> AsyncIterator[aiomqtt.Message]:
        return self

    def __aiter__(self) -> Self:
        return self

    async def __anext__(self) -> aiomqtt.Message:
        await asyncio.sleep(3600)
        raise StopAsyncIteration


class Telegram:
    def __init__(self, failures: int | None) -> None:
        self.failures = failures
        self.probes = 0

    def __call__(self, _: TelegramSettings) -> TelegramChannel:
        def handler(request: httpx.Request) -> httpx.Response:
            self.probes += 1
            if self.failures is None or self.probes <= self.failures:
                raise httpx.ConnectError(f"no route to {request.url}")
            return httpx.Response(200, json={"ok": True, "result": {"id": 1}})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return TelegramChannel(TELEGRAM, client)


class Started:
    def __init__(self) -> None:
        self.ready = 0
        self.watched = 0

    def readied(self) -> bool:
        self.ready += 1
        return True

    async def watching(self, *_: object) -> bool:
        self.watched += 1
        return True


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> Started:
    started = Started()
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", IdleBroker())
    monkeypatch.setattr("home_platform.notify.__main__.WINDOW", 0.2)
    monkeypatch.setattr("home_platform.notify.__main__.PAUSE", 0.01)
    monkeypatch.setattr("home_platform.notify.__main__.ready", started.readied)
    monkeypatch.setattr("home_platform.notify.__main__.watched", started.watching)
    return started


async def test_the_notifier_becomes_ready_once_get_me_answers_after_two_failures(
    monkeypatch: pytest.MonkeyPatch, quick: Started
) -> None:
    telegram = Telegram(failures=2)
    monkeypatch.setattr("home_platform.notify.__main__.TelegramChannel", telegram)

    with capture_logs() as logs:
        assert await notifier.run(QUICK, SETTINGS) == 0

    assert telegram.probes == 3
    assert quick.ready == 1
    assert quick.watched == 1
    assert not [line for line in logs if line["log_level"] == "error"]


async def test_a_telegram_that_never_answers_ends_the_start_with_one_error(
    monkeypatch: pytest.MonkeyPatch, quick: Started
) -> None:
    telegram = Telegram(failures=None)
    monkeypatch.setattr("home_platform.notify.__main__.TelegramChannel", telegram)

    with capture_logs() as logs:
        assert await notifier.run(QUICK, SETTINGS) == 1

    errors = [line for line in logs if line["log_level"] == "error"]
    assert len(errors) == 1
    assert errors[0]["error"] == "telegram: ConnectError"
    assert telegram.probes > 1
    assert quick.ready == 0
    assert TOKEN not in repr(logs)


async def test_a_refused_token_is_not_asked_again(
    monkeypatch: pytest.MonkeyPatch, quick: Started
) -> None:
    probes: list[httpx.Request] = []

    def refused(request: httpx.Request) -> httpx.Response:
        probes.append(request)
        return httpx.Response(401, json={"ok": False})

    def build(_: TelegramSettings) -> TelegramChannel:
        return TelegramChannel(TELEGRAM, httpx.AsyncClient(transport=httpx.MockTransport(refused)))

    monkeypatch.setattr("home_platform.notify.__main__.TelegramChannel", build)

    assert await notifier.run(QUICK, SETTINGS) == 1
    assert len(probes) == 1
    assert quick.ready == 0


async def test_a_stop_while_asking_ends_the_start_cleanly() -> None:
    stop = asyncio.Event()
    stop.set()
    telegram = Telegram(failures=None)(TELEGRAM)

    assert await notifier.answering(telegram, stop, Keepalive(limit=None)) is None


async def test_the_watchdog_is_fed_while_asking(monkeypatch: pytest.MonkeyPatch) -> None:
    beats: list[str] = []

    def notify(state: str) -> bool:
        beats.append(state)
        return True

    monkeypatch.setattr("home_platform.readiness.notify", notify)
    telegram = Telegram(failures=None)(TELEGRAM)
    keepalive = Keepalive(limit=0.0001)

    unanswered = await notifier.answering(telegram, asyncio.Event(), keepalive)

    assert unanswered is not None
    assert "WATCHDOG=1" in beats


def test_the_start_window_ends_inside_the_units_start_timeout() -> None:
    match = re.search(r"^TimeoutStartSec=(\d+)$", UNIT.read_text(), re.MULTILINE)
    assert match is not None
    probe = TelegramSettings(bot_token=TOKEN, chat_id=1).timeout_seconds
    assert notifier.WINDOW + probe < int(match.group(1))
