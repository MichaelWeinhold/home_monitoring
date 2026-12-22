from pathlib import Path
from typing import Final

from home_platform.capabilities import Capability, require
from home_platform.commands import ask
from home_platform.profile import Profile

SYNCHRONISED: Final = ("timedatectl", "show", "--property=NTPSynchronized", "--value")
TIMESYNC: Final = Path("/run/systemd/timesync/synchronized")
YES: Final = "yes"


def flagged() -> bool:
    try:
        return TIMESYNC.exists()
    except OSError:
        return False


def synchronised(profile: Profile) -> bool:
    require(Capability.SYSTEMD, profile)
    return flagged() or ask(profile, SYNCHRONISED).strip() == YES
