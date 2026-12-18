import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Final, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

from home_platform.host import BOOT
from home_platform.journal.archive import Boot, fsync
from home_platform.profile import Profile, layout
from home_platform.validation import complaints

FILENAME: Final = "boot-ledger.json"
KEPT_BOOTS: Final = 64
FILE_MODE: Final = 0o640
IDENTITY: Final = f"^{BOOT.pattern}$"
UNREADABLE: Final = "unreadable"


class LedgerError(RuntimeError):
    pass


class UnreadableError(LedgerError):
    pass


class Reason(StrEnum):
    SCHEDULED_HALT = "scheduled_halt"
    ORDERLY = "orderly"
    MAINS_OFF_AFTER_SHUTDOWN = "mains_off_after_shutdown"
    POWER_LOSS = "power_loss"
    CRASH_OR_RESET = "crash_or_reset"
    UNEXPLAINED = "unexplained"
    FIRST_BOOT = "first_boot"
    RUNNING = "running"


WORDS: Final[dict[Reason, str]] = {
    Reason.SCHEDULED_HALT: "the scheduled halt",
    Reason.ORDERLY: "an orderly shutdown or reboot",
    Reason.MAINS_OFF_AFTER_SHUTDOWN: "an orderly shutdown, then the mains went off",
    Reason.POWER_LOSS: "a power loss",
    Reason.CRASH_OR_RESET: (
        "a crash or reset — a panic, a watchdog reset and a thermal trip are not told apart"
    ),
    Reason.UNEXPLAINED: "unexplained — no record, no archive and no clock evidence",
    Reason.FIRST_BOOT: "no earlier boot is recorded",
    Reason.RUNNING: "still running",
}


class Route(StrEnum):
    HALT = "halt"
    REBOOT = "reboot"
    POWEROFF = "poweroff"
    POWER_KEY = "power_key"


class Rtc(StrEnum):
    LOST = "lost"
    HELD = "held"


class Source(StrEnum):
    ARCHIVE = "archive"
    SHUTDOWN = "shutdown"
    ANCHOR = "anchor"
    SNAPSHOT = "snapshot"


BOUNDS: Final = frozenset({Source.ANCHOR, Source.SNAPSHOT})


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Clock(Record):
    rtc: Rtc | None = None
    anchor: AwareDatetime | None = None


class Shutdown(Record):
    at: AwareDatetime | None
    uptime: timedelta = Field(ge=timedelta(0))
    archived: bool | None = None


class Intent(Record):
    at: AwareDatetime
    wakes: AwareDatetime


class End(Record):
    at: AwareDatetime
    source: Source

    @property
    def exact(self) -> bool:
        return self.source not in BOUNDS


class Evidence(Record):
    archive: bool
    clock: Clock


class Row(Record):
    boot: str = Field(pattern=IDENTITY)
    predecessor: str | None = Field(default=None, pattern=IDENTITY)
    started: AwareDatetime | None = None
    clock: Clock = Clock()
    shutdown: Shutdown | None = None
    intent: Intent | None = None
    reason: Reason = Reason.RUNNING
    route: Route | None = None
    ended: End | None = None
    uptime: timedelta | None = Field(default=None, ge=timedelta(0))
    evidence: Evidence | None = None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.reason is Reason.FIRST_BOOT:
            raise ValueError("a first boot describes what came before a row, never a row")
        if (self.reason is Reason.RUNNING) != (self.evidence is None):
            raise ValueError("a row carries evidence exactly when it is resolved")
        return self


@dataclass(frozen=True, slots=True)
class Gap:
    off: timedelta
    end: End


class Ledger(Record):
    rows: tuple[Row, ...] = Field(default=(), max_length=KEPT_BOOTS)

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if len({row.boot for row in self.rows}) != len(self.rows):
            raise ValueError("a boot appears in the ledger twice")
        return self

    @property
    def last(self) -> Row | None:
        return self.rows[-1] if self.rows else None

    def find(self, boot: str) -> Row | None:
        return next((row for row in self.rows if row.boot == boot), None)

    def put(self, row: Row) -> Self:
        kept = [row if each.boot == row.boot else each for each in self.rows]
        if self.find(row.boot) is None:
            kept.append(row)
        return self.model_validate({"rows": kept[-KEPT_BOOTS:]})

    def cause(self, row: Row) -> Reason:
        if row.predecessor is None:
            return Reason.FIRST_BOOT
        before = self.find(row.predecessor)
        return Reason.UNEXPLAINED if before is None else before.reason

    def gap(self, row: Row, started: datetime | None = None) -> Gap | None:
        before = None if row.predecessor is None else self.find(row.predecessor)
        start = row.started or started
        if before is None or before.ended is None or start is None:
            return None
        return Gap(start - before.ended.at, before.ended)


def path(profile: Profile) -> Path:
    return layout(profile).journal / FILENAME


def logs(row: Row, directory: Path) -> Boot | None:
    found = directory / row.boot
    return Boot(row.boot, found) if found.is_dir() else None


def read(file: Path) -> Ledger:
    try:
        document = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Ledger()
    except UnicodeDecodeError as error:
        raise UnreadableError(f"{file} is not UTF-8: {error.reason}") from error
    except OSError as error:
        raise LedgerError(f"{file} could not be read: {error}") from error
    except json.JSONDecodeError as error:
        raise UnreadableError(f"{file} is not JSON: {error.msg}") from error
    try:
        return Ledger.model_validate(document)
    except ValidationError as error:
        raise UnreadableError(f"{file} was refused: {complaints(error)}") from error


def write(file: Path, ledger: Ledger) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    staged = file.with_name(f"{file.name}.new")
    staged.write_text(f"{ledger.model_dump_json(indent=2)}\n", encoding="utf-8")
    staged.chmod(FILE_MODE)
    fsync(staged)
    staged.replace(file)
    fsync(file.parent)


def set_aside(file: Path, at: datetime) -> Path:
    stamp = f"{file.name}.{UNREADABLE}-{at.astimezone(UTC):%Y%m%dT%H%M%SZ}"
    attempt = 0
    while True:
        target = file.with_name(stamp if attempt == 0 else f"{stamp}.{attempt}")
        try:
            os.link(file, target)
        except FileExistsError:
            attempt += 1
            continue
        file.unlink()
        fsync(file.parent)
        return target
