import os
from collections.abc import Mapping
from pathlib import Path
from typing import Final, Self

from dotenv import dotenv_values
from pydantic import Field, ValidationError, model_validator

from home_platform.bus.topics import BusError, Model
from home_platform.profile import Profile

ENV_KEYS: Final = {
    "MQTT_HOST": "host",
    "MQTT_PORT": "port",
    "MQTT_USERNAME": "username",
    "MQTT_PASSWORD": "password",
}
CREDENTIAL_KEYS: Final = ("MQTT_USERNAME", "MQTT_PASSWORD")


class BrokerSettings(Model):
    identifier: str = Field(min_length=1, max_length=64)
    host: str = Field(default="localhost", min_length=1)
    port: int = Field(default=1883, ge=1, le=65535)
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
            missing = CREDENTIAL_KEYS[1] if self.password is None else CREDENTIAL_KEYS[0]
            raise ValueError(f"{missing} is not set, and a broker account is both or neither")
        return self


def complaints(error: ValidationError) -> str:
    found = []
    for item in error.errors(include_url=False, include_input=False):
        where = ".".join(str(part) for part in item["loc"])
        message = item["msg"].removeprefix("Value error, ")
        found.append(f"{where}: {message}" if where else message)
    return "; ".join(found)


def broker_settings(
    identifier: str, profile: Profile, env_file: Path | None = None
) -> BrokerSettings:
    values: dict[str, object] = {"identifier": identifier}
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
        settings = BrokerSettings.model_validate(values)
    except ValidationError as error:
        raise BusError(f"broker settings are invalid: {complaints(error)}") from error
    if profile.is_production and settings.is_anonymous:
        where = env_file if env_file is not None else "the environment"
        raise BusError(
            f"the broker credential is required under the {profile} profile: set "
            f"{CREDENTIAL_KEYS[0]} and {CREDENTIAL_KEYS[1]} in {where}"
        )
    return settings
