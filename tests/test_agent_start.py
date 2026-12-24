import asyncio
import re
from pathlib import Path

import httpx
import pytest
from structlog.testing import capture_logs

from briefing_agent import __main__ as agent
from briefing_agent.adapters.telegram import TelegramClient
from briefing_agent.config import Config, GeneralConfig, Secrets, TelegramConfig, WeatherConfig
from home_platform import readiness
from home_platform.profile import Profile

TOKEN = "123456:secret-token-value"
UNIT = Path(__file__).parents[1] / "deploy" / "systemd" / "briefing-agent.service"


class Telegram:
    def __init__(self, failures: int | None, status: int | None = None) -> None:
        self.failures = failures
        self.status = status
        self.probes = 0

    def __call__(self, token: str) -> TelegramClient:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == f"/bot{token}/getMe"
            self.probes += 1
            if self.failures is None or self.probes <= self.failures:
                if self.status is not None:
                    return httpx.Response(self.status, json={"ok": False})
                raise httpx.ConnectError(f"no route to {request.url}")
            return httpx.Response(200, json={"ok": True, "result": {"id": 1}})

        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return TelegramClient(token, client=http, api_base="https://telegram.test")


class Started:
    def __init__(self) -> None:
        self.ready = 0
        self.ran = 0

    def readied(self) -> bool:
        self.ready += 1
        return True

    def application(self, *_: object) -> "Started":
        return self

    async def run(self, *_: object) -> None:
        self.ran += 1


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> Started:
    started = Started()
    monkeypatch.setattr("home_platform.readiness.WINDOW", 0.2)
    monkeypatch.setattr("home_platform.readiness.PAUSE", 0.01)
    monkeypatch.setattr("briefing_agent.__main__.ready", started.readied)
    monkeypatch.setattr("briefing_agent.__main__.Application", started.application)
    return started


def config(tmp_path: Path) -> Config:
    return Config(
        general=GeneralConfig(state_db=tmp_path / "state.db"),
        weather=WeatherConfig(latitude=48.1372, longitude=11.5756),
        telegram=TelegramConfig(chat_id=4711),
    )


async def started(tmp_path: Path) -> int:
    return await agent.run(Profile.DEVELOPMENT, config(tmp_path), Secrets(telegram_bot_token=TOKEN))


async def test_the_agent_becomes_ready_once_get_me_answers_after_a_failure(
    monkeypatch: pytest.MonkeyPatch, quick: Started, tmp_path: Path
) -> None:
    telegram = Telegram(failures=1)
    monkeypatch.setattr("briefing_agent.__main__.TelegramClient", telegram)

    with capture_logs() as logs:
        assert await started(tmp_path) == 0

    assert telegram.probes == 2
    assert quick.ready == 1
    assert quick.ran == 1
    assert not [line for line in logs if line["log_level"] == "error"]


async def test_a_telegram_that_never_answers_inside_the_window_ends_the_start_with_one_error(
    monkeypatch: pytest.MonkeyPatch, quick: Started, tmp_path: Path
) -> None:
    telegram = Telegram(failures=None)
    monkeypatch.setattr("briefing_agent.__main__.TelegramClient", telegram)

    with capture_logs() as logs:
        assert await started(tmp_path) == 1

    errors = [line for line in logs if line["log_level"] == "error"]
    assert [line["event"] for line in errors] == [
        "telegram did not answer, so the agent is not ready"
    ]
    assert errors[0]["error"] == "ConnectError"
    assert telegram.probes > 1
    assert quick.ready == 0
    assert TOKEN not in repr(logs)


@pytest.mark.parametrize(("status", "asked_again"), [(401, False), (429, True), (502, True)])
async def test_only_a_refusal_that_will_not_pass_is_not_asked_again(
    monkeypatch: pytest.MonkeyPatch, quick: Started, tmp_path: Path, status: int, asked_again: bool
) -> None:
    telegram = Telegram(failures=None, status=status)
    monkeypatch.setattr("briefing_agent.__main__.TelegramClient", telegram)

    assert await started(tmp_path) == 1
    assert (telegram.probes > 1) is asked_again
    assert quick.ready == 0


async def test_a_hung_get_me_is_abandoned_after_the_probe_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def hung(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(3600)
        raise AssertionError

    monkeypatch.setattr("briefing_agent.__main__.PROBE", 0.01)
    http = httpx.AsyncClient(transport=httpx.MockTransport(hung))
    client = TelegramClient(TOKEN, client=http, api_base="https://telegram.test")

    assert await agent.answered(client) == readiness.Unanswered("TimeoutError", lasting=False)


def test_the_start_window_ends_inside_the_units_start_timeout() -> None:
    match = re.search(r"^TimeoutStartSec=(\d+)$", UNIT.read_text(), re.MULTILINE)
    assert match is not None
    assert int(match.group(1)) > readiness.WINDOW + agent.PROBE
