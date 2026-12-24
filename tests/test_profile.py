from pathlib import Path

import pytest

from briefing_agent.addon import UNIT as AGENT_UNIT
from briefing_agent.config import Config, TelegramConfig, WeatherConfig
from home_platform.addons import known
from home_platform.logging import default_level
from home_platform.profile import (
    ENV_KEY,
    Profile,
    ProfileError,
    layout,
    resolve,
    user_base,
)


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


def test_an_unset_variable_means_development() -> None:
    assert resolve() is Profile.DEVELOPMENT


def test_the_variable_selects_the_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    on(monkeypatch, "Linux")
    monkeypatch.setenv(ENV_KEY, "production")

    assert resolve() is Profile.PRODUCTION


def test_surrounding_whitespace_and_case_are_tolerated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_KEY, "  Development \n")

    assert resolve() is Profile.DEVELOPMENT


def test_an_unknown_value_is_an_error_not_a_silent_development(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ENV_KEY, "staging")

    with pytest.raises(ProfileError, match="expected one of"):
        resolve()


def test_production_is_refused_away_from_the_pi(monkeypatch: pytest.MonkeyPatch) -> None:
    on(monkeypatch, "Darwin")

    with pytest.raises(ProfileError, match="only valid on the Raspberry Pi"):
        resolve("production")


def test_development_is_allowed_on_the_pi(monkeypatch: pytest.MonkeyPatch) -> None:
    on(monkeypatch, "Linux")

    assert resolve("development") is Profile.DEVELOPMENT


def test_production_paths_are_unchanged() -> None:
    places = layout(Profile.PRODUCTION)

    assert places.state(AGENT_UNIT) == Path("/var/lib/briefing-agent")
    assert places.journal == Path("/var/lib/home-platform-journal")


def test_each_production_unit_has_its_own_state_directory() -> None:
    places = layout(Profile.PRODUCTION)
    owned = [unit for unit in known().units if unit.state]

    assert len({places.state(unit) for unit in owned}) == len(owned)
    for unit in owned:
        assert places.state(unit) == Path("/var/lib") / unit.directory


def test_development_keeps_every_unit_in_one_directory() -> None:
    places = layout(Profile.DEVELOPMENT)

    assert {places.state(unit) for unit in known().units} == {places.states}


def test_development_never_writes_under_var(monkeypatch: pytest.MonkeyPatch) -> None:
    on(monkeypatch, "Linux")
    monkeypatch.setenv("XDG_STATE_HOME", "/home/someone/.state")

    places = layout(Profile.DEVELOPMENT)

    assert places.states == Path("/home/someone/.state/home_monitoring")
    assert places.state(AGENT_UNIT) == places.states
    assert "var" not in places.states.parts
    assert places.journal.parent == places.states


def test_the_user_directory_follows_the_operating_system(monkeypatch: pytest.MonkeyPatch) -> None:
    on(monkeypatch, "Darwin")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: Path("/Users/someone")))

    assert user_base() == Path("/Users/someone/Library/Application Support/home_monitoring")


def test_xdg_state_home_is_honoured_on_linux(monkeypatch: pytest.MonkeyPatch) -> None:
    on(monkeypatch, "Linux")
    monkeypatch.setenv("XDG_STATE_HOME", "/home/someone/.state")

    assert user_base() == Path("/home/someone/.state/home_monitoring")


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


def test_the_log_level_default_follows_the_profile() -> None:
    assert default_level(Profile.DEVELOPMENT) == "DEBUG"
    assert default_level(Profile.PRODUCTION) == "INFO"
