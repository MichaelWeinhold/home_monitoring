import asyncio
import json
import sqlite3
from pathlib import Path

import httpx
import pytest
from structlog.testing import capture_logs

from briefing_agent import __version__
from briefing_agent.adapters.telegram import TelegramClient, TelegramConversation
from briefing_agent.app import Application
from briefing_agent.config import Config, TelegramConfig, WeatherConfig
from briefing_agent.domain import Command
from briefing_agent.storage.db import open_state


class FakeConversation:
    def __init__(self, batches: list[list[Command]]) -> None:
        self.batches = batches
        self.answers: list[tuple[Command, str]] = []
        self.polls = 0
        self.acknowledged = 0

    async def poll(self) -> list[Command]:
        await asyncio.sleep(0)
        self.polls += 1
        return self.batches.pop(0) if self.batches else []

    async def answer(self, command: Command, text: str) -> None:
        self.answers.append((command, text))

    async def acknowledge(self) -> None:
        self.acknowledged += 1


class BrokenConversation(FakeConversation):
    async def poll(self) -> list[Command]:
        await asyncio.sleep(0)
        self.polls += 1
        raise RuntimeError("telegram unreachable")


class SilentlyBrokenConversation(FakeConversation):
    async def poll(self) -> list[Command]:
        await asyncio.sleep(0)
        self.polls += 1
        raise RuntimeError


class ScriptedConversation(FakeConversation):
    def __init__(self, outcomes: list[bool]) -> None:
        super().__init__([])
        self.outcomes = outcomes

    async def poll(self) -> list[Command]:
        await asyncio.sleep(0)
        self.polls += 1
        if self.outcomes and not self.outcomes.pop(0):
            raise RuntimeError("telegram unreachable")
        return []


class RefusingConversation(FakeConversation):
    async def answer(self, command: Command, text: str) -> None:
        raise RuntimeError("Bad Request: message is too long")


class HangingConversation(FakeConversation):
    def __init__(self) -> None:
        super().__init__([])
        self.cancelled = False

    async def poll(self) -> list[Command]:
        self.polls += 1
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        return []


class StuckAcknowledgement(FakeConversation):
    async def acknowledge(self) -> None:
        await asyncio.Event().wait()


class FakeTelegram:
    def __init__(self, texts: list[str], failures: int = 0) -> None:
        self.updates = [
            {
                "update_id": number,
                "message": {"message_id": number, "chat": {"id": 4711}, "text": text},
            }
            for number, text in enumerate(texts, start=1)
        ]
        self.failures = failures
        self.polls = 0
        self.sent: list[str] = []
        self.attempts = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        if request.url.path.endswith("/getUpdates"):
            self.polls += 1
            offset = payload.get("offset", 0)
            self.updates = [update for update in self.updates if update["update_id"] >= offset]
            pending = [update for update in self.updates if update["update_id"] >= offset]
            return httpx.Response(200, json={"ok": True, "result": pending})
        self.attempts += 1
        if self.failures:
            self.failures -= 1
            raise httpx.ConnectError("connection reset", request=request)
        text = payload["text"]
        if len(text.encode("utf-16-le")) // 2 > 4096:
            return httpx.Response(
                400, json={"ok": False, "description": "Bad Request: message is too long"}
            )
        self.sent.append(text)
        return httpx.Response(200, json={"ok": True, "result": {}})


async def run_against(
    telegram: FakeTelegram, config: Config, connection: sqlite3.Connection
) -> list[str]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(telegram))
    client = TelegramClient("token", client=http, api_base="https://telegram.test")
    application = Application(
        config, TelegramConversation(client, 4711), connection, error_backoff=0.0
    )
    stop = asyncio.Event()

    def alive() -> None:
        if telegram.polls >= 4:
            stop.set()

    with capture_logs() as entries:
        await application.run(stop, alive)
    await http.aclose()
    return [str(entry["error"]) for entry in entries if entry["event"] == "answer failed"]


def command(name: str) -> Command:
    return Command(name=name, chat_id=1, message_id=2)


@pytest.fixture
def config() -> Config:
    return Config(
        weather=WeatherConfig(latitude=48.1372, longitude=11.5756),
        telegram=TelegramConfig(chat_id=4711),
    )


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


async def poll_failures(
    conversation: FakeConversation,
    config: Config,
    connection: sqlite3.Connection,
) -> list[str]:
    application = Application(config, conversation, connection, error_backoff=0.0)
    stop = asyncio.Event()

    async def stopper() -> None:
        while conversation.polls < 1:
            await asyncio.sleep(0)
        stop.set()

    with capture_logs() as entries:
        await asyncio.gather(application.run(stop), stopper())

    return [str(entry["error"]) for entry in entries if entry["event"] == "poll failed"]


async def test_a_failing_poll_names_the_exception_class(
    config: Config,
    connection: sqlite3.Connection,
) -> None:
    errors = await poll_failures(SilentlyBrokenConversation([]), config, connection)

    assert errors
    assert all(error.startswith("RuntimeError") for error in errors)


async def test_a_failing_poll_keeps_the_exception_message(
    config: Config,
    connection: sqlite3.Connection,
) -> None:
    errors = await poll_failures(BrokenConversation([]), config, connection)

    assert errors
    assert all("telegram unreachable" in error for error in errors)


