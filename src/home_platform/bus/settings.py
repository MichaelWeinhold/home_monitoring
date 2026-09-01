import os
from collections.abc import Mapping
from pathlib import Path
from typing import Final

from dotenv import dotenv_values
from pydantic import Field, ValidationError

from home_platform.bus.topics import BusError, Model

ENV_KEYS: Final = {
    "MQTT_HOST": "host",
    "MQTT_PORT": "port",
    "MQTT_USERNAME": "username",
    "MQTT_PASSWORD": "password",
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


def broker_settings(identifier: str, env_file: Path | None = None) -> BrokerSettings:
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
        return BrokerSettings.model_validate(values)
    except ValidationError as error:
        raise BusError(f"broker settings are invalid: {error}") from error
