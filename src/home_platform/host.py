from pathlib import Path
from typing import Final

from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.profile import Profile

THERMAL_ZONE: Final = Path("/sys/class/thermal/thermal_zone0/temp")


def temperature(profile: Profile, source: Path = THERMAL_ZONE) -> float:
    require(Capability.PI_HARDWARE, profile)
    try:
        raw = source.read_text(encoding="ascii").strip()
    except OSError as error:
        raise CapabilityError(f"{source} could not be read: {error}") from error
    try:
        millidegrees = int(raw)
    except ValueError:
        raise CapabilityError(f"{source} held {raw!r} rather than a temperature") from None
    return millidegrees / 1000.0
