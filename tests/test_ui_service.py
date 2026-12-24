import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Self

import aiomqtt
import pytest
from structlog.testing import capture_logs

from home_platform.addons import known
from home_platform.bus.settings import BrokerSettings
from home_platform.config_file import ChannelName
from home_platform.notify.__main__ import run as run_notifier
from home_platform.notify.settings import NotifierSettings, TelegramSettings
from home_platform.profile import Profile
from home_platform.ui.__main__ import run as run_ui
from home_platform.ui.notifications import Notifications
from home_platform.ui.power import Power

REFUSED = "Not authorized"
STATUS = "home/system/platform-ui/status"
NO_POWER = Power(Path("sleep-schedule.json"), Path("config.toml"))
NO_RULES = Notifications(Path("notification-rules.json"))
BROKER = BrokerSettings(
    identifier="platform-ui", connect_timeout_seconds=0.1, reconnect_min_seconds=0.01
)
TELEGRAM = TelegramSettings(bot_token="not-a-token", chat_id=1)
NOTIFIER = NotifierSettings(channels=(ChannelName.TELEGRAM,), telegram=TELEGRAM)


class FlakyBroker:
    def __init__(self, failures: int) -> None:
        self.attempts = 0
        self.published: list[str] = []
        self._failures = failures

    def __call__(self, **_: object) -> Self:
        return self

    async def __aenter__(self) -> Self:
        self.attempts += 1
        if self.attempts <= self._failures:
            raise aiomqtt.MqttCodeError(135, REFUSED)
        return self

    async def __aexit__(self, *_: object) -> bool:
        return False

    async def subscribe(self, *_: object, **__: object) -> None: ...

    async def publish(self, topic: str, **_: object) -> None:
        self.published.append(topic)

    @property
    def messages(self) -> AsyncIterator[aiomqtt.Message]:
        return self

    def __aiter__(self) -> Self:
        return self

    async def __anext__(self) -> aiomqtt.Message:
        await asyncio.sleep(3600)
        raise StopAsyncIteration


class Serving:
    def __init__(self, seconds: float = 0.0) -> None:
        self.calls = 0
        self._seconds = seconds

    async def __call__(self, _: object, __: object, closing: Callable[[], Awaitable[None]]) -> None:
        self.calls += 1
        await asyncio.sleep(self._seconds)
        await closing()


def arrange(
    monkeypatch: pytest.MonkeyPatch, failures: int, seconds: float = 0.0
) -> tuple[FlakyBroker, Serving]:
    broker = FlakyBroker(failures)
    serving = Serving(seconds)
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", broker)
    monkeypatch.setattr("home_platform.ui.__main__.serve", serving)
    return broker, serving


async def test_a_broker_that_refuses_the_ui_still_leaves_the_page_served(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, serving = arrange(monkeypatch, failures=1000)
    with capture_logs() as logs:
        code = await run_ui(Profile.DEVELOPMENT, BROKER, NO_POWER, NO_RULES, known())
    assert code == 0
    assert serving.calls == 1
    [entry] = [line for line in logs if line["event"] == "the bus could not be reached"]
    assert entry["log_level"] == "warning"
    error = entry["error"]
    assert isinstance(error, str)
    assert "refused this account" in error
    assert "[code:135]" in error


async def test_the_ui_announces_itself_once_the_broker_finally_accepts_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broker, _ = arrange(monkeypatch, failures=2, seconds=0.2)
    assert await run_ui(Profile.DEVELOPMENT, BROKER, NO_POWER, NO_RULES, known()) == 0
    assert broker.attempts > 2
    assert STATUS in broker.published


async def test_a_broker_that_refuses_the_notifier_is_still_fatal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", FlakyBroker(1000))
    with capture_logs() as logs:
        code = await run_notifier(BROKER, NOTIFIER)
    assert code == 1
    [entry] = [line for line in logs if line["event"] == "the bus could not be reached"]
    assert entry["log_level"] == "error"
    error = entry["error"]
    assert isinstance(error, str)
    assert "refused this account" in error
