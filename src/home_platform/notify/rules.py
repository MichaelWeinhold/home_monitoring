import json
from enum import StrEnum
from pathlib import Path
from typing import Final

from pydantic import BaseModel, ConfigDict, ValidationError, field_serializer, field_validator

from home_platform.journal.records import Priority, severity
from home_platform.logging import get_logger
from home_platform.profile import Profile, layout
from home_platform.registry import UI_UNIT
from home_platform.validation import complaints

FILENAME: Final = "notification-rules.json"

log: Final = get_logger("home_platform.notify")


class RulesError(RuntimeError):
    pass


class RulesMissingError(RulesError):
    pass


class Rule(StrEnum):
    LOG_LEVEL = "log_level"
    RESTARTS = "restarts"
    TIMERS = "timers"
    BOOT_UNEXPECTED = "boot_unexpected"
    BOOT_POWER_LOSS = "boot_power_loss"
    STORAGE_FORECAST = "storage_forecast"
    SENSOR_THRESHOLD = "sensor_threshold"
    SENSOR_CONTACT = "sensor_contact"

    @property
    def label(self) -> str:
        return LABELS[self]


RULES: Final = tuple(Rule)
LABELS: Final = {
    Rule.LOG_LEVEL: "A log line at the chosen level or worse",
    Rule.RESTARTS: "A platform service restarting on its own",
    Rule.TIMERS: "A platform timer that stops firing",
    Rule.BOOT_UNEXPECTED: "The Pi came back from a crash or reset",
    Rule.BOOT_POWER_LOSS: "The Pi came back from a power loss",
    Rule.STORAGE_FORECAST: "The storage forecast says the card fills within two weeks",
    Rule.SENSOR_THRESHOLD: "A sensor reading crosses its threshold or comes back",
    Rule.SENSOR_CONTACT: "A door or window contact opens or closes",
}
OFF: Final = frozenset({Rule.BOOT_POWER_LOSS, Rule.SENSOR_CONTACT})
DEFAULT: Final = tuple(rule for rule in RULES if rule not in OFF)


class Rules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    level: Priority = Priority.CRITICAL
    allowed: tuple[Rule, ...] = DEFAULT

    @field_validator("level", mode="before")
    @classmethod
    def level_by_name(cls, value: object) -> Priority:
        return severity(value)

    @field_validator("allowed")
    @classmethod
    def distinct(cls, value: tuple[Rule, ...]) -> tuple[Rule, ...]:
        if len(set(value)) != len(value):
            raise ValueError("names a rule twice")
        return tuple(rule for rule in RULES if rule in value)

    @field_serializer("level")
    def by_name(self, value: Priority) -> str:
        return value.name.lower()

    def permits(self, rule: Rule) -> bool:
        return rule in self.allowed

    def notifies(self, priority: Priority) -> bool:
        return self.permits(Rule.LOG_LEVEL) and priority <= self.level


def path(profile: Profile) -> Path:
    return layout(profile).state(UI_UNIT) / FILENAME


def read(file: Path) -> Rules:
    try:
        document = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise RulesMissingError(f"{file} does not exist") from error
    except (OSError, UnicodeDecodeError) as error:
        raise RulesError(f"{file} could not be read: {error}") from error
    except json.JSONDecodeError as error:
        raise RulesError(f"{file} is not JSON: {error.msg}") from error
    try:
        return Rules.model_validate(document)
    except ValidationError as error:
        raise RulesError(f"{file} was refused: {complaints(error)}") from error


def loaded(file: Path) -> Rules:
    try:
        return read(file)
    except RulesMissingError:
        return Rules()
    except RulesError as error:
        log.error("the stored notification rules could not be read", reason=str(error))
        return Rules()


def load(profile: Profile) -> Rules:
    return loaded(path(profile))


def write(file: Path, rules: Rules) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    staged = file.with_name(f"{file.name}.new")
    staged.write_text(f"{rules.model_dump_json(indent=2)}\n", encoding="utf-8")
    staged.replace(file)


def save(profile: Profile, rules: Rules) -> None:
    write(path(profile), rules)
