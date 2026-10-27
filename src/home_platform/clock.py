import subprocess
from typing import Final

from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.profile import Profile

SYNCHRONISED: Final = ("timedatectl", "show", "--property=NTPSynchronized", "--value")
YES: Final = "yes"
TIMEOUT: Final = 30.0


def ask(profile: Profile, command: tuple[str, ...], needs: Capability = Capability.SYSTEMD) -> str:
    require(needs, profile)
    try:
        done = subprocess.run(command, capture_output=True, check=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError) as error:
        raise CapabilityError(f"{' '.join(command)} failed: {error}") from error
    return done.stdout


def synchronised(profile: Profile) -> bool:
    return ask(profile, SYNCHRONISED).strip() == YES
