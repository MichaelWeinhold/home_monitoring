from pathlib import Path
from typing import Final

from pydantic import Field, ValidationError

from home_platform.bus.topics import Model
from home_platform.notify.port import NotifyError
from home_platform.profile import Profile
from home_platform.secrets import SecretsError, credentials, environment
from home_platform.validation import complaints

SERVICE: Final = "notifier"
UNIT: Final = "platform-notifier.service"

ENV_KEYS: Final = {"PLATFORM_CHAT_ID": "chat_id"}
CREDENTIALS: Final = {"bot-token": "bot_token"}


class NotifierSettings(Model):
    bot_token: str = Field(min_length=1)
    chat_id: int
    api_base: str = "https://api.telegram.org"
    timeout_seconds: float = Field(default=15.0, gt=0.0)
    attempts: int = Field(default=3, ge=1, le=10)
    retry_backoff_seconds: float = Field(default=2.0, gt=0.0)


def notifier_settings(profile: Profile, env_file: Path | None = None) -> NotifierSettings:
    found = environment(env_file)
    values: dict[str, object] = {name: found[key] for key, name in ENV_KEYS.items() if key in found}
    try:
        granted = credentials(UNIT, CREDENTIALS, profile, env_file)
    except SecretsError as error:
        raise NotifyError(str(error)) from error
    values.update({name: granted[key] for key, name in CREDENTIALS.items() if key in granted})
    try:
        return NotifierSettings.model_validate(values)
    except ValidationError as error:
        raise NotifyError(f"platform notifier settings are invalid: {complaints(error)}") from error
