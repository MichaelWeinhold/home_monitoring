import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.host import BOOT
from home_platform.journal.records import (
    CURRENT,
    FIELDS,
    UNITS,
    Entry,
    JournalError,
    Priority,
    entry,
)
from home_platform.logging import get_logger
from home_platform.profile import Profile

RUNTIME: Final = Path("/run/log/journal")
JOURNALS: Final = "*.journal"
ROTATED: Final = "*@*.journal"
STAGING: Final = ".partial"
RETIRED: Final = ".retired"
FILE_MODE: Final = 0o640
DIRECTORY_MODE: Final = 0o750
MEGABYTE: Final = 1 << 20
BLOCK: Final = 4096
FLUSH: Final = (("journalctl", "--sync"), ("journalctl", "--rotate"))
TIMEOUT: Final = 30.0

log: Final = get_logger("home_platform.journal")


class ArchiveError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Retention:
    keep_boots: int = 14
    keep_megabytes: int = 256

    @property
    def ceiling(self) -> int:
        return self.keep_megabytes * MEGABYTE


@dataclass(frozen=True, slots=True)
class Boot:
    id: str
    path: Path

    @property
    def files(self) -> list[Path]:
        return sorted(self.path.glob(JOURNALS))

    @property
    def size(self) -> int:
        return sum(file.stat().st_size for file in self.files)

    @property
    def stamp(self) -> float:
        return self.path.stat().st_mtime


def boots(directory: Path) -> list[Boot]:
    try:
        found = [
            Boot(child.name, child)
            for child in directory.iterdir()
            if child.is_dir() and BOOT.fullmatch(child.name)
        ]
    except FileNotFoundError:
        return []
    return sorted(found, key=lambda boot: boot.stamp, reverse=True)


def previous(directory: Path) -> Boot | None:
    archived = boots(directory)
    return archived[0] if archived else None


def sources(directory: Path, runtime: Path = RUNTIME) -> tuple[str, ...]:
    try:
        archived = [file for boot in reversed(boots(directory)) for file in boot.files]
        if not archived:
            return CURRENT
        current = sorted(runtime.glob(f"*/{JOURNALS}"))
    except OSError as error:
        raise JournalError(f"the journal archive could not be listed: {error}") from error
    return tuple(f"--file={file}" for file in (*archived, *current))


def read(profile: Profile, boot: Boot, worst: Priority = Priority.WARNING) -> list[Entry]:
    require(Capability.SYSTEMD, profile)
    command = [
        "journalctl",
        f"--directory={boot.path}",
        "--output=json",
        "--all",
        "--no-pager",
        f"--output-fields={','.join(FIELDS)}",
        *(flag for unit in UNITS for flag in ("-u", unit)),
        "-p",
        f"{Priority.EMERGENCY}..{worst}",
    ]
    try:
        done = subprocess.run(command, capture_output=True, check=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError) as error:
        raise CapabilityError(f"journalctl could not read {boot.path}: {error}") from error
    return [entry(line) for line in done.stdout.splitlines() if line]


def fsync(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def sparse(source: Path, target: Path) -> None:
    with source.open("rb") as reader, target.open("wb") as writer:
        while block := reader.read(BLOCK):
            if block.count(0) == len(block):
                writer.seek(len(block), os.SEEK_CUR)
            else:
                writer.write(block)
        writer.truncate()


def prune(directory: Path, keep: Retention) -> list[Boot]:
    kept = boots(directory)
    dropped = kept[keep.keep_boots :]
    kept = kept[: keep.keep_boots]
    total = sum(boot.size for boot in kept)
    while len(kept) > 1 and total > keep.ceiling:
        oldest = kept.pop()
        total -= oldest.size
        dropped.append(oldest)
    for boot in dropped:
        shutil.rmtree(boot.path)
    return dropped


class Flush(Protocol):
    def flush(self) -> None: ...


class Journald:
    def __init__(self, profile: Profile) -> None:
        self._profile = profile

    def flush(self) -> None:
        require(Capability.SYSTEMD, self._profile)
        for command in FLUSH:
            try:
                subprocess.run(command, capture_output=True, check=True, timeout=TIMEOUT)
            except (OSError, subprocess.SubprocessError) as error:
                raise CapabilityError(f"{' '.join(command)} failed: {error}") from error


@dataclass(frozen=True, slots=True)
class Archiver:
    directory: Path
    keep: Retention
    journald: Flush
    booted: Callable[[], str]
    runtime: Path = RUNTIME

    def run(self) -> Boot | None:
        try:
            self.journald.flush()
            boot = self._copy()
            dropped = prune(self.directory, self.keep)
        except (ArchiveError, CapabilityError, OSError) as error:
            log.error("the journal was not archived", error=str(error))
            return None
        log.info(
            "the journal was archived",
            boot=boot.id,
            files=len(boot.files),
            bytes=boot.size,
            pruned=[each.id for each in dropped],
        )
        return boot

    def _copy(self) -> Boot:
        identity = self.booted()
        rotated = sorted(self.runtime.glob(f"*/{ROTATED}"))
        if not rotated:
            raise ArchiveError(f"{self.runtime} holds no rotated journal file")
        staging = self.directory / f"{identity}{STAGING}"
        retired = self.directory / f"{identity}{RETIRED}"
        for leftover in (staging, retired):
            shutil.rmtree(leftover, ignore_errors=True)
        staging.mkdir(mode=DIRECTORY_MODE)
        for source in rotated:
            target = staging / source.name
            sparse(source, target)
            target.chmod(FILE_MODE)
            fsync(target)
        fsync(staging)
        final = self.directory / identity
        if final.exists():
            final.rename(retired)
        staging.rename(final)
        fsync(self.directory)
        shutil.rmtree(retired, ignore_errors=True)
        return Boot(identity, final)
