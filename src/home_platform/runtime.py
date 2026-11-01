import asyncio
import signal
from collections.abc import Awaitable, Coroutine
from contextlib import suppress
from typing import Final, Protocol

from home_platform.readiness import Keepalive

TICK: Final = 5.0


class Looping(Protocol):
    @property
    def running(self) -> bool: ...


def run_until_complete(main: Coroutine[object, object, int]) -> int:
    return asyncio.run(main)


def install_signal_handlers(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signum, stop.set)


async def watched(bus: Looping, stop: asyncio.Event, keepalive: Keepalive | None = None) -> bool:
    while not stop.is_set():
        if not bus.running:
            return False
        if keepalive is not None:
            keepalive.beat()
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), TICK)
    return True


async def supervised(bus: Looping, stop: asyncio.Event, work: Awaitable[object]) -> bool:
    async def watch() -> bool:
        healthy = await watched(bus, stop)
        stop.set()
        return healthy

    watcher = asyncio.create_task(watch())
    try:
        await work
    finally:
        stop.set()
    return await watcher
