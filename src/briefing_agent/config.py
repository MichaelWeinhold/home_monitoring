import os
import tomllib
from datetime import time
from pathlib import Path
from typing import Annotated, Literal

from dotenv import dotenv_values
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from home_platform.bus.contracts import NumericQuantity
from home_platform.profile import Profile, layout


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


class LLMRoute(Section):
    task: str
    providers: list[str] = Field(min_length=1)


class LLMBudget(Section):
    eur_per_day: float | None = Field(default=None, ge=0.0)
    requests_per_day: int | None = Field(default=None, ge=0)


class LLMConfig(Section):
    default_task: str = "triage"
    route: list[LLMRoute] = Field(default_factory=list)
    budget: dict[str, LLMBudget] = Field(default_factory=dict)

    def providers_for(self, task: str) -> list[str]:
        for route in self.route:
            if route.task == task:
                return list(route.providers)
        return []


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
    sources: list[SourceConfig] = Field(default_factory=list)
    triage: TriageConfig = Field(default_factory=TriageConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    drafts: DraftsConfig = Field(default_factory=DraftsConfig)
    tasks: TasksConfig = Field(default_factory=TasksConfig)
    knowledge: KnowledgeConfig = Field(default_factory=KnowledgeConfig)

    def enabled_sources(self) -> list[SourceConfig]:
        return [source for source in self.sources if source.enabled]

    def state_path(self, profile: Profile) -> Path:
        return self.general.state_db or layout(profile).state / "state.db"


class Secrets(Section):
    telegram_bot_token: str = Field(min_length=1)
    telegram_chat_id: int
    anthropic_api_key: str | None = None
    gemini_api_key: str | None = None
    ollama_host: str | None = None
    google_client_id: str | None = None
    google_client_secret: str | None = None
    ms_client_id: str | None = None
    ms_tenant_id: str = "consumers"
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
    if not path.is_file():
        raise ConfigError(f"{path} does not exist — copy config.example.toml to config.toml")
    try:
        document = tomllib.loads(path.read_bytes().decode("utf-8-sig"))
    except UnicodeDecodeError as error:
        raise ConfigError(f"{path} is not UTF-8: {error}") from error
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path} is not valid TOML: {error}") from error
    try:
        return Config.model_validate(document)
    except ValidationError as error:
        raise ConfigError(_describe(error, str(path))) from error


def load_secrets(env_file: Path | None = None) -> Secrets:
    names = {name.upper(): name for name in Secrets.model_fields}
    values: dict[str, str] = {}
    if env_file is not None and env_file.is_file():
        for key, value in dotenv_values(env_file).items():
            if key in names and value is not None:
                values[names[key]] = value
    for key, value in os.environ.items():
        if key in names:
            values[names[key]] = value
    try:
        return Secrets.model_validate(values)
    except ValidationError as error:
        raise ConfigError(_describe(error, str(env_file or "environment"))) from error
