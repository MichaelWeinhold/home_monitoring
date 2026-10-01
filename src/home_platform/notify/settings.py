import os
from collections.abc import Mapping
from pathlib import Path
from typing import Final

from dotenv import dotenv_values
from pydantic import Field, ValidationError

from home_platform.bus.topics import Model
from home_platform.notify.port import NotifyError
from home_platform.validation import complaints

SERVICE: Final = "notifier"

ENV_KEYS: Final = {
    "PLATFORM_BOT_TOKEN": "bot_token",
    "PLATFORM_CHAT_ID": "chat_id",
}


class NotifierSettings(Model):
    bot_token: str = Field(min_length=1)
    chat_id: int
    api_base: str = "https://api.telegram.org"
    timeout_seconds: float = Field(default=15.0, gt=0.0)
    attempts: int = Field(default=3, ge=1, le=10)
    retry_backoff_seconds: float = Field(default=2.0, gt=0.0)


def notifier_settings(env_file: Path | None = None) -> NotifierSettings:
    values: dict[str, object] = {}
    sources: list[Mapping[str, str | None]] = []
    if env_file is not None and env_file.is_file():
        sources.append(dotenv_values(env_file))
    sources.append(os.environ)
    for source in sources:
        for key, name in ENV_KEYS.items():
            value = source.get(key)
            if value:
                values[name] = value
    try:
        return NotifierSettings.model_validate(values)
    except ValidationError as error:
        raise NotifyError(f"platform notifier settings are invalid: {complaints(error)}") from error
