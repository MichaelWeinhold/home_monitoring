import asyncio
import socket
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from typing import Final

import uvicorn
from starlette.types import ASGIApp

from home_platform.readiness import Keepalive, ready

SERVICE: Final = "platform-ui"
UNIT: Final = "platform-ui.service"
HOST: Final = "127.0.0.1"
PORT: Final = 8080
GRACE_SECONDS: Final = 2


class Server(uvicorn.Server):
    def __init__(self, config: uvicorn.Config, keepalive: Keepalive | None = None) -> None:
        super().__init__(config)
        self.keepalive = Keepalive() if keepalive is None else keepalive

    @contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets)
        if self.started:
            ready()

    async def on_tick(self, counter: int) -> bool:
        self.keepalive.beat()
        return await super().on_tick(counter)


def server_config(app: ASGIApp) -> uvicorn.Config:
    return uvicorn.Config(
        app,
        host=HOST,
        port=PORT,
        lifespan="off",
        access_log=False,
        log_config=None,
        server_header=False,
        timeout_graceful_shutdown=GRACE_SECONDS,
    )


async def serve(
    server: Server, stop: asyncio.Event, closing: Callable[[], Awaitable[None]]
) -> None:
    serving = asyncio.create_task(server.serve())
    stopping = asyncio.create_task(stop.wait())
    await asyncio.wait({serving, stopping}, return_when=asyncio.FIRST_COMPLETED)
    stopping.cancel()
    await closing()
    server.should_exit = True
    await serving
