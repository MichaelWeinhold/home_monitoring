from collections.abc import AsyncIterator
from typing import Self

import aiomqtt
import pytest
from structlog.testing import capture_logs

from home_platform.bus.mqtt import MqttBus
from home_platform.bus.settings import BrokerSettings

DROPPED = "Disconnected during message iteration"


class DisconnectingBroker:
    def __init__(self, cause: BaseException | None) -> None:
        self._cause = cause

    def __call__(self, **_: object) -> Self:
        return self

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> bool:
        return False

    async def subscribe(self, *_: object, **__: object) -> None: ...

    @property
    def messages(self) -> AsyncIterator[aiomqtt.Message]:
        return self

    def __aiter__(self) -> Self:
        return self

    async def __anext__(self) -> aiomqtt.Message:
        raise aiomqtt.MqttError(DROPPED) from self._cause


async def disconnect_once(cause: BaseException | None, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", DisconnectingBroker(cause))
    bus = MqttBus(BrokerSettings(identifier="ui"))
    with capture_logs() as logs:
        await bus.start()
        await bus.stop()
    [entry] = [line for line in logs if line["event"] == "bus disconnected"]
    error = entry["error"]
    assert isinstance(error, str)
    return error


async def test_a_disconnect_logs_the_reason_chained_behind_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cause = aiomqtt.MqttCodeError(7, "Unexpected disconnection")
    error = await disconnect_once(cause, monkeypatch)
    assert DROPPED in error
    assert "[code:7]" in error
    assert "MqttCodeError" in error


async def test_a_disconnect_with_nothing_behind_it_logs_only_itself(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    error = await disconnect_once(None, monkeypatch)
    assert error == f"MqttError: {DROPPED}"
