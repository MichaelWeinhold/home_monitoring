from datetime import time
from pathlib import Path
from typing import Annotated, Final, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from home_platform.bus.contracts import NumericQuantity
from home_platform.config_file import ConfigFileError, SleepTable, document, section
from home_platform.llm.settings import LLMConfig
from home_platform.profile import Profile, layout
from home_platform.registry import AGENT_UNIT, BY_NAME
from home_platform.secrets import SecretsError, credentials

UNIT: Final = "briefing-agent.service"
CREDENTIALS: Final = tuple(credential.name for credential in BY_NAME[UNIT].credentials)


class ConfigError(RuntimeError):
    pass


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GeneralConfig(Section):
    timezone: str = "Europe/Berlin"
    locale: str = "de-DE"
    state_db: Path | None = None


class BriefingConfig(Section):
    send_at: time = time(hour=6, minute=45)
    include_weather: bool = True
    include_calendar: bool = True
    include_waiting_on: bool = True
    max_tasks_shown: int = Field(default=7, ge=1, le=50)


class WeatherConfig(Section):
    provider: Literal["open-meteo"] = "open-meteo"
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)


class TelegramConfig(Section):
    chat_id: int


class SourceBase(Section):
    name: str
    enabled: bool = True


class GmailSourceConfig(SourceBase):
    type: Literal["gmail"]
    include_labels: list[str] = Field(default_factory=lambda: ["INBOX"])
    exclude_labels: list[str] = Field(default_factory=list)
    lookback_hours: int = Field(default=24, ge=1)


class GraphSourceConfig(SourceBase):
    type: Literal["microsoft_graph"]
    folders: list[str] = Field(default_factory=lambda: ["Inbox"])
    lookback_hours: int = Field(default=24, ge=1)


class GoogleCalendarSourceConfig(SourceBase):
    type: Literal["google_calendar"]
    horizon_days: int = Field(default=2, ge=1)


class ReadingThreshold(Section):
    quantity: NumericQuantity
    below: float | None = None
    above: float | None = None

    @model_validator(mode="after")
    def bounds_are_usable(self) -> "ReadingThreshold":
        if self.below is None and self.above is None:
            raise ValueError("needs below, above, or both")
        if self.below is not None and self.above is not None and self.below >= self.above:
            raise ValueError("below has to be under above")
        return self


class ReadingSourceConfig(SourceBase):
    type: Literal["readings"]
    threshold: list[ReadingThreshold] = Field(default_factory=list)


SourceConfig = Annotated[
    GmailSourceConfig | GraphSourceConfig | GoogleCalendarSourceConfig | ReadingSourceConfig,
    Field(discriminator="type"),
]


class TriageConfig(Section):
    always_important_senders: list[str] = Field(default_factory=list)
    never_important_senders: list[str] = Field(default_factory=list)
    drop_if_list_unsubscribe: bool = True


class StyleRule(Section):
    match_domain: str
    style: str


class SendingConfig(Section):
    allow_send_from_telegram: bool = True
    recipients_must_be_thread_participants: bool = True
    require_confirm_tap: bool = True


class DraftsConfig(Section):
    default_style: str = "styles/neutral-de.md"
    style_rule: list[StyleRule] = Field(default_factory=list)
    sending: SendingConfig = Field(default_factory=SendingConfig)


class WaitingOnConfig(Section):
    enabled: bool = True
    nudge_after_days: int = Field(default=4, ge=1)


class TasksConfig(Section):
    backend: Literal["sqlite"] = "sqlite"
    waiting_on: WaitingOnConfig = Field(default_factory=WaitingOnConfig)


class KnowledgeConfig(Section):
    backend: Literal["null"] = "null"


class Config(Section):
    general: GeneralConfig = Field(default_factory=GeneralConfig)
    briefing: BriefingConfig = Field(default_factory=BriefingConfig)
    weather: WeatherConfig
    telegram: TelegramConfig
    sources: list[SourceConfig] = Field(default_factory=list)
    triage: TriageConfig = Field(default_factory=TriageConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    drafts: DraftsConfig = Field(default_factory=DraftsConfig)
    tasks: TasksConfig = Field(default_factory=TasksConfig)
    knowledge: KnowledgeConfig = Field(default_factory=KnowledgeConfig)

    def enabled_sources(self) -> list[SourceConfig]:
        return [source for source in self.sources if source.enabled]

    def state_path(self, profile: Profile) -> Path:
        return self.general.state_db or layout(profile).state(AGENT_UNIT) / "state.db"


TABLES: Final = frozenset(Config.model_fields)


class Secrets(Section):
    telegram_bot_token: str = Field(min_length=1)
    anthropic_api_key: str | None = None
    claude_oauth_token: str | None = None
    gemini_api_key: str | None = None
    google_client_id: str | None = None
    google_client_secret: str | None = None
    ms_client_id: str | None = None
    token_encryption_key: str | None = None

    @field_validator("*", mode="before")
    @classmethod
    def blank_is_missing(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value


def _describe(error: ValidationError, origin: str) -> str:
    lines = [f"{origin} is invalid:"]
    for detail in error.errors(include_url=False, include_input=False):
        location = ".".join(str(part) for part in detail["loc"]) or "<root>"
        lines.append(f"  {location}: {detail['msg']}")
    return "\n".join(lines)


def load_config(path: Path) -> Config:
    try:
        found = document(path)
    except ConfigFileError as error:
        raise ConfigError(str(error)) from error
    try:
        return Config.model_validate({k: v for k, v in found.items() if k in TABLES})
    except ValidationError as error:
        raise ConfigError(_describe(error, str(path))) from error


def kept_awake(path: Path, config: Config) -> time:
    try:
        awake = section(path, "sleep", SleepTable).awake_at
    except ConfigFileError as error:
        raise ConfigError(str(error)) from error
    sent = config.briefing.send_at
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
        raise ConfigError(_describe(error, "the agent's secrets")) from error
