import asyncio
import sqlite3
from pathlib import Path

import pytest

from briefing_agent import __version__
from briefing_agent.app import Application
from briefing_agent.config import Config, WeatherConfig
from briefing_agent.domain import Command
from briefing_agent.storage.db import open_state


class FakeConversation:
    def __init__(self, batches: list[list[Command]]) -> None:
        self.batches = batches
        self.answers: list[tuple[Command, str]] = []
        self.polls = 0

    async def poll(self) -> list[Command]:
        await asyncio.sleep(0)
        self.polls += 1
        return self.batches.pop(0) if self.batches else []

    async def answer(self, command: Command, text: str) -> None:
        self.answers.append((command, text))


class BrokenConversation(FakeConversation):
    async def poll(self) -> list[Command]:
        await asyncio.sleep(0)
        self.polls += 1
        raise RuntimeError("telegram unreachable")


def command(name: str) -> Command:
    return Command(name=name, chat_id=1, message_id=2)


@pytest.fixture
def config() -> Config:
    return Config(weather=WeatherConfig(latitude=48.1372, longitude=11.5756))


@pytest.fixture
def connection(tmp_path: Path) -> sqlite3.Connection:
    return open_state(tmp_path / "state.db")


async def test_ping_is_answered(config: Config, connection: sqlite3.Connection) -> None:
    conversation = FakeConversation([])
    application = Application(config, conversation, connection)

    await application.dispatch(command("ping"))

    assert conversation.answers[0][1] == f"pong — briefing-agent {__version__}"


async def test_unknown_command_is_answered(
    config: Config,
    connection: sqlite3.Connection,
) -> None:
    conversation = FakeConversation([])
    application = Application(config, conversation, connection)

    await application.dispatch(command("deploy"))

    assert conversation.answers[0][1] == "unknown command: /deploy"


async def test_run_dispatches_until_stopped(
    config: Config,
    connection: sqlite3.Connection,
) -> None:
    conversation = FakeConversation([[command("ping")]])
    application = Application(config, conversation, connection)
    stop = asyncio.Event()

    async def stopper() -> None:
        while not conversation.answers:
            await asyncio.sleep(0)
        stop.set()

    await asyncio.gather(application.run(stop), stopper())

    assert [text for _, text in conversation.answers] == [f"pong — briefing-agent {__version__}"]


async def test_run_survives_a_failing_poll(
    config: Config,
    connection: sqlite3.Connection,
) -> None:
    conversation = BrokenConversation([])
    application = Application(config, conversation, connection, error_backoff=0.0)
    stop = asyncio.Event()

    async def stopper() -> None:
        while conversation.polls < 2:
            await asyncio.sleep(0)
        stop.set()

    await asyncio.gather(application.run(stop), stopper())

    assert conversation.polls >= 2
