from pathlib import Path
from typing import Final

from pydantic import Field, ValidationError

from home_platform.config_file import (
    ChannelName,
    ConfigFileError,
    NotifierTable,
    TelegramTable,
    section,
)
from home_platform.notify.port import NotifyError
from home_platform.profile import Profile
from home_platform.secrets import SecretsError, credentials, declared
from home_platform.validation import complaints

SERVICE: Final = "notifier"
UNIT: Final = "platform-notifier.service"

CREDENTIALS: Final[dict[ChannelName, dict[str, str]]] = {
    ChannelName.TELEGRAM: {"telegram-bot-token": "bot_token"},
}


class TelegramSettings(TelegramTable):
    bot_token: str = Field(min_length=1)
    api_base: str = "https://api.telegram.org"
    timeout_seconds: float = Field(default=15.0, gt=0.0)
    attempts: int = Field(default=3, ge=1, le=10)
    retry_backoff_seconds: float = Field(default=2.0, gt=0.0)


class NotifierSettings(NotifierTable):
    telegram: TelegramSettings | None = None


def notifier_table(config: Path) -> NotifierTable:
    try:
        return section(config, "notifier", NotifierTable)
    except ConfigFileError as error:
        raise NotifyError(str(error)) from error


def granted_for(table: NotifierTable, profile: Profile, env_file: Path | None) -> dict[str, str]:
    names = [name for channel in table.channels for name in CREDENTIALS[channel]]
    try:
        granted = credentials(UNIT, names, profile, env_file)
        missing = [c for c in declared(UNIT, names) if c.name not in granted]
    except SecretsError as error:
        raise NotifyError(str(error)) from error
    if missing:
        stores = ", ".join(
            f"{c.name}, stored as {c.store} ({c.env_key} in development)" for c in missing
        )
        chosen = ", ".join(table.channels)
        raise NotifyError(f"[notifier] channels chooses {chosen}, so {UNIT} needs {stores}")
    return granted


def notifier_settings(
    profile: Profile, config: Path, env_file: Path | None = None
) -> NotifierSettings:
    table = notifier_table(config)
    granted = granted_for(table, profile, env_file)
    values: dict[str, object] = {"channels": table.channels}
    for channel in table.channels:
        own = table.own(channel)
        fields = {field: granted[name] for name, field in CREDENTIALS[channel].items()}
        values[channel.value] = {**(own.model_dump() if own else {}), **fields}
    try:
        return NotifierSettings.model_validate(values)
    except ValidationError as error:
        raise NotifyError(f"platform notifier settings are invalid: {complaints(error)}") from error
