from pathlib import Path

import pytest

from briefing_agent.addon import UNIT
from briefing_agent.config import Config, TelegramConfig, WeatherConfig
from home_platform.profile import ENV_KEY, Profile, layout


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_KEY, raising=False)


def on(monkeypatch: pytest.MonkeyPatch, system: str) -> None:
    monkeypatch.setattr("platform.system", lambda: system)


def config() -> Config:
    return Config(
        weather=WeatherConfig(latitude=48.1, longitude=11.5),
        telegram=TelegramConfig(chat_id=4711),
    )


def test_the_agent_keeps_its_production_state_directory() -> None:
    assert layout(Profile.PRODUCTION).state(UNIT) == Path("/var/lib/briefing-agent")


def test_the_state_path_comes_from_the_profile_when_config_is_silent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    on(monkeypatch, "Linux")
    monkeypatch.setenv("XDG_STATE_HOME", "/home/someone/.state")

    assert config().state_path(Profile.PRODUCTION) == Path("/var/lib/briefing-agent/state.db")
    assert config().state_path(Profile.DEVELOPMENT) == Path(
        "/home/someone/.state/home_monitoring/state.db"
    )


def test_an_explicit_state_db_overrides_both_profiles(tmp_path: Path) -> None:
    pinned = tmp_path / "pinned.db"
    settings = config().model_copy(
        update={"general": config().general.model_copy(update={"state_db": pinned})}
    )

    assert settings.state_path(Profile.PRODUCTION) == pinned
    assert settings.state_path(Profile.DEVELOPMENT) == pinned
