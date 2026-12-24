from pathlib import Path
from typing import Final, Self

from pydantic import Field, ValidationError, model_validator

from home_platform.addons import known
from home_platform.bus.topics import BusError
from home_platform.config_file import BrokerTable, ConfigFileError, section
from home_platform.profile import Profile
from home_platform.secrets import SecretsError, credentials
from home_platform.validation import complaints

CREDENTIAL: Final = "mqtt-password"
CREDENTIALS: Final = (CREDENTIAL,)


class BrokerSettings(BrokerTable):
    identifier: str = Field(min_length=1, max_length=64)
    username: str | None = None
    password: str | None = None
    keepalive: int = Field(default=60, ge=1)
    connect_timeout_seconds: float = Field(default=10.0, gt=0.0)
    reconnect_min_seconds: float = Field(default=1.0, gt=0.0)
    reconnect_max_seconds: float = Field(default=60.0, gt=0.0)

    @property
    def is_anonymous(self) -> bool:
        return self.username is None

    @model_validator(mode="after")
    def credential_is_whole(self) -> Self:
        if (self.username is None) != (self.password is None):
            raise ValueError("a broker account has both a username and a password, or neither")
        return self


def broker_table(config: Path | None = None) -> BrokerTable:
    if config is None:
        return BrokerTable()
    try:
        return section(config, "broker", BrokerTable)
    except ConfigFileError as error:
        raise BusError(str(error)) from error


def account(unit: str) -> str:
    registered = known().by_name.get(unit)
    if registered is None or registered.bus is None:
        raise BusError(f"{unit} has no bus name in the registry, so it has no broker account")
    return registered.bus


def broker_settings(
    identifier: str,
    profile: Profile,
    unit: str,
    *,
    config: Path | None = None,
    env_file: Path | None = None,
) -> BrokerSettings:
    username = account(unit)
    values: dict[str, object] = {"identifier": identifier, **broker_table(config).model_dump()}
    try:
        granted = credentials(unit, CREDENTIALS, profile, env_file)
    except SecretsError as error:
        raise BusError(str(error)) from error
    if CREDENTIAL in granted:
        values.update(username=username, password=granted[CREDENTIAL])
    try:
        return BrokerSettings.model_validate(values)
    except ValidationError as error:
        raise BusError(f"broker settings are invalid: {complaints(error)}") from error
