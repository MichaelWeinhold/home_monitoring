from __future__ import annotations

from pathlib import Path

import pytest

from home_platform.notify.port import NotifyError
from home_platform.notify.settings import notifier_settings

TOKEN = "1234567:AAHfakebottokenvalue"
KEYS = ("PLATFORM_BOT_TOKEN", "PLATFORM_CHAT_ID")


@pytest.fixture(autouse=True)
def _unset(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)


def test_a_token_without_a_chat_id_is_refused_without_printing_the_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PLATFORM_BOT_TOKEN", TOKEN)

    with pytest.raises(NotifyError) as refused:
        notifier_settings()

    message = str(refused.value)
    assert "chat_id" in message
    assert TOKEN not in message
    assert TOKEN.split(":")[1] not in message
    assert "input_value" not in message


def test_a_chat_id_that_is_not_a_number_names_only_that_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PLATFORM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("PLATFORM_CHAT_ID", "not-a-number")

    with pytest.raises(NotifyError) as refused:
        notifier_settings()

    message = str(refused.value)
    assert "chat_id" in message
    assert TOKEN not in message


def test_both_keys_present_load(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLATFORM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("PLATFORM_CHAT_ID", "8550882823")

    settings = notifier_settings()

    assert settings.bot_token == TOKEN
    assert settings.chat_id == 8550882823


def test_an_env_file_supplies_them(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"PLATFORM_BOT_TOKEN={TOKEN}\nPLATFORM_CHAT_ID=42\n", encoding="utf-8")

    settings = notifier_settings(env_file)

    assert settings.chat_id == 42
