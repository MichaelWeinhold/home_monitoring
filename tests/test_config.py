from pathlib import Path

import pytest

from briefing_agent.config import (
    ConfigError,
    ReadingSourceConfig,
    load_config,
    load_secrets,
)
from home_platform.bus.contracts import Quantity
from home_platform.llm.settings import HOSTED, family
from home_platform.profile import Profile

TELEGRAM = "[telegram]\nchat_id = 4711\n\n"
MINIMAL = TELEGRAM + "[weather]\nlatitude = 48.1\nlongitude = 11.5\n"
READINGS = MINIMAL + "\n[[sources]]\nname = 'readings'\ntype = 'readings'\n"


def test_example_config_is_valid(example_config_path: Path) -> None:
    config = load_config(example_config_path)

    assert config.general.timezone == "Europe/Berlin"
    assert config.briefing.send_at.hour == 6
    assert config.briefing.send_at.minute == 45
    assert {source.name for source in config.enabled_sources()} == {"gmail", "outlook", "gcal"}
    assert config.llm.providers_for("draft")[0] == "anthropic:claude-sonnet-5"
    assert config.drafts.sending.require_confirm_tap is True
    assert config.knowledge.backend == "null"


def test_missing_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="does not exist"):
        load_config(tmp_path / "absent.toml")


def test_unknown_key_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        MINIMAL + "\n[general]\nunexpected = 1\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="unexpected"):
        load_config(path)


def test_weather_is_required(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[general]\ntimezone = 'Europe/Berlin'\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="weather"):
        load_config(path)


def test_out_of_range_latitude_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(TELEGRAM + "[weather]\nlatitude = 120.0\nlongitude = 11.5\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="latitude"):
        load_config(path)


def test_unknown_source_type_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        "[telegram]\nchat_id = 4711\n\n[weather]\nlatitude = 48.1\nlongitude = 11.5\n\n"
        "[[sources]]\nname = 'imap'\ntype = 'imap'\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="sources"):
        load_config(path)


def test_malformed_toml_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("this is not toml", encoding="utf-8")

    with pytest.raises(ConfigError, match="not valid TOML"):
        load_config(path)


def test_byte_order_mark_is_tolerated(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_bytes(MINIMAL.encode("utf-8-sig"))

    assert load_config(path).weather.latitude == pytest.approx(48.1)


def test_secrets_are_read_from_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "AGENT_TELEGRAM_BOT_TOKEN=123:abc\nAGENT_ANTHROPIC_API_KEY=\n", encoding="utf-8"
    )

    secrets = load_secrets(Profile.DEVELOPMENT, env_file)

    assert secrets.telegram_bot_token == "123:abc"
    assert secrets.anthropic_api_key is None


def test_a_chat_id_left_in_the_env_file_is_not_read(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "AGENT_TELEGRAM_BOT_TOKEN=123:abc\nTELEGRAM_CHAT_ID=4711\n", encoding="utf-8"
    )

    assert "telegram_chat_id" not in load_secrets(Profile.DEVELOPMENT, env_file).model_dump()


def test_the_chat_id_comes_from_the_telegram_table(example_config_path: Path) -> None:
    assert load_config(example_config_path).telegram.chat_id == 0


def test_a_missing_telegram_table_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[weather]\nlatitude = 48.1\nlongitude = 11.5\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="telegram"):
        load_config(path)


def test_the_service_tables_are_accepted_beside_the_agent_ones(example_config_path: Path) -> None:
    config = load_config(example_config_path)

    assert (config.broker.host, config.broker.port) == ("localhost", 1883)
    assert config.notifier is not None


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


def test_non_numeric_chat_id_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        "[telegram]\nchat_id = 'me'\n\n[weather]\nlatitude = 48.1\nlongitude = 11.5\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match=r"telegram\.chat_id"):
        load_config(path)


def test_the_readings_source_names_quantities_rather_than_topics(example_config_path: Path) -> None:
    config = load_config(example_config_path)

    readings = [source for source in config.sources if isinstance(source, ReadingSourceConfig)]

    assert len(readings) == 1
    assert [rule.quantity for rule in readings[0].threshold] == [
        Quantity.TEMPERATURE,
        Quantity.HUMIDITY,
    ]


def test_a_source_may_no_longer_name_a_topic(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(READINGS + "topic = 'home/+/health/#'\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="topic"):
        load_config(path)


def test_a_threshold_with_no_bound_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        READINGS + "\n[[sources.threshold]]\nquantity = 'temperature'\n", encoding="utf-8"
    )

    with pytest.raises(ConfigError, match="needs below, above, or both"):
        load_config(path)


def test_a_threshold_whose_bounds_are_the_wrong_way_round_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        READINGS + "\n[[sources.threshold]]\nquantity = 'temperature'\nbelow = 30.0\nabove = 5.0\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="below has to be under above"):
        load_config(path)


def test_a_contact_takes_no_threshold(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        READINGS + "\n[[sources.threshold]]\nquantity = 'contact'\nabove = 1.0\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="quantity"):
        load_config(path)
