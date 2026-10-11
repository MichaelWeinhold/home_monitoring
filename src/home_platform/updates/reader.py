import gzip
import platform
import re
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Protocol

from home_platform.capabilities import Capability, require
from home_platform.profile import Profile
from home_platform.updates.state import Firmware, Kernel, Pending, Reading, UpdatesError

TIMEOUT: Final = 60.0
HISTORY: Final = Path("/var/log/apt/history.log")
STAMP: Final = Path("/var/lib/systemd/timers/stamp-apt-daily-upgrade.timer")
FLAG: Final = Path("/var/run/reboot-required")

UPGRADABLE: Final = ("apt", "list", "--upgradable")
EEPROM: Final = ("rpi-eeprom-update",)
QUERY: Final = ("dpkg-query", "-W", "-f=${Depends}")
REPORTS_BY_STATUS: Final = frozenset({EEPROM})

SECURITY_SUITE: Final = "-security"
FLAVOUR: Final = "+rpt-"
IMAGE: Final = "linux-image-"
HISTORY_FORMAT: Final = "%Y-%m-%d %H:%M:%S"
ATTENDED: Final = ("upgrade", "dist-upgrade", "update-packages")
UNATTENDED: Final = "unattended-upgrade"

LISTING: Final = re.compile(r"^(?P<name>[^/\s]+)/(?P<suites>\S+)\s")
STAMPED: Final = re.compile(r"^\s*(?P<label>CURRENT|LATEST):.*\((?P<epoch>\d+)\)\s*$", re.MULTILINE)
VERSIONED: Final = re.compile(r"linux-image-[0-9][^\s,|()]*")
STARTED: Final = re.compile(r"^Start-Date:\s*(?P<stamp>\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\s*$")
COMMANDED: Final = re.compile(r"^Commandline:\s*(?P<line>.+)$")


class Commands(Protocol):
    def run(self, command: tuple[str, ...]) -> str: ...


class Shell:
    def __init__(self, profile: Profile) -> None:
        self._profile = profile

    def run(self, command: tuple[str, ...]) -> str:
        require(Capability.PACKAGES, self._profile)
        try:
            done = subprocess.run(
                command,
                capture_output=True,
                check=command not in REPORTS_BY_STATUS,
                text=True,
                timeout=TIMEOUT,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise UpdatesError(f"{' '.join(command)} failed: {error}") from error
        return done.stdout


@dataclass(frozen=True, slots=True)
class Paths:
    history: Path = HISTORY
    stamp: Path = STAMP
    flag: Path = FLAG


DEFAULTS: Final = Paths()


def pending_of(output: str) -> Pending:
    total = 0
    security = 0
    for line in output.splitlines():
        found = LISTING.match(line.strip())
        if found is None:
            continue
        total += 1
        if any(SECURITY_SUITE in suite for suite in found.group("suites").split(",")):
            security += 1
    return Pending(total=total, security=security)


def flavour_of(release: str) -> str:
    _, _, suffix = release.partition(FLAVOUR)
    if not suffix:
        raise UpdatesError(f"{release} is no Raspberry Pi kernel release, so it names no flavour")
    return suffix


def metapackage_of(release: str) -> str:
    return f"{IMAGE}{flavour_of(release)}"


def kernel_of(running: str, depends: str) -> Kernel:
    found = VERSIONED.search(depends)
    if found is None:
        raise UpdatesError(f"the kernel metapackage depends on no versioned image: {depends!r}")
    return Kernel(running=running, booting=found.group(0).removeprefix(IMAGE))


def firmware_of(output: str) -> Firmware:
    stamps = {found.group("label"): int(found.group("epoch")) for found in STAMPED.finditer(output)}
    if "CURRENT" not in stamps or "LATEST" not in stamps:
        raise UpdatesError("rpi-eeprom-update printed no CURRENT and LATEST pair")
    return Firmware(
        current=datetime.fromtimestamp(stamps["CURRENT"], UTC),
        latest=datetime.fromtimestamp(stamps["LATEST"], UTC),
    )


def is_attended(commandline: str) -> bool:
    if UNATTENDED in commandline:
        return False
    return any(verb in commandline for verb in ATTENDED)


def parsed(stamp: str) -> datetime | None:
    try:
        return datetime.strptime(" ".join(stamp.split()), HISTORY_FORMAT).astimezone()
    except ValueError:
        return None


def logs_of(history: Path) -> list[str]:
    found = []
    for path in sorted(history.parent.glob(f"{history.name}*")):
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if path.suffix == ".gz":
            try:
                raw = gzip.decompress(raw)
            except (OSError, EOFError):
                continue
        found.append(raw.decode("utf-8", "replace"))
    return found


def entries_of(text: str) -> list[tuple[datetime, str]]:
    found = []
    started: datetime | None = None
    for line in text.splitlines():
        start = STARTED.match(line)
        if start is not None:
            started = parsed(start.group("stamp"))
            continue
        command = COMMANDED.match(line)
        if command is not None and started is not None:
            found.append((started, command.group("line")))
            started = None
    return found


def last_attended_of(history: Path) -> datetime | None:
    moments = [
        moment
        for text in logs_of(history)
        for moment, commandline in entries_of(text)
        if is_attended(commandline)
    ]
    return max(moments, default=None)


def modified(path: Path) -> datetime | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, UTC)
    except OSError:
        return None


def read(profile: Profile, commands: Commands, paths: Paths = DEFAULTS) -> Reading:
    running = platform.uname().release
    return Reading(
        pending=pending_of(commands.run(UPGRADABLE)),
        kernel=kernel_of(running, commands.run((*QUERY, metapackage_of(running)))),
        firmware=firmware_of(commands.run(EEPROM)),
        last_attended=last_attended_of(paths.history),
        last_unattended=modified(paths.stamp),
        flagged=paths.flag.exists(),
    )
