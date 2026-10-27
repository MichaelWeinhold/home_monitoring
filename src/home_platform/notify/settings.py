from pathlib import Path
from typing import Final

from pydantic import Field, ValidationError

from home_platform.config_file import ConfigFileError, NotifierTable, section
from home_platform.notify.port import NotifyError
from home_platform.profile import Profile
from home_platform.secrets import SecretsError, credentials
from home_platform.validation import complaints

SERVICE: Final = "notifier"
UNIT: Final = "platform-notifier.service"

CREDENTIALS: Final = {"bot-token": "bot_token"}


class NotifierSettings(NotifierTable):
    bot_token: str = Field(min_length=1)
    api_base: str = "https://api.telegram.org"
    timeout_seconds: float = Field(default=15.0, gt=0.0)
    attempts: int = Field(default=3, ge=1, le=10)
    retry_backoff_seconds: float = Field(default=2.0, gt=0.0)


def notifier_table(config: Path) -> NotifierTable:
    try:
        return section(config, "notifier", NotifierTable)
    except ConfigFileError as error:
        raise NotifyError(str(error)) from error


def notifier_settings(
    profile: Profile, config: Path, env_file: Path | None = None
) -> NotifierSettings:
    values: dict[str, object] = notifier_table(config).model_dump()
    try:
        granted = credentials(UNIT, CREDENTIALS, profile, env_file)
    except SecretsError as error:
        raise NotifyError(str(error)) from error
    values.update({name: granted[key] for key, name in CREDENTIALS.items() if key in granted})
    try:
        return NotifierSettings.model_validate(values)
    except ValidationError as error:
        raise NotifyError(f"platform notifier settings are invalid: {complaints(error)}") from error
