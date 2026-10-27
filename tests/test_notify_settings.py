from __future__ import annotations

from pathlib import Path

import pytest

from home_platform.notify.port import NotifyError
from home_platform.notify.settings import notifier_settings
from home_platform.profile import Profile
from home_platform.secrets import ENV_KEY

TOKEN = "1234567:AAHfakebottokenvalue"
KEYS = ("NOTIFIER_BOT_TOKEN", "PLATFORM_CHAT_ID", "PLATFORM_BOT_TOKEN", ENV_KEY)
TABLE = "[notifier]\nchat_id = 42\n"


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
    monkeypatch.setenv("NOTIFIER_BOT_TOKEN", TOKEN)

    with pytest.raises(NotifyError) as refused:
        notifier_settings(Profile.DEVELOPMENT, config(tmp_path, "[notifier]\n"))

    message = str(refused.value)
    assert "chat_id" in message
    assert TOKEN not in message
    assert TOKEN.split(":")[1] not in message
    assert "input_value" not in message


def test_a_chat_id_that_is_not_a_number_names_only_that_field(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NOTIFIER_BOT_TOKEN", TOKEN)

    with pytest.raises(NotifyError) as refused:
        notifier_settings(
            Profile.DEVELOPMENT, config(tmp_path, "[notifier]\nchat_id = 'not-a-number'\n")
        )

    message = str(refused.value)
    assert "chat_id" in message
    assert TOKEN not in message


def test_a_missing_token_is_refused_without_printing_the_chat_id(tmp_path: Path) -> None:
    with pytest.raises(NotifyError, match="bot_token") as refused:
        notifier_settings(Profile.DEVELOPMENT, config(tmp_path))

    assert "input_value" not in str(refused.value)


def test_both_load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOTIFIER_BOT_TOKEN", TOKEN)

    settings = notifier_settings(
        Profile.DEVELOPMENT, config(tmp_path, "[notifier]\nchat_id = 8550882823\n")
    )

    assert settings.bot_token == TOKEN
    assert settings.chat_id == 8550882823


def test_an_env_file_supplies_the_token(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"NOTIFIER_BOT_TOKEN={TOKEN}\n", encoding="utf-8")

    settings = notifier_settings(Profile.DEVELOPMENT, config(tmp_path), env_file)

    assert settings.bot_token == TOKEN


def test_a_chat_id_in_the_environment_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NOTIFIER_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("PLATFORM_CHAT_ID", "7")

    assert notifier_settings(Profile.DEVELOPMENT, config(tmp_path)).chat_id == 42


def test_a_missing_config_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(NotifyError, match="does not exist"):
        notifier_settings(Profile.DEVELOPMENT, tmp_path / "absent.toml")


def test_the_old_token_key_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLATFORM_BOT_TOKEN", TOKEN)

    with pytest.raises(NotifyError, match="bot_token"):
        notifier_settings(Profile.DEVELOPMENT, config(tmp_path))


def test_production_takes_the_token_from_its_credential(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    granted = tmp_path / "credentials"
    granted.mkdir()
    (granted / "bot-token").write_text(f"{TOKEN}\n", encoding="utf-8")
    monkeypatch.setenv(ENV_KEY, str(granted))

    assert notifier_settings(Profile.PRODUCTION, config(tmp_path)).bot_token == TOKEN


def test_production_names_a_missing_token_and_where_it_is_stored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    granted = tmp_path / "credentials"
    granted.mkdir()
    monkeypatch.setenv(ENV_KEY, str(granted))
    monkeypatch.setenv("NOTIFIER_BOT_TOKEN", TOKEN)

    with pytest.raises(NotifyError, match=r"notifier\.telegram-bot-token") as refused:
        notifier_settings(Profile.PRODUCTION, config(tmp_path))

    assert TOKEN not in str(refused.value)
