import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Self

import aiomqtt
import pytest
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.reasoncodes import ReasonCode
from structlog.testing import capture_logs

from home_platform.bus.contracts import (
    Notification,
    ServiceState,
    Severity,
    SystemStatus,
    service_status,
    telegram_notification,
)
from home_platform.bus.mqtt import OUTBOX_DEPTH, MqttBus
from home_platform.bus.settings import BrokerSettings
from home_platform.bus.topics import BusError, decode
from home_platform.presence import LOST, announce, offline_will

DROPPED = "Disconnected during message iteration"
REFUSED = "Not authorized"
SOCKET = "[Errno 61] Connection refused"
UNSENT = "the bus stopped with messages it never sent"
QUICK = BrokerSettings(
    identifier="ui",
    connect_timeout_seconds=0.1,
    reconnect_min_seconds=0.01,
    reconnect_max_seconds=0.01,
)
PATIENT = BrokerSettings(
    identifier="ui",
    connect_timeout_seconds=0.02,
    reconnect_min_seconds=0.05,
    reconnect_max_seconds=0.05,
)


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


class RefusingBroker:
    def __init__(self, error: aiomqtt.MqttError, failures: int | None = None) -> None:
        self.attempts = 0
        self._error = error
        self._failures = failures

    def __call__(self, **_: object) -> Self:
        return self

    async def __aenter__(self) -> Self:
        self.attempts += 1
        if self._failures is None or self.attempts <= self._failures:
            raise self._error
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
        await asyncio.sleep(3600)
        raise StopAsyncIteration


class SilentBroker:
    def __call__(self, **_: object) -> Self:
        return self

    async def __aenter__(self) -> Self:
        await asyncio.sleep(3600)
        return self

    async def __aexit__(self, *_: object) -> bool:
        return False


class DroppingBroker:
    def __init__(self) -> None:
        self.retained: dict[str, bytes] = {}
        self.drop = asyncio.Event()
        self.reconnected = asyncio.Event()
        self._will: aiomqtt.Will | None = None
        self._connections = 0

    def __call__(self, **options: object) -> Self:
        will = options.get("will")
        self._will = will if isinstance(will, aiomqtt.Will) else None
        return self

    async def __aenter__(self) -> Self:
        self._connections += 1
        return self

    async def __aexit__(self, *_: object) -> bool:
        return False

    async def subscribe(self, *_: object, **__: object) -> None: ...

    async def publish(self, topic: str, payload: bytes, qos: int, retain: bool) -> None:
        if retain:
            self.retained[topic] = payload

    @property
    def messages(self) -> AsyncIterator[aiomqtt.Message]:
        return self

    def __aiter__(self) -> Self:
        return self

    async def __anext__(self) -> aiomqtt.Message:
        if self._connections == 1:
            await self.drop.wait()
            will = self._will
            if will is not None and isinstance(will.payload, bytes):
                self.retained[will.topic] = will.payload
            raise aiomqtt.MqttError(DROPPED)
        self.reconnected.set()
        await asyncio.sleep(3600)
        raise StopAsyncIteration


class ReconnectingBroker:
    def __init__(self, interrupt: bool = False) -> None:
        self.sent: list[list[str]] = []
        self.drop = asyncio.Event()
        self.reconnecting = asyncio.Event()
        self.release = asyncio.Event()
        self.reconnected = asyncio.Event()
        self._interrupt = interrupt

    def __call__(self, **_: object) -> Self:
        return self

    async def __aenter__(self) -> Self:
        if self.sent:
            self.reconnecting.set()
            await self.release.wait()
        self.sent.append([])
        return self

    async def __aexit__(self, *_: object) -> bool:
        return False

    async def subscribe(self, *_: object, **__: object) -> None: ...

    async def publish(self, topic: str, payload: bytes, qos: int, retain: bool) -> None:
        if self._interrupt and len(self.sent) == 1 and not retain:
            self.drop.set()
            raise aiomqtt.MqttCodeError(4, "The client is not currently connected.")
        self.sent[-1].append(topic)

    @property
    def messages(self) -> AsyncIterator[aiomqtt.Message]:
        return self

    def __aiter__(self) -> Self:
        return self

    async def __anext__(self) -> aiomqtt.Message:
        if len(self.sent) == 1:
            await self.drop.wait()
            raise aiomqtt.MqttError(DROPPED)
        self.reconnected.set()
        await asyncio.sleep(3600)
        raise StopAsyncIteration


def alert() -> Notification:
    return Notification(
        severity=Severity.WARNING,
        title="a unit restarted",
        body="platform-metrics restarted",
        at=datetime(2026, 11, 1, 9, 0, tzinfo=UTC),
    )


def refusing(
    error: aiomqtt.MqttError, monkeypatch: pytest.MonkeyPatch, failures: int | None = None
) -> RefusingBroker:
    broker = RefusingBroker(error, failures)
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", broker)
    return broker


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


async def refused_by(error: aiomqtt.MqttError, monkeypatch: pytest.MonkeyPatch) -> str:
    refusing(error, monkeypatch)
    bus = MqttBus(QUICK)
    with pytest.raises(BusError) as raised:
        await bus.start()
    return str(raised.value)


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


async def test_a_refused_credential_is_reported_as_a_refusal_and_not_as_silence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    message = await refused_by(aiomqtt.MqttCodeError(135, REFUSED), monkeypatch)
    assert "broker at localhost:1883 refused this account" in message
    assert "[code:135]" in message
    assert "did not answer" not in message


