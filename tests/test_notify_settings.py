from __future__ import annotations

from pathlib import Path

import pytest

from home_platform.notify.port import NotifyError
from home_platform.notify.settings import notifier_settings
from home_platform.profile import Profile
from home_platform.secrets import ENV_KEY

TOKEN = "1234567:AAHfakebottokenvalue"
KEYS = ("NOTIFIER_BOT_TOKEN", "PLATFORM_CHAT_ID", "PLATFORM_BOT_TOKEN", ENV_KEY)


@pytest.fixture(autouse=True)
def _unset(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)


def test_a_token_without_a_chat_id_is_refused_without_printing_the_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NOTIFIER_BOT_TOKEN", TOKEN)

    with pytest.raises(NotifyError) as refused:
        notifier_settings(Profile.DEVELOPMENT)

    message = str(refused.value)
    assert "chat_id" in message
    assert TOKEN not in message
    assert TOKEN.split(":")[1] not in message
    assert "input_value" not in message


def test_a_chat_id_that_is_not_a_number_names_only_that_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NOTIFIER_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("PLATFORM_CHAT_ID", "not-a-number")

    with pytest.raises(NotifyError) as refused:
        notifier_settings(Profile.DEVELOPMENT)

    message = str(refused.value)
    assert "chat_id" in message
    assert TOKEN not in message


def test_both_keys_present_load(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOTIFIER_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("PLATFORM_CHAT_ID", "8550882823")

    settings = notifier_settings(Profile.DEVELOPMENT)

    assert settings.bot_token == TOKEN
    assert settings.chat_id == 8550882823


def test_an_env_file_supplies_them(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"NOTIFIER_BOT_TOKEN={TOKEN}\nPLATFORM_CHAT_ID=42\n", encoding="utf-8")

    settings = notifier_settings(Profile.DEVELOPMENT, env_file)

    assert settings.chat_id == 42


def test_the_old_token_key_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLATFORM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("PLATFORM_CHAT_ID", "42")

    with pytest.raises(NotifyError, match="bot_token"):
        notifier_settings(Profile.DEVELOPMENT)


def test_production_takes_the_token_from_its_credential(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "bot-token").write_text(f"{TOKEN}\n", encoding="utf-8")
    (tmp_path / "mqtt-username").write_text("platform", encoding="utf-8")
    (tmp_path / "mqtt-password").write_text("secret", encoding="utf-8")
    monkeypatch.setenv(ENV_KEY, str(tmp_path))
    monkeypatch.setenv("PLATFORM_CHAT_ID", "42")

    assert notifier_settings(Profile.PRODUCTION).bot_token == TOKEN


def test_production_names_a_missing_token_and_where_it_is_stored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_KEY, str(tmp_path))
    monkeypatch.setenv("NOTIFIER_BOT_TOKEN", TOKEN)

    with pytest.raises(NotifyError, match=r"notifier\.telegram-bot-token") as refused:
        notifier_settings(Profile.PRODUCTION)

    assert TOKEN not in str(refused.value)
