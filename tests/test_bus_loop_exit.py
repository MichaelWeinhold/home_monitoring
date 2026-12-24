import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, MutableMapping
from contextlib import contextmanager
from pathlib import Path
from typing import Self

import aiomqtt
import pytest
from structlog.testing import capture_logs

from home_platform.addons import Addon, compose, known
from home_platform.bus.settings import BrokerSettings
from home_platform.config_file import ChannelName
from home_platform.metrics.__main__ import run as run_metrics
from home_platform.notify.__main__ import run as run_notifier
from home_platform.notify.settings import NotifierSettings, TelegramSettings
from home_platform.profile import Profile
from home_platform.readiness import Keepalive
from home_platform.registry import CORE, Control, Outbound, Unit
from home_platform.sentinel.__main__ import run as run_sentinel
from home_platform.sentinel.restarts import Restarts
from home_platform.ui.__main__ import run as run_ui
from home_platform.ui.notifications import Notifications
from home_platform.ui.power import Power

BROKER = BrokerSettings(identifier="platform-test", connect_timeout_seconds=1.0)
TELEGRAM = TelegramSettings(bot_token="not-a-token", chat_id=1)
NOTIFIER = NotifierSettings(channels=(ChannelName.TELEGRAM,), telegram=TELEGRAM)
SAMPLE = Addon("sample", (Unit("sample.service", Control.FULL, Outbound.NONE, restarts=True),))


class CrashingBroker:
    def __init__(self) -> None:
        self.published: list[str] = []

    def __call__(self, **_: object) -> Self:
        return self

    async def __aenter__(self) -> Self:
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
        await asyncio.sleep(0.05)
        raise RuntimeError("an unexpected failure inside the bus loop")


class Telegram:
    def __init__(self, _: object) -> None: ...

    @property
    def name(self) -> ChannelName:
        return ChannelName.TELEGRAM

    async def answered(self) -> str | None:
        return None

    async def close(self) -> None: ...


class Waiting:
    def __init__(self, *_: object, **__: object) -> None:
        self.keepalive = Keepalive(limit=None)

    @classmethod
    def started(cls, *_: object) -> Self:
        return cls()

    async def run(self, stop: asyncio.Event, *_: object) -> None:
        await stop.wait()


class Held:
    def __init__(self, _: Path) -> None: ...

    @contextmanager
    def held(self) -> Iterator[None]:
        yield


async def serving(_: object, stop: asyncio.Event, closing: Callable[[], Awaitable[None]]) -> None:
    await stop.wait()
    await closing()


@pytest.fixture(autouse=True)
def crashing(monkeypatch: pytest.MonkeyPatch) -> CrashingBroker:
    broker = CrashingBroker()
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", broker)
    monkeypatch.setattr("home_platform.runtime.TICK", 0.01)
    return broker


def ended(logs: list[MutableMapping[str, object]], service: str) -> None:
    assert any(line["event"] == "the bus loop ended" for line in logs)
    [line] = [line for line in logs if str(line["event"]).startswith("the bus loop ended, so")]
    assert line["log_level"] == "error"
    assert service in str(line["event"])


async def test_the_notifier_exits_when_its_bus_loop_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("home_platform.notify.__main__.TelegramChannel", Telegram)
    with capture_logs() as logs:
        assert await run_notifier(BROKER, NOTIFIER) == 1
    ended(logs, "notifier")


async def test_the_sentinel_exits_when_its_bus_loop_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("home_platform.sentinel.__main__.Sentinel", Waiting)
    with capture_logs() as logs:
        assert await run_sentinel(Profile.DEVELOPMENT, BROKER, known()) == 1
    ended(logs, "sentinel")


async def test_the_sentinel_watches_the_restarts_of_the_registry_it_is_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    watched: list[tuple[str, ...]] = []

    class Watching(Waiting):
        def __init__(self, *_: object, restarts: Restarts, **__: object) -> None:
            super().__init__()
            watched.append(restarts.watched)

    monkeypatch.setattr("home_platform.sentinel.__main__.Sentinel", Watching)

    composed = compose(("sample",), {"sample": SAMPLE})

    assert await run_sentinel(Profile.DEVELOPMENT, BROKER, composed) == 1
    assert watched == [composed.watched]
    assert "sample.service" not in CORE.watched
    assert composed.watched == (*CORE.watched, "sample.service")


async def test_metrics_exits_when_its_bus_loop_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("home_platform.metrics.__main__.Store", Held)
    monkeypatch.setattr("home_platform.metrics.__main__.Sampler", Waiting)
    monkeypatch.setattr("home_platform.metrics.__main__.Alarm", Waiting)
    with capture_logs() as logs:
        assert await run_metrics(Profile.DEVELOPMENT, BROKER) == 1
    ended(logs, "metrics")


async def test_the_ui_exits_when_its_bus_loop_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("home_platform.ui.__main__.serve", serving)
    power = Power(Path("sleep-schedule.json"), Path("config.toml"))
    notifications = Notifications(Path("notification-rules.json"))
    with capture_logs() as logs:
        assert await run_ui(Profile.DEVELOPMENT, BROKER, power, notifications, known()) == 1
    ended(logs, "ui")


def test_a_keepalive_does_not_beat_once_its_bus_loop_has_ended() -> None:
    keepalive = Keepalive(limit=1.0, holds=lambda: False)
    assert keepalive.beat() is False
    assert keepalive.last is None
