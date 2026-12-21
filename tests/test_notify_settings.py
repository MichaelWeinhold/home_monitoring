from __future__ import annotations

from pathlib import Path

import pytest

from home_platform.config_file import ChannelName
from home_platform.notify.port import NotifyError
from home_platform.notify.settings import notifier_settings
from home_platform.profile import Profile
from home_platform.secrets import ENV_KEY

TOKEN = "1234567:AAHfakebottokenvalue"
KEY = "NOTIFIER_TELEGRAM_BOT_TOKEN"
KEYS = (KEY, "NOTIFIER_BOT_TOKEN", "PLATFORM_CHAT_ID", "PLATFORM_BOT_TOKEN", ENV_KEY)
CHOSEN = "[notifier]\nchannels = ['telegram']\n\n"
TABLE = f"{CHOSEN}[notifier.telegram]\nchat_id = 42\n"


@pytest.fixture(autouse=True)
def _unset(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)


def config(tmp_path: Path, body: str = TABLE) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(body, encoding="utf-8")
    return path


def test_a_token_without_a_chat_id_is_refused_without_printing_the_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KEY, TOKEN)

    with pytest.raises(NotifyError) as refused:
        notifier_settings(Profile.DEVELOPMENT, config(tmp_path, f"{CHOSEN}[notifier.telegram]\n"))

    message = str(refused.value)
    assert "chat_id" in message
    assert TOKEN not in message
    assert TOKEN.split(":")[1] not in message
    assert "input_value" not in message


def test_a_chat_id_that_is_not_a_number_names_only_that_field(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KEY, TOKEN)

    with pytest.raises(NotifyError) as refused:
        notifier_settings(
            Profile.DEVELOPMENT,
            config(tmp_path, f"{CHOSEN}[notifier.telegram]\nchat_id = 'not-a-number'\n"),
        )

    message = str(refused.value)
    assert "chat_id" in message
    assert TOKEN not in message


def test_a_chosen_channel_without_its_token_is_refused_by_name_and_store(tmp_path: Path) -> None:
    with pytest.raises(NotifyError) as refused:
        notifier_settings(Profile.DEVELOPMENT, config(tmp_path))

    message = str(refused.value)
    assert "chooses telegram" in message
    assert "notifier.telegram-bot-token" in message
    assert KEY in message
    assert "42" not in message


def test_both_load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY, TOKEN)

    settings = notifier_settings(
        Profile.DEVELOPMENT,
        config(tmp_path, f"{CHOSEN}[notifier.telegram]\nchat_id = 8550882823\n"),
    )

    assert settings.channels == (ChannelName.TELEGRAM,)
    assert settings.telegram is not None
    assert settings.telegram.bot_token == TOKEN
    assert settings.telegram.chat_id == 8550882823


def test_an_env_file_supplies_the_token(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"{KEY}={TOKEN}\n", encoding="utf-8")

    settings = notifier_settings(Profile.DEVELOPMENT, config(tmp_path), env_file)

    assert settings.telegram is not None
    assert settings.telegram.bot_token == TOKEN


def test_a_chat_id_in_the_environment_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KEY, TOKEN)
    monkeypatch.setenv("PLATFORM_CHAT_ID", "7")

    settings = notifier_settings(Profile.DEVELOPMENT, config(tmp_path))

    assert settings.telegram is not None
    assert settings.telegram.chat_id == 42


def test_a_missing_config_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(NotifyError, match="does not exist"):
        notifier_settings(Profile.DEVELOPMENT, tmp_path / "absent.toml")


@pytest.mark.parametrize("old", ["PLATFORM_BOT_TOKEN", "NOTIFIER_BOT_TOKEN"])
def test_an_old_token_key_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, old: str
) -> None:
    monkeypatch.setenv(old, TOKEN)

    with pytest.raises(NotifyError, match=KEY):
        notifier_settings(Profile.DEVELOPMENT, config(tmp_path))


def test_a_chat_id_left_under_notifier_itself_is_refused(tmp_path: Path) -> None:
    with pytest.raises(NotifyError, match="chat_id"):
        notifier_settings(Profile.DEVELOPMENT, config(tmp_path, "[notifier]\nchat_id = 42\n"))


def test_production_takes_the_token_from_its_credential(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    granted = tmp_path / "credentials"
    granted.mkdir()
    (granted / "telegram-bot-token").write_text(f"{TOKEN}\n", encoding="utf-8")
    monkeypatch.setenv(ENV_KEY, str(granted))

    settings = notifier_settings(Profile.PRODUCTION, config(tmp_path))

    assert settings.telegram is not None
    assert settings.telegram.bot_token == TOKEN


def test_production_names_a_missing_token_and_where_it_is_stored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    granted = tmp_path / "credentials"
    granted.mkdir()
    monkeypatch.setenv(ENV_KEY, str(granted))
    monkeypatch.setenv(KEY, TOKEN)

    with pytest.raises(NotifyError, match=r"notifier\.telegram-bot-token") as refused:
        notifier_settings(Profile.PRODUCTION, config(tmp_path))

    assert TOKEN not in str(refused.value)
