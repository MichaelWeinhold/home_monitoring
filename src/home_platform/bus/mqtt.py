import asyncio
import enum
from collections import deque
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Final, Generic, Protocol, runtime_checkable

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
AUTH_REFUSALS: Final = frozenset({4, 5, 134, 135})
RETAINED_WINDOW_SECONDS: Final = 2.0
OUTBOX_DEPTH: Final = 100


class Reach(enum.StrEnum):
    ACCEPTED = "accepted"
    REFUSED = "refused"
    UNREACHABLE = "unreachable"


class Verdict(enum.StrEnum):
    ENFORCED = "enforced"
    NOT_ENFORCED = "not enforced"
    LOCKED_OUT = "locked out"
    UNREACHABLE = "unreachable"


@runtime_checkable
class ReasonCodeLike(Protocol):
    value: int


@dataclass(frozen=True, slots=True)
class Attempt:
    reach: Reach
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Delivery:
    reach: Reach
    topics: tuple[str, ...] = ()
    detail: str = ""


def is_auth_refusal(error: aiomqtt.MqttCodeError) -> bool:
    code = error.rc
    return (code.value if isinstance(code, ReasonCodeLike) else code) in AUTH_REFUSALS


async def attempt_connection(settings: BrokerSettings, *, anonymous: bool = False) -> Attempt:
    timeout = settings.connect_timeout_seconds
    try:
        async with (
            asyncio.timeout(timeout),
            aiomqtt.Client(
                hostname=settings.host,
                port=settings.port,
                username=None if anonymous else settings.username,
                password=None if anonymous else settings.password,
                identifier=probe_identifier(settings.identifier, anonymous=anonymous),
                keepalive=max(1, int(timeout)),
                timeout=timeout,
            ),
        ):
            return Attempt(Reach.ACCEPTED)
    except aiomqtt.MqttCodeError as error:
        reach = Reach.REFUSED if is_auth_refusal(error) else Reach.UNREACHABLE
        return Attempt(reach, describe(error))
    except aiomqtt.MqttError as error:
        return Attempt(Reach.UNREACHABLE, describe(error))
    except TimeoutError:
        return Attempt(Reach.UNREACHABLE, f"no answer in {timeout:g} seconds")


async def attempt_read(settings: BrokerSettings, subscription_filter: str) -> Delivery:
    timeout = settings.connect_timeout_seconds
    topics: list[str] = []
    try:
        async with asyncio.timeout(timeout + RETAINED_WINDOW_SECONDS):
            async with aiomqtt.Client(
                hostname=settings.host,
                port=settings.port,
                username=settings.username,
                password=settings.password,
                identifier=read_identifier(settings.identifier),
                keepalive=max(1, int(timeout)),
                timeout=timeout,
            ) as client:
                await client.subscribe(subscription_filter, qos=QOS)
                with suppress(TimeoutError):
                    async with asyncio.timeout(RETAINED_WINDOW_SECONDS):
                        async for message in client.messages:
                            topics.append(message.topic.value)
    except aiomqtt.MqttCodeError as error:
        reach = Reach.REFUSED if is_auth_refusal(error) else Reach.UNREACHABLE
        return Delivery(reach, detail=describe(error))
    except aiomqtt.MqttError as error:
        return Delivery(Reach.UNREACHABLE, detail=describe(error))
    except TimeoutError:
        return Delivery(Reach.UNREACHABLE, detail=f"no answer in {timeout:g} seconds")
    return Delivery(Reach.ACCEPTED, tuple(topics))


def probe_identifier(identifier: str, *, anonymous: bool) -> str:
    return f"{identifier}-anonymous" if anonymous else identifier


def read_identifier(identifier: str) -> str:
    return f"{identifier}-read"


def verdict(credential: Attempt, anonymous: Attempt) -> Verdict:
    if Reach.UNREACHABLE in (credential.reach, anonymous.reach):
        return Verdict.UNREACHABLE
    if anonymous.reach is Reach.ACCEPTED:
        return Verdict.NOT_ENFORCED
    if credential.reach is Reach.ACCEPTED:
        return Verdict.ENFORCED
    return Verdict.LOCKED_OUT