@pytest.mark.parametrize("broken", [False, True])
async def test_every_finished_poll_proves_the_agent_alive(
    config: Config, connection: sqlite3.Connection, broken: bool
) -> None:
    conversation = BrokenConversation([]) if broken else FakeConversation([])
    application = Application(config, conversation, connection, error_backoff=0.0)
    stop = asyncio.Event()
    beats: list[int] = []

    def alive() -> None:
        beats.append(conversation.polls)
        if len(beats) == 3:
            stop.set()

    await application.run(stop, alive)

    assert beats == [1, 2, 3]


async def test_a_refused_answer_is_logged_and_the_loop_polls_on(
    config: Config, connection: sqlite3.Connection
) -> None:
    conversation = RefusingConversation([[command("ping")]])
    application = Application(config, conversation, connection)
    stop = asyncio.Event()

    def alive() -> None:
        if conversation.polls >= 3:
            stop.set()

    with capture_logs() as entries:
        await application.run(stop, alive)

    failures = [entry for entry in entries if entry["event"] == "answer failed"]
    assert conversation.polls == 3
    assert [entry["log_level"] for entry in failures] == ["warning"]
    assert failures[0]["name"] == "ping"
    assert "message is too long" in str(failures[0]["error"])


async def test_an_answer_lost_on_the_network_is_confirmed_and_not_replayed(
    config: Config, connection: sqlite3.Connection
) -> None:
    telegram = FakeTelegram(["/ping"], failures=1)

    errors = await run_against(telegram, config, connection)

    assert telegram.attempts == 1
    assert telegram.sent == []
    assert [error.split(":")[0] for error in errors] == ["ConnectError"]


async def test_an_unknown_command_too_long_to_echo_is_still_answered(
    config: Config, connection: sqlite3.Connection
) -> None:
    telegram = FakeTelegram(["/" + "x" * 4090])

    errors = await run_against(telegram, config, connection)

    assert errors == []
    assert len(telegram.sent) == 1
    assert telegram.sent[0].startswith("unknown command: /xxx")


async def test_a_stop_cancels_the_poll_in_progress(
    config: Config, connection: sqlite3.Connection
) -> None:
    conversation = HangingConversation()
    application = Application(config, conversation, connection)
    stop = asyncio.Event()
    running = asyncio.create_task(application.run(stop))
    while conversation.polls < 1:
        await asyncio.sleep(0)

    stop.set()
    await asyncio.wait_for(running, 1.0)

    assert conversation.cancelled
    assert conversation.acknowledged == 1


async def test_a_stop_ends_the_backoff_after_a_failed_poll(
    config: Config, connection: sqlite3.Connection
) -> None:
    conversation = BrokenConversation([])
    application = Application(config, conversation, connection, error_backoff=3600.0)
    stop = asyncio.Event()
    running = asyncio.create_task(application.run(stop))
    while conversation.polls < 1:
        await asyncio.sleep(0)

    stop.set()
    await asyncio.wait_for(running, 1.0)

    assert conversation.polls == 1


async def test_an_outage_backs_off_doubling_to_the_cap_beating_while_it_waits(
    config: Config, connection: sqlite3.Connection
) -> None:
    conversation = ScriptedConversation([False] * 5 + [True, False, True])
    events: list[str | float] = []

    async def sleep(seconds: float) -> None:
        events.append(seconds)
        await asyncio.sleep(0)

    application = Application(
        config, conversation, connection, error_backoff=1.0, backoff_cap=8.0, beat=3.0, sleep=sleep
    )
    stop = asyncio.Event()

    def alive() -> None:
        events.append("beat")
        if conversation.polls == 8:
            stop.set()

    with capture_logs() as entries:
        await application.run(stop, alive)

    pauses = [event for event in events if isinstance(event, float)]
    assert pauses == [1.0, 2.0, 3.0, 1.0, 3.0, 3.0, 2.0, 3.0, 3.0, 2.0, 1.0]
    assert all(
        events[index + 1] == "beat"
        for index, event in enumerate(events)
        if isinstance(event, float)
    )
    told = [
        (entry["event"], entry.get("failures")) for entry in entries if "poll" in entry["event"]
    ]
    assert told == [
        ("poll failed", None),
        ("poll recovered", 5),
        ("poll failed", None),
        ("poll recovered", 1),
    ]


async def test_an_acknowledgement_that_hangs_does_not_hold_the_stop(
    config: Config, connection: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("briefing_agent.app.ACKNOWLEDGE_TIMEOUT", 0.01)
    conversation = StuckAcknowledgement([])
    application = Application(config, conversation, connection)
    stop = asyncio.Event()
    stop.set()

    with capture_logs() as entries:
        await asyncio.wait_for(application.run(stop), 1.0)

    assert [entry["event"] for entry in entries][-2:] == ["acknowledge failed", "stopped"]


async def test_a_command_handled_before_a_stop_is_not_answered_again_after_a_restart(
    config: Config, connection: sqlite3.Connection
) -> None:
    telegram = FakeTelegram(["/ping"])
    http = httpx.AsyncClient(transport=httpx.MockTransport(telegram))
    client = TelegramClient("token", client=http, api_base="https://telegram.test")

    for _ in range(2):
        conversation = TelegramConversation(client, 4711)
        application = Application(config, conversation, connection)
        stop = asyncio.Event()

        def alive(stop: asyncio.Event = stop) -> None:
            stop.set()

        await application.run(stop, alive)

    await http.aclose()
    assert telegram.sent == [f"pong — briefing-agent {__version__}"]