async def test_a_refusal_paho_spells_as_a_reason_code_reads_the_same_way(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    code = ReasonCode(PacketTypes.CONNACK, REFUSED)
    message = await refused_by(aiomqtt.MqttCodeError(code), monkeypatch)
    assert "refused this account" in message
    assert REFUSED in message


async def test_a_broker_that_cannot_be_reached_is_reported_with_what_the_socket_said(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    message = await refused_by(aiomqtt.MqttError(SOCKET), monkeypatch)
    assert "broker at localhost:1883 could not be reached" in message
    assert SOCKET in message
    assert "did not answer" not in message


async def test_a_broker_that_says_nothing_at_all_is_still_reported_as_silence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", SilentBroker())
    bus = MqttBus(QUICK)
    with pytest.raises(BusError) as raised:
        await bus.start()
    assert str(raised.value) == "broker at localhost:1883 did not answer"


async def test_a_refusal_the_caller_tolerates_leaves_the_bus_retrying(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broker = refusing(aiomqtt.MqttCodeError(135, REFUSED), monkeypatch)
    bus = MqttBus(QUICK)
    complaint = await bus.connect()
    assert complaint is not None
    assert "refused this account" in complaint
    attempts = broker.attempts
    await asyncio.sleep(0.05)
    assert broker.attempts > attempts
    await bus.stop()


async def test_a_tolerated_refusal_tells_the_link_what_is_wrong_and_then_that_it_is_well(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    refusing(aiomqtt.MqttCodeError(135, REFUSED), monkeypatch, failures=1)
    reported: list[str | None] = []

    async def link(unreachable: str | None) -> None:
        reported.append(unreachable)

    bus = MqttBus(PATIENT, link=link)
    complaint = await bus.connect()
    assert complaint is not None
    await asyncio.sleep(0.15)
    await bus.stop()
    assert reported[0] is not None
    assert "refused this account" in reported[0]
    assert reported[-1] is None


async def test_a_connected_bus_tells_the_link_nothing_is_wrong(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", DisconnectingBroker(None))
    reported: list[str | None] = []

    async def link(unreachable: str | None) -> None:
        reported.append(unreachable)

    bus = MqttBus(BrokerSettings(identifier="ui"), link=link)
    await bus.start()
    await bus.stop()
    assert reported[0] is None


async def test_a_dropped_service_republishes_its_own_status_over_its_will_on_reconnect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broker = DroppingBroker()
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", broker)
    bus = MqttBus(QUICK, offline_will("metrics"))
    await bus.start()
    await announce(bus, "metrics", ServiceState.ONLINE, "sampling the host once a minute")
    broker.drop.set()
    async with asyncio.timeout(1):
        await broker.reconnected.wait()
    await bus.stop()
    status = decode(SystemStatus, broker.retained[service_status("metrics").path])
    assert status.detail != LOST
    assert status.state is ServiceState.ONLINE
    assert status.detail == "sampling the host once a minute"


async def test_what_is_published_while_disconnected_reaches_the_broker_after_the_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broker = ReconnectingBroker()
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", broker)
    bus = MqttBus(QUICK, offline_will("sentinel"))
    await bus.start()
    await announce(bus, "sentinel", ServiceState.ONLINE)
    broker.drop.set()
    async with asyncio.timeout(1):
        await broker.reconnecting.wait()
    await bus.publish(telegram_notification("sentinel"), alert())
    await bus.publish(telegram_notification("sentinel"), alert())
    broker.release.set()
    async with asyncio.timeout(1):
        await broker.reconnected.wait()
    await bus.stop()
    status = service_status("sentinel").path
    sent = telegram_notification("sentinel").path
    assert broker.sent == [[status], [status, sent, sent]]


async def test_a_publish_the_drop_interrupts_raises_nothing_and_is_sent_on_reconnect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broker = ReconnectingBroker(interrupt=True)
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", broker)
    bus = MqttBus(QUICK, offline_will("sentinel"))
    await bus.start()
    await bus.publish(telegram_notification("sentinel"), alert())
    async with asyncio.timeout(1):
        await broker.reconnecting.wait()
    broker.release.set()
    async with asyncio.timeout(1):
        await broker.reconnected.wait()
    await bus.stop()
    assert broker.sent == [[], [telegram_notification("sentinel").path]]


async def test_a_full_outbox_refuses_the_next_publish(monkeypatch: pytest.MonkeyPatch) -> None:
    broker = ReconnectingBroker()
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", broker)
    bus = MqttBus(QUICK)
    await bus.start()
    broker.drop.set()
    async with asyncio.timeout(1):
        await broker.reconnecting.wait()
    for _ in range(OUTBOX_DEPTH):
        await bus.publish(telegram_notification("sentinel"), alert())
    with pytest.raises(BusError, match="the outbox is full"):
        await bus.publish(telegram_notification("sentinel"), alert())
    with capture_logs() as logs:
        await bus.stop()
    [entry] = [
        line for line in logs if line["event"] == "the bus stopped with messages it never sent"
    ]
    assert entry["unsent"] == OUTBOX_DEPTH
    assert entry["log_level"] == "error"


async def test_a_stopped_bus_refuses_to_publish(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", ReconnectingBroker())
    bus = MqttBus(QUICK)
    await bus.start()
    await bus.stop()
    with pytest.raises(BusError, match="not started"):
        await bus.publish(telegram_notification("sentinel"), alert())
