from collections.abc import Awaitable, Callable
from typing import Protocol

from home_platform.bus.topics import K, P, Subscription, Topic

type Handler[HandlerKey, HandlerPayload] = Callable[[HandlerKey, HandlerPayload], Awaitable[None]]


class Bus(Protocol):
    async def publish(self, topic: Topic[P], payload: P) -> None: ...

    async def subscribe(self, subscription: Subscription[K, P], handler: Handler[K, P]) -> None: ...
