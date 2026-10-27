import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from home_platform.validation import complaints


class ConfigFileError(RuntimeError):
    pass


class Table(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class BrokerTable(Table):
    host: str = Field(default="localhost", min_length=1)
    port: int = Field(default=1883, ge=1, le=65535)


class NotifierTable(Table):
    chat_id: int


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
