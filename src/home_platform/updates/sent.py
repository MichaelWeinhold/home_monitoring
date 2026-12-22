import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Final

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from home_platform.profile import Profile, layout
from home_platform.registry import UPDATES_UNIT
from home_platform.updates.state import Reason
from home_platform.validation import complaints

FILENAME: Final = "updates-sent.json"
REMIND_AFTER: Final = timedelta(days=7)


class SentError(RuntimeError):
    pass


class SentMissingError(SentError):
    pass


class UnwritableError(SentError):
    pass


class Sent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reasons: frozenset[Reason] = Field(max_length=len(Reason))
    at: AwareDatetime


def path(profile: Profile) -> Path:
    return layout(profile).state(UPDATES_UNIT) / FILENAME


def read(file: Path, now: datetime) -> Sent:
    try:
        document = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise SentMissingError(f"{file} does not exist") from error
    except (OSError, UnicodeDecodeError) as error:
        raise SentError(f"{file} could not be read: {error}") from error
    except json.JSONDecodeError as error:
        raise SentError(f"{file} is not JSON: {error.msg}") from error
    try:
        sent = Sent.model_validate(document)
    except ValidationError as error:
        raise SentError(f"{file} was refused: {complaints(error)}") from error
    if sent.at > now:
        raise SentError(f"{file} is dated {sent.at.isoformat()}, after now")
    return sent


def write(file: Path, sent: Sent) -> None:
    staged = file.with_name(f"{file.name}.new")
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        staged.write_text(f"{sent.model_dump_json(indent=2)}\n", encoding="utf-8")
        staged.replace(file)
    except OSError as error:
        raise UnwritableError(f"{file} could not be written: {error}") from error


def due(reasons: frozenset[Reason], last: Sent, now: datetime) -> bool:
    return last.reasons != reasons or now - last.at >= REMIND_AFTER
