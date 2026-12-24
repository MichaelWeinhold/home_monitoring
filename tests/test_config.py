from pathlib import Path

import pytest

from briefing_agent.config import (
    TABLES,
    ConfigError,
    ReadingSourceConfig,
    load_config,
    load_secrets,
)
from home_platform.bus.contracts import Quantity
from home_platform.config_file import CORE_TABLES, UNMOVED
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


@pytest.mark.parametrize(
    ("text", "complaint"),
    [
        pytest.param(
            "[general]\ntimezone = 'Europe/Berlin'\n", "weather", id="weather is required"
        ),
        pytest.param(
            "[telegram]\nchat_id = 4711\n\n[weather]\nlatitude = 48.1\nlongitude = 11.5\n\n"
            "[[sources]]\nname = 'imap'\ntype = 'imap'\n",
            "sources",
            id="an unknown source type",
        ),
        pytest.param("this is not toml", "not valid TOML", id="malformed toml"),
        pytest.param(
            "[weather]\nlatitude = 48.1\nlongitude = 11.5\n",
            "telegram",
            id="a missing telegram table",
        ),
        pytest.param(
            "[telegram]\nchat_id = 'me'\n\n[weather]\nlatitude = 48.1\nlongitude = 11.5\n",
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
    path.write_text(TELEGRAM + "[weather]\nlatitude = 120.0\nlongitude = 11.5\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="latitude"):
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


def test_the_agent_validates_no_table_it_does_not_own(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        MINIMAL + "\n[broker]\nport = 0\n\n[notifier]\n\n[giveaways]\n\n[addons]\nx = 1\n",
        encoding="utf-8",
    )

    assert load_config(path).telegram.chat_id == 4711


def test_the_agent_owns_its_own_table_and_the_ones_core_leaves_it_until_the_move() -> None:
    assert frozenset({"briefing"}) | UNMOVED["briefing"] == TABLES
    assert not TABLES & CORE_TABLES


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


def test_the_readings_source_names_quantities_rather_than_topics(example_config_path: Path) -> None:
    config = load_config(example_config_path)

    readings = [source for source in config.sources if isinstance(source, ReadingSourceConfig)]

    assert len(readings) == 1
    assert [rule.quantity for rule in readings[0].threshold] == [
        Quantity.TEMPERATURE,
        Quantity.HUMIDITY,
    ]


@pytest.mark.parametrize(
    ("extra", "complaint"),
    [
        pytest.param("topic = 'home/+/health/#'\n", "topic", id="a source naming a topic"),
        pytest.param(
            "\n[[sources.threshold]]\nquantity = 'temperature'\n",
            "needs below, above, or both",
            id="a threshold with no bound",
        ),
        pytest.param(
            "\n[[sources.threshold]]\nquantity = 'temperature'\nbelow = 30.0\nabove = 5.0\n",
            "below has to be under above",
            id="bounds the wrong way round",
        ),
        pytest.param(
            "\n[[sources.threshold]]\nquantity = 'contact'\nabove = 1.0\n",
            "quantity",
            id="a contact takes no threshold",
        ),
    ],
)
def test_a_malformed_readings_source_is_rejected(
    tmp_path: Path, extra: str, complaint: str
) -> None:
    path = tmp_path / "config.toml"
    path.write_text(READINGS + extra, encoding="utf-8")

    with pytest.raises(ConfigError, match=complaint):
        load_config(path)
