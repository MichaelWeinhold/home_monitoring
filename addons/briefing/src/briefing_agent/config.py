from datetime import time
from pathlib import Path
from typing import Final, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)

from briefing_agent.addon import UNIT as AGENT_UNIT
from home_llm.settings import LLMConfig
from home_platform.config_file import ConfigFileError, SleepTable, document, section
from home_platform.profile import Profile
from home_platform.secrets import SecretsError, credentials
from home_platform.validation import complaints

UNIT: Final = AGENT_UNIT.name
CREDENTIALS: Final = tuple(credential.name for credential in AGENT_UNIT.credentials)


class ConfigError(RuntimeError):
    pass


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GeneralConfig(Section):
    timezone: str = "Europe/Berlin"
    locale: str = "de-DE"


class WeatherConfig(Section):
    provider: Literal["open-meteo"] = "open-meteo"
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)


class TelegramConfig(Section):
    chat_id: int


class Config(Section):
    send_at: time = time(hour=6, minute=45)
    include_weather: bool = True
    general: GeneralConfig = Field(default_factory=GeneralConfig)
    weather: WeatherConfig
    telegram: TelegramConfig
    llm: LLMConfig = Field(default_factory=LLMConfig)


TABLE: Final = "briefing"


class Secrets(Section):
    telegram_bot_token: str = Field(min_length=1)
    claude_oauth_token: str | None = None

    @field_validator("*", mode="before")
    @classmethod
    def blank_is_missing(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value


def load_config(path: Path) -> Config:
    try:
        found = document(path)
    except ConfigFileError as error:
        raise ConfigError(str(error)) from error
    table = found.get(TABLE, {})
    if not isinstance(table, dict):
        raise ConfigError(f"[{TABLE}] in {path} is not a table")
    try:
        return Config.model_validate(table)
    except ValidationError as error:
        raise ConfigError(f"[{TABLE}] in {path} is invalid: {complaints(error)}") from None


def kept_awake(path: Path, config: Config) -> time:
    try:
        awake = section(path, "sleep", SleepTable).awake_at
    except ConfigFileError as error:
        raise ConfigError(str(error)) from error
    sent = config.send_at
    if sent not in awake:
        raise ConfigError(
            f"[briefing] send_at {sent.isoformat(timespec='minutes')} is not in [sleep] "
            f"awake_at in {path}, so the Pi may sleep through the briefing — add it there"
        )
    return sent


def load_secrets(profile: Profile, env_file: Path | None = None) -> Secrets:
    try:
        granted = credentials(UNIT, CREDENTIALS, profile, env_file)
    except SecretsError as error:
        raise ConfigError(str(error)) from error
    values = {key.replace("-", "_"): value for key, value in granted.items()}
    try:
        return Secrets.model_validate(values)
    except ValidationError as error:
        raise ConfigError(f"the agent's secrets are invalid: {complaints(error)}") from None
