from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from home_platform.bus.port import Handler
from home_platform.bus.topics import K, P, Subscription, Topic, decode, encode, matches


@dataclass(frozen=True, slots=True)
class Delivery:
    path: str
    payload: bytes
    retain: bool


@dataclass(frozen=True, slots=True)
class Registration:
    filter: str
    deliver: Callable[[str, bytes], Awaitable[None]]


class MemoryBus:
    def __init__(self) -> None:
        self.delivered: list[Delivery] = []
        self._registrations: list[Registration] = []

    async def publish(self, topic: Topic[P], payload: P) -> None:
        raw = encode(payload)
        self.delivered.append(Delivery(topic.path, raw, topic.retain))
        for registration in self._registrations:
            if matches(registration.filter, topic.path):
                await registration.deliver(topic.path, raw)

    async def subscribe(self, subscription: Subscription[K, P], handler: Handler[K, P]) -> None:
        async def deliver(path: str, raw: bytes) -> None:
            await handler(subscription.key(path), decode(subscription.payload, raw))

        self._registrations.append(Registration(subscription.filter, deliver))
