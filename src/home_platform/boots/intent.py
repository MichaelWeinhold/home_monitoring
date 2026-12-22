import os
import stat
from pathlib import Path
from typing import Final

from pydantic import Field, ValidationError

from home_platform.boots.ledger import IDENTITY, Intent, LedgerError, Record, UnreadableError
from home_platform.journal.archive import fsync
from home_platform.profile import Profile, layout
from home_platform.registry import SLEEP_UNIT
from home_platform.validation import complaints

FILENAME: Final = "halt-intent.json"
FILE_MODE: Final = 0o640
MAX_BYTES: Final = 1024


class Planned(Record):
    boot: str = Field(pattern=IDENTITY)
    intent: Intent


def path(profile: Profile) -> Path:
    return layout(profile).state(SLEEP_UNIT) / FILENAME


def contents(file: Path) -> bytes | None:
    try:
        descriptor = os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise LedgerError(f"{file} could not be opened: {error.strerror}") from error
    with os.fdopen(descriptor, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise UnreadableError(f"{file} is not a regular file")
        raw = handle.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise UnreadableError(f"{file} is longer than {MAX_BYTES} bytes")
    return raw


def read(file: Path) -> Planned | None:
    raw = contents(file)
    if raw is None:
        return None
    try:
        return Planned.model_validate_json(raw)
    except ValidationError as error:
        raise UnreadableError(f"{file} was refused: {complaints(error)}") from error


def write(file: Path, planned: Planned) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    staged = file.with_name(f"{file.name}.new")
    staged.write_text(f"{planned.model_dump_json()}\n", encoding="utf-8")
    staged.chmod(FILE_MODE)
    fsync(staged)
    staged.replace(file)
    fsync(file.parent)


def withdraw(file: Path, boot: str) -> bool:
    found = read(file)
    if found is None or found.boot != boot:
        return False
    file.unlink()
    fsync(file.parent)
    return True
