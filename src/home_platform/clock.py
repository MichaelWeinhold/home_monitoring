import subprocess
from pathlib import Path
from typing import Final

from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.profile import Profile

SYNCHRONISED: Final = ("timedatectl", "show", "--property=NTPSynchronized", "--value")
TIMESYNC: Final = Path("/run/systemd/timesync/synchronized")
YES: Final = "yes"
TIMEOUT: Final = 30.0
STDERR: Final = 512


def said(error: subprocess.SubprocessError) -> str:
    stderr = getattr(error, "stderr", None)
    if isinstance(stderr, bytes):
        stderr = stderr.decode(errors="replace")
    if not isinstance(stderr, str) or not stderr.strip():
        return ""
    return f": {stderr.strip()[:STDERR]}"


def ask(profile: Profile, command: tuple[str, ...], needs: Capability = Capability.SYSTEMD) -> str:
    require(needs, profile)
    try:
        done = subprocess.run(command, capture_output=True, check=True, text=True, timeout=TIMEOUT)
    except subprocess.SubprocessError as error:
        raise CapabilityError(f"{' '.join(command)} failed: {error}{said(error)}") from error
    except OSError as error:
        raise CapabilityError(f"{' '.join(command)} failed: {error}") from error
    return done.stdout


def flagged() -> bool:
    try:
        return TIMESYNC.exists()
    except OSError:
        return False


def synchronised(profile: Profile) -> bool:
    require(Capability.SYSTEMD, profile)
    return flagged() or ask(profile, SYNCHRONISED).strip() == YES