type Link = Callable[[str | None], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class Will(Generic[P]):
    topic: Topic[P]
    payload: P


@dataclass(frozen=True, slots=True)
class Registration:
    filter: str
    deliver: Callable[[str, bytes], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class Outgoing:
    path: str
    payload: bytes
    retain: bool


def will_message(will: Will[P]) -> aiomqtt.Will:
    return aiomqtt.Will(
        topic=will.topic.path,
        payload=encode(will.payload),
        qos=QOS,
        retain=will.topic.retain,
    )


class MqttBus:
    def __init__(
        self,
        settings: BrokerSettings,
        will: Will[P] | None = None,
        link: Link | None = None,
        *,
        persistent: bool = False,
    ) -> None:
        self._settings = settings
        self._persistent = persistent
        self._will = None if will is None else will_message(will)
        self._standing: bytes | None = None
        self._outbox: deque[Outgoing] = deque()
        self._link = link
        self._registrations: list[Registration] = []
        self._client: aiomqtt.Client | None = None
        self._connected = asyncio.Event()
        self._failure: aiomqtt.MqttError | None = None
        self._task: asyncio.Task[None] | None = None
        self._log = get_logger("home_platform.bus")

    async def connect(self) -> str | None:
        if self._task is not None:
            raise BusError("bus is already started")
        self._task = asyncio.create_task(self._run())
        try:
            async with asyncio.timeout(self._settings.connect_timeout_seconds):
                await self._connected.wait()
        except TimeoutError:
            complaint = self._complaint()
            await self._report(complaint)
            return complaint
        return None

    async def start(self) -> None:
        complaint = await self.connect()
        if complaint is None:
            return
        await self.stop()
        raise BusError(complaint)

    async def stop(self) -> None:
        task = self._task
        self._task = None
        self._client = None
        self._connected.clear()
        if self._outbox:
            self._log.error("the bus stopped with messages it never sent", unsent=len(self._outbox))
            self._outbox.clear()
        if task is None:
            return
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def _complaint(self) -> str:
        broker = f"broker at {self._settings.host}:{self._settings.port}"
        error = self._failure
        if error is None:
            return f"{broker} did not answer"
        if isinstance(error, aiomqtt.MqttCodeError) and is_auth_refusal(error):
            return f"{broker} refused this account: {describe(error)}"
        return f"{broker} could not be reached: {describe(error)}"

    async def _report(self, unreachable: str | None) -> None:
        if self._link is not None:
            await self._link(unreachable)

    async def publish(self, topic: Topic[P], payload: P) -> None:
        if self._task is None:
            raise BusError(f"the bus is not started, cannot publish to {topic.path}")
        message = Outgoing(topic.path, encode(payload), topic.retain)
        client = self._client
        if self._will is not None and topic.path == self._will.topic:
            self._standing = message.payload
            if client is not None:
                with suppress(aiomqtt.MqttError):
                    await self._send(client, message)
            return
        if client is None or self._outbox:
            self._hold(message)
            return
        try:
            await self._send(client, message)
        except aiomqtt.MqttError:
            self._hold(message)

    def _hold(self, message: Outgoing) -> None:
        if len(self._outbox) >= OUTBOX_DEPTH:
            raise BusError(
                f"the outbox is full at {OUTBOX_DEPTH}, cannot publish to {message.path}"
            )
        self._outbox.append(message)

    async def _send(self, client: aiomqtt.Client, message: Outgoing) -> None:
        await client.publish(message.path, payload=message.payload, qos=QOS, retain=message.retain)

    async def _flush(self, client: aiomqtt.Client) -> None:
        while self._outbox:
            await self._send(client, self._outbox[0])
            self._outbox.popleft()

    async def _stand(self, client: aiomqtt.Client) -> None:
        will = self._will
        if will is None or self._standing is None:
            return
        await client.publish(will.topic, payload=self._standing, qos=QOS, retain=will.retain)

    async def subscribe(self, subscription: Subscription[K, P], handler: Handler[K, P]) -> None:
        async def deliver(path: str, raw: bytes) -> None:
            await handler(subscription.key(path), decode(subscription.payload, raw))

        self._registrations.append(Registration(subscription.filter, deliver))
        client = self._client
        if client is not None:
            await client.subscribe(subscription.filter, qos=QOS)

    async def _run(self) -> None:
        try:
            await self._loop()
        except Exception:
            self._client = None
            self._connected.clear()
            self._log.exception("the bus loop ended")

    async def _loop(self) -> None:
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
                    clean_session=not self._persistent,
                ) as client:
                    self._client = client
                    for registration in self._registrations:
                        await client.subscribe(registration.filter, qos=QOS)
                    await self._stand(client)
                    await self._flush(client)
                    delay = self._settings.reconnect_min_seconds
                    self._failure = None
                    self._connected.set()
                    self._log.info("bus connected", host=self._settings.host)
                    await self._report(None)
                    async for message in client.messages:
                        await self._dispatch(message)
            except aiomqtt.MqttError as error:
                self._client = None
                self._failure = error
                self._connected.clear()
                self._log.warning("bus disconnected", error=describe(error), retry_in=delay)
                await self._report(self._complaint())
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
