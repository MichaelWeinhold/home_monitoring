import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Final, Generic

import aiomqtt

from home_platform.bus.port import Handler
from home_platform.bus.settings import BrokerSettings
from home_platform.bus.topics import (
    BusError,
    K,
    P,
    Subscription,
    Topic,
    decode,
    encode,
    matches,
)
from home_platform.logging import describe, get_logger

QOS: Final = 1


@dataclass(frozen=True, slots=True)
class Will(Generic[P]):
    topic: Topic[P]
    payload: P


@dataclass(frozen=True, slots=True)
class Registration:
    filter: str
    deliver: Callable[[str, bytes], Awaitable[None]]


def will_message(will: Will[P]) -> aiomqtt.Will:
    return aiomqtt.Will(
        topic=will.topic.path,
        payload=encode(will.payload),
        qos=QOS,
        retain=will.topic.retain,
    )


class MqttBus:
    def __init__(self, settings: BrokerSettings, will: Will[P] | None = None) -> None:
        self._settings = settings
        self._will = None if will is None else will_message(will)
        self._registrations: list[Registration] = []
        self._client: aiomqtt.Client | None = None
        self._connected = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._log = get_logger("home_platform.bus")

    async def start(self) -> None:
        if self._task is not None:
            raise BusError("bus is already started")
        self._task = asyncio.create_task(self._run())
        try:
            async with asyncio.timeout(self._settings.connect_timeout_seconds):
                await self._connected.wait()
        except TimeoutError:
            await self.stop()
            raise BusError(
                f"broker at {self._settings.host}:{self._settings.port} did not answer"
            ) from None

    async def stop(self) -> None:
        task = self._task
        self._task = None
        self._client = None
        self._connected.clear()
        if task is None:
            return
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    async def publish(self, topic: Topic[P], payload: P) -> None:
        client = self._client
        if client is None:
            raise BusError(f"not connected to the broker, cannot publish to {topic.path}")
        await client.publish(topic.path, payload=encode(payload), qos=QOS, retain=topic.retain)

    async def subscribe(self, subscription: Subscription[K, P], handler: Handler[K, P]) -> None:
        async def deliver(path: str, raw: bytes) -> None:
            await handler(subscription.key(path), decode(subscription.payload, raw))

        self._registrations.append(Registration(subscription.filter, deliver))
        client = self._client
        if client is not None:
            await client.subscribe(subscription.filter, qos=QOS)

    async def _run(self) -> None:
        delay = self._settings.reconnect_min_seconds
        while True:
            try:
                async with aiomqtt.Client(
                    hostname=self._settings.host,
                    port=self._settings.port,
                    username=self._settings.username,
                    password=self._settings.password,
                    identifier=self._settings.identifier,
                    keepalive=self._settings.keepalive,
                    will=self._will,
                ) as client:
                    self._client = client
                    for registration in self._registrations:
                        await client.subscribe(registration.filter, qos=QOS)
                    delay = self._settings.reconnect_min_seconds
                    self._connected.set()
                    self._log.info("bus connected", host=self._settings.host)
                    async for message in client.messages:
                        await self._dispatch(message)
            except aiomqtt.MqttError as error:
                self._client = None
                self._connected.clear()
                self._log.warning("bus disconnected", error=describe(error), retry_in=delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, self._settings.reconnect_max_seconds)

    async def _dispatch(self, message: aiomqtt.Message) -> None:
        path = message.topic.value
        payload = message.payload
        for registration in self._registrations:
            if not matches(registration.filter, path):
                continue
            try:
                await registration.deliver(path, payload)
            except BusError as error:
                self._log.warning("dropped an invalid payload", topic=path, error=str(error))
            except Exception:
                self._log.exception("handler failed", topic=path)
