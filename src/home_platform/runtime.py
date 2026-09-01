import asyncio
import platform
import signal
from collections.abc import Callable, Coroutine
from types import FrameType

LoopFactory = Callable[[], asyncio.AbstractEventLoop]


def loop_factory() -> LoopFactory | None:
    if platform.system() != "Windows":
        return None
    return asyncio.SelectorEventLoop


def run_until_complete(main: Coroutine[object, object, int]) -> int:
    with asyncio.Runner(loop_factory=loop_factory()) as runner:
        return runner.run(main)


def install_signal_handlers(stop: asyncio.Event) -> None:
    def request_stop(signum: int, frame: FrameType | None) -> None:
        stop.set()

    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signum, stop.set)
        except (NotImplementedError, RuntimeError):
            signal.signal(signum, request_stop)
