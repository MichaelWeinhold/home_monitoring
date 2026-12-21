import json
import re
from pathlib import Path
from typing import Final

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from home_platform.host import BOOT_ID
from home_platform.journal.records import JournalError, cursor
from home_platform.logging import get_logger
from home_platform.profile import Profile, layout
from home_platform.registry import SENTINEL_UNIT
from home_platform.validation import complaints

FILENAME: Final = "sentinel-cursor.json"
BOOT_FIELD: Final = re.compile(r";b=([0-9a-f]{32});")

log: Final = get_logger("home_platform.sentinel")


class ResumeError(RuntimeError):
    pass


class ResumeMissingError(ResumeError):
    pass


class UnwritableError(ResumeError):
    pass


class Resume(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cursor: str

    @field_validator("cursor")
    @classmethod
    def a_journal_cursor(cls, value: str) -> str:
        try:
            return cursor(value)
        except JournalError as error:
            raise ValueError(str(error)) from error

    @property
    def boot(self) -> str:
        found = BOOT_FIELD.search(self.cursor)
        if found is None:
            raise ResumeError("a validated cursor carries no boot id")
        return found.group(1)


def path(profile: Profile) -> Path:
    return layout(profile).state(SENTINEL_UNIT) / FILENAME


def booted() -> str:
    try:
        return BOOT_ID.read_text(encoding="utf-8").strip().replace("-", "")
    except OSError as error:
        raise ResumeError(f"the boot id could not be read: {error}") from error


def read(file: Path) -> Resume:
    try:
        document = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ResumeMissingError(f"{file} does not exist") from error
    except (OSError, UnicodeDecodeError) as error:
        raise ResumeError(f"{file} could not be read: {error}") from error
    except json.JSONDecodeError as error:
        raise ResumeError(f"{file} is not JSON: {error.msg}") from error
    try:
        return Resume.model_validate(document)
    except ValidationError as error:
        raise ResumeError(f"{file} was refused: {complaints(error)}") from error


def resumed(file: Path, boot: str) -> str | None:
    try:
        stored = read(file)
    except ResumeMissingError:
        return None
    except ResumeError as error:
        log.error("the stored journal cursor could not be read", reason=str(error))
        return None
    if stored.boot != boot:
        log.info("the stored journal cursor is from an earlier boot", boot=stored.boot)
        return None
    return stored.cursor


def write(file: Path, value: str) -> None:
    try:
        resume = Resume(cursor=value)
    except ValidationError as error:
        raise ResumeError(f"that is not a resume point: {complaints(error)}") from error
    staged = file.with_name(f"{file.name}.new")
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        staged.write_text(f"{resume.model_dump_json(indent=2)}\n", encoding="utf-8")
        staged.replace(file)
    except OSError as error:
        raise UnwritableError(f"{file} could not be written: {error}") from error
