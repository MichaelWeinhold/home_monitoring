import asyncio
import sqlite3
from collections.abc import Awaitable, Callable
from typing import Final

from briefing_agent import __version__
from briefing_agent.config import Config
from briefing_agent.domain import Command
from briefing_agent.ports import Conversation
from home_platform.logging import get_logger

Handler = Callable[[Command], Awaitable[str]]

ACKNOWLEDGE_TIMEOUT: Final = 3.0


class Application:
    def __init__(
        self,
        config: Config,
        conversation: Conversation,
        connection: sqlite3.Connection,
        error_backoff: float = 5.0,
        backoff_cap: float = 300.0,
        beat: float = 30.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._config = config
        self._conversation = conversation
        self._connection = connection
        self._error_backoff = error_backoff
        self._backoff_cap = backoff_cap
        self._beat = beat
        self._sleep = sleep
        self._failures = 0
        self._retry = min(error_backoff, backoff_cap)
        self._log = get_logger("app")
        self._handlers: dict[str, Handler] = {"ping": self._ping}

    async def run(self, stop: asyncio.Event, alive: Callable[[], object] = lambda: None) -> None:
        self._log.info("started", version=__version__, timezone=self._config.general.timezone)
        stopping = asyncio.create_task(stop.wait())
        try:
            while not stop.is_set():
                commands = await self._polled(stopping, alive)
                if commands is None:
                    break
                alive()
                for command in commands:
                    try:
                        await self.dispatch(command)
                    except Exception as error:
                        self._log.warning(
                            "answer failed",
                            name=command.name,
                            error=f"{type(error).__name__}: {error}",
                        )
        finally:
            stopping.cancel()
        await self._acknowledged()
        self._log.info("stopped")

    async def _polled(
        self, stopping: asyncio.Task[bool], alive: Callable[[], object]
    ) -> list[Command] | None:
        polling = asyncio.create_task(self._conversation.poll())
        await asyncio.wait({polling, stopping}, return_when=asyncio.FIRST_COMPLETED)
        if not polling.done():
            polling.cancel()
            await asyncio.wait({polling})
            return None
        try:
            commands = polling.result()
        except Exception as error:
            if not self._failures:
                self._log.warning("poll failed", error=f"{type(error).__name__}: {error}")
            self._failures += 1
            delay, self._retry = self._retry, min(self._retry * 2, self._backoff_cap)
            await self._rested(stopping, delay, alive)
            return []
        if self._failures:
            self._log.info("poll recovered", failures=self._failures)
            self._failures = 0
            self._retry = min(self._error_backoff, self._backoff_cap)
        return commands

    async def _rested(
        self, stopping: asyncio.Task[bool], delay: float, alive: Callable[[], object]
    ) -> None:
        left = delay
        while left > 0 and not stopping.done():
            step = min(left, self._beat)
            resting = asyncio.ensure_future(self._sleep(step))
            await asyncio.wait({resting, stopping}, return_when=asyncio.FIRST_COMPLETED)
            if not resting.done():
                resting.cancel()
                await asyncio.wait({resting})
                return
            left -= step
            alive()

    async def _acknowledged(self) -> None:
        try:
            await asyncio.wait_for(self._conversation.acknowledge(), ACKNOWLEDGE_TIMEOUT)
        except Exception as error:
            self._log.warning("acknowledge failed", error=f"{type(error).__name__}: {error}")

    async def dispatch(self, command: Command) -> None:
        self._log.info("command", name=command.name)
        handler = self._handlers.get(command.name)
        if handler is None:
            await self._conversation.answer(command, f"unknown command: /{command.name}")
            return
        await self._conversation.answer(command, await handler(command))

    async def _ping(self, command: Command) -> str:
        return f"pong — briefing-agent {__version__}"
