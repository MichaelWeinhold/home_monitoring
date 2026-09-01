import asyncio
import signal
from types import FrameType


def install_signal_handlers(stop: asyncio.Event) -> None:
    def request_stop(signum: int, frame: FrameType | None) -> None:
        stop.set()

    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signum, stop.set)
        except (NotImplementedError, RuntimeError):
            signal.signal(signum, request_stop)
