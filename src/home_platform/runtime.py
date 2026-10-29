import asyncio
import signal
from collections.abc import Coroutine


def run_until_complete(main: Coroutine[object, object, int]) -> int:
    return asyncio.run(main)


def install_signal_handlers(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signum, stop.set)
