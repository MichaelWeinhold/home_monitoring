from pathlib import Path
from typing import Final, Self

from pydantic import Field, ValidationError, model_validator

from home_platform.bus.topics import BusError, Model
from home_platform.profile import Profile
from home_platform.secrets import SecretsError, credentials, environment
from home_platform.validation import complaints

ENV_KEYS: Final = {
    "MQTT_HOST": "host",
    "MQTT_PORT": "port",
}
CREDENTIALS: Final = {
    "mqtt-username": "username",
    "mqtt-password": "password",
}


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
            missing = "mqtt-password" if self.password is None else "mqtt-username"
            raise ValueError(
                f"the credential {missing} is not set, and a broker account is both or neither"
            )
        return self


def broker_settings(
    identifier: str, profile: Profile, unit: str, env_file: Path | None = None
) -> BrokerSettings:
    values: dict[str, object] = {"identifier": identifier}
    found = environment(env_file)
    values.update({name: found[key] for key, name in ENV_KEYS.items() if key in found})
    try:
        granted = credentials(unit, CREDENTIALS, profile, env_file)
    except SecretsError as error:
        raise BusError(str(error)) from error
    values.update({name: granted[key] for key, name in CREDENTIALS.items() if key in granted})
    try:
        return BrokerSettings.model_validate(values)
    except ValidationError as error:
        raise BusError(f"broker settings are invalid: {complaints(error)}") from error
