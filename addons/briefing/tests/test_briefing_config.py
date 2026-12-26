from pathlib import Path

import pytest

from briefing_agent.config import (
    TABLE,
    ConfigError,
    load_config,
    load_secrets,
)
from home_llm.settings import HOSTED, family
from home_platform.config_file import CORE_TABLES
from home_platform.profile import Profile

TELEGRAM = "[briefing.telegram]\nchat_id = 4711\n\n"
WEATHER = "[briefing.weather]\nlatitude = 48.1\nlongitude = 11.5\n"
MINIMAL = TELEGRAM + WEATHER


def test_example_config_is_valid(example_config_path: Path) -> None:
    config = load_config(example_config_path)

    assert config.general.timezone == "Europe/Berlin"
    assert config.send_at.hour == 6
    assert config.send_at.minute == 45
    assert config.llm.providers_for("draft")[0] == "anthropic:claude-sonnet-5"


def test_missing_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="does not exist"):
        load_config(tmp_path / "absent.toml")


def test_unknown_key_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        MINIMAL + "\n[briefing.general]\nunexpected = 1\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="unexpected"):
        load_config(path)


@pytest.mark.parametrize(
    ("text", "complaint"),
    [
        pytest.param(
            "[briefing.general]\ntimezone = 'Europe/Berlin'\n", "weather", id="weather is required"
        ),
        pytest.param("this is not toml", "not valid TOML", id="malformed toml"),
        pytest.param(
            WEATHER,
            "telegram",
            id="a missing telegram table",
        ),
        pytest.param(
            "[briefing.telegram]\nchat_id = 'me'\n\n" + WEATHER,
            r"telegram\.chat_id",
            id="a non-numeric chat id",
        ),
    ],
)
def test_a_malformed_configuration_is_rejected(tmp_path: Path, text: str, complaint: str) -> None:
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ConfigError, match=complaint):
        load_config(path)


def test_out_of_range_latitude_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        TELEGRAM + "[briefing.weather]\nlatitude = 120.0\nlongitude = 11.5\n", encoding="utf-8"
    )

    with pytest.raises(ConfigError, match="latitude"):
        load_config(path)


def test_byte_order_mark_is_tolerated(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_bytes(MINIMAL.encode("utf-8-sig"))

    assert load_config(path).weather.latitude == pytest.approx(48.1)


def test_secrets_are_read_from_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "AGENT_TELEGRAM_BOT_TOKEN=123:abc\nAGENT_CLAUDE_OAUTH_TOKEN=\n", encoding="utf-8"
    )

    secrets = load_secrets(Profile.DEVELOPMENT, env_file)

    assert secrets.telegram_bot_token == "123:abc"
    assert secrets.claude_oauth_token is None


def test_a_chat_id_left_in_the_env_file_is_not_read(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "AGENT_TELEGRAM_BOT_TOKEN=123:abc\nTELEGRAM_CHAT_ID=4711\n", encoding="utf-8"
    )

    assert "telegram_chat_id" not in load_secrets(Profile.DEVELOPMENT, env_file).model_dump()


def test_the_chat_id_comes_from_the_telegram_table(example_config_path: Path) -> None:
    assert load_config(example_config_path).telegram.chat_id == 0


def test_the_agent_validates_no_table_it_does_not_own(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        MINIMAL + "\n[broker]\nport = 0\n\n[notifier]\n\n[giveaways]\n\n[addons]\nx = 1\n",
        encoding="utf-8",
    )

    assert load_config(path).telegram.chat_id == 4711


def test_the_agent_reads_only_its_own_table_which_core_does_not_own() -> None:
    assert TABLE == "briefing"
    assert TABLE not in CORE_TABLES


def test_the_example_config_names_only_served_providers(example_config_path: Path) -> None:
    llm = load_config(example_config_path).llm
    served = HOSTED | llm.endpoint.keys()

    assert {family(entry) for route in llm.route for entry in route.providers} <= served
    assert llm.budget.keys() <= served


def test_blank_token_is_rejected(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("AGENT_TELEGRAM_BOT_TOKEN=\nTELEGRAM_CHAT_ID=4711\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="telegram_bot_token"):
        load_secrets(Profile.DEVELOPMENT, env_file)


@pytest.mark.parametrize(
    ("table", "name"),
    [
        pytest.param("[[briefing.sources]]\nname = 'gmail'\ntype = 'gmail'\n", "sources"),
        pytest.param("[briefing.triage]\n", "triage"),
        pytest.param("[briefing.drafts.sending]\nrequire_confirm_tap = true\n", "drafts"),
        pytest.param("[briefing.tasks.waiting_on]\n", "tasks"),
        pytest.param("[briefing.knowledge]\nbackend = 'null'\n", "knowledge"),
        pytest.param("[briefing.general]\nstate_db = 'state.db'\n", r"general\.state_db"),
        pytest.param("[briefing]\nmax_tasks_shown = 7\n", "max_tasks_shown"),
    ],
)
def test_a_table_the_mvp_does_not_read_is_refused_by_name(
    tmp_path: Path, table: str, name: str
) -> None:
    path = tmp_path / "config.toml"
    path.write_text(table + "\n" + MINIMAL, encoding="utf-8")

    with pytest.raises(ConfigError, match=rf"{name}: Extra inputs are not permitted"):
        load_config(path)


def test_a_missing_field_is_worded_without_its_table_s_values(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(TELEGRAM + "[briefing.weather]\nlatitude = 12.3456789\n", encoding="utf-8")

    with pytest.raises(ConfigError) as refused:
        load_config(path)

    assert (
        str(refused.value) == f"[briefing] in {path} is invalid: weather.longitude: Field required"
    )
