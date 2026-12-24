import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import time
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Final, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, model_validator

from home_platform.bus.contracts import NumericQuantity
from home_platform.validation import complaints


class ConfigFileError(RuntimeError):
    pass


class Table(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class BrokerTable(Table):
    host: str = Field(default="localhost", min_length=1)
    port: int = Field(default=1883, ge=1, le=65535)


class ChannelName(StrEnum):
    TELEGRAM = "telegram"


class TelegramTable(Table):
    chat_id: int


class NotifierTable(Table):
    channels: tuple[ChannelName, ...] = Field(min_length=1)
    telegram: TelegramTable | None = None

    @model_validator(mode="after")
    def chosen_once_each_with_its_table(self) -> Self:
        repeated = sorted({name for name in self.channels if self.channels.count(name) > 1})
        if repeated:
            raise ValueError(f"channels names {', '.join(repeated)} more than once")
        missing = [name for name in self.channels if self.own(name) is None]
        if missing:
            absent = ", ".join(f"[notifier.{name}]" for name in missing)
            raise ValueError(f"channels chooses {', '.join(missing)} without {absent}")
        return self

    def own(self, name: ChannelName) -> Table | None:
        tables: dict[ChannelName, Table | None] = {ChannelName.TELEGRAM: self.telegram}
        return tables[name]


def document(path: Path) -> dict[str, object]:
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except FileNotFoundError:
        raise ConfigFileError(
            f"{path} does not exist — copy config.example.toml to config.toml"
        ) from None
    except OSError as error:
        raise ConfigFileError(f"{path} could not be read: {error.strerror}") from None
    except UnicodeDecodeError as error:
        raise ConfigFileError(f"{path} is not UTF-8: {error}") from error
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigFileError(f"{path} is not valid TOML: {error}") from error


def section[T: Table](path: Path, name: str, model: type[T]) -> T:
    found = document(path).get(name, {})
    if not isinstance(found, dict):
        raise ConfigFileError(f"{path} has a {name} that is not a table")
    try:
        return model.model_validate(found)
    except ValidationError as error:
        raise ConfigFileError(f"[{name}] in {path} is invalid: {complaints(error)}") from error


type AddonName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,31}$")]


class AddonsTable(Table):
    enabled: tuple[AddonName, ...] = ()

    @model_validator(mode="after")
    def named_once_each(self) -> Self:
        repeated = sorted({name for name in self.enabled if self.enabled.count(name) > 1})
        if repeated:
            raise ValueError(f"enabled names {', '.join(repeated)} more than once")
        return self


def local_minute(value: time) -> time:
    if value.tzinfo is not None or value.second or value.microsecond:
        raise ValueError("is a local time of day, to the minute")
    return value


type LocalMinute = Annotated[time, AfterValidator(local_minute)]


class SleepTable(Table):
    awake_at: tuple[LocalMinute, ...] = Field(default=(), max_length=24)

    @model_validator(mode="after")
    def named_once_each(self) -> Self:
        if len(set(self.awake_at)) != len(self.awake_at):
            raise ValueError("awake_at names a time more than once")
        return self


class ReadingThreshold(Table):
    quantity: NumericQuantity
    below: float | None = None
    above: float | None = None

    @model_validator(mode="after")
    def bounds_are_usable(self) -> Self:
        if self.below is None and self.above is None:
            raise ValueError("needs below, above, or both")
        if self.below is not None and self.above is not None and self.below >= self.above:
            raise ValueError("below has to be under above")
        return self


class ReadingsTable(Table):
    threshold: tuple[ReadingThreshold, ...] = ()

    @model_validator(mode="after")
    def one_per_quantity(self) -> Self:
        named = [rule.quantity for rule in self.threshold]
        repeated = sorted({str(quantity) for quantity in named if named.count(quantity) > 1})
        if repeated:
            raise ValueError(f"threshold names {', '.join(repeated)} more than once")
        return self


class CoreTables(Table):
    addons: AddonsTable = Field(default_factory=AddonsTable)
    broker: BrokerTable = Field(default_factory=BrokerTable)
    notifier: NotifierTable | None = None
    readings: ReadingsTable = Field(default_factory=ReadingsTable)
    sleep: SleepTable = Field(default_factory=SleepTable)


CORE: Final = "core"
CORE_TABLES: Final = frozenset(CoreTables.model_fields)


@dataclass(frozen=True)
class Ownership:
    core: CoreTables
    owners: Mapping[str, str]


def owner(name: str, enabled: tuple[str, ...]) -> str | None:
    if name in CORE_TABLES:
        return CORE
    if name in enabled:
        return name
    return None


def ownership(path: Path) -> Ownership:
    found = document(path)
    try:
        core = CoreTables.model_validate({k: v for k, v in found.items() if k in CORE_TABLES})
    except ValidationError as error:
        raise ConfigFileError(f"{path} has an invalid core table: {complaints(error)}") from error
    owners = {name: owner(name, core.addons.enabled) for name in sorted(found)}
    orphans = [f"[{name}]" for name, owned in owners.items() if owned is None]
    if orphans:
        raise ConfigFileError(
            f"{path} has {'; '.join(orphans)} — a table neither core nor an enabled add-on "
            "owns. Core owns [addons], [broker], [notifier], [readings] and [sleep]; an add-on "
            "owns the table named after it once [addons] enabled names it"
        )
    return Ownership(core, {name: owned for name, owned in owners.items() if owned is not None})
