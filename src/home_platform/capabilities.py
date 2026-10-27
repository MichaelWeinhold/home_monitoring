import platform
from enum import StrEnum
from typing import Final

from home_platform.profile import Profile


class CapabilityError(RuntimeError):
    pass


class Capability(StrEnum):
    PI_HARDWARE = "pi_hardware"
    SYSTEMD = "systemd"
    PACKAGES = "packages"
    NETWORK = "network"


HOSTS: Final[dict[Capability, frozenset[Profile]]] = {
    Capability.PI_HARDWARE: frozenset({Profile.PRODUCTION}),
    Capability.SYSTEMD: frozenset({Profile.PRODUCTION}),
    Capability.PACKAGES: frozenset({Profile.PRODUCTION}),
    Capability.NETWORK: frozenset({Profile.PRODUCTION}),
}


def available(capability: Capability, profile: Profile) -> bool:
    return profile in HOSTS[capability]


def missing(profile: Profile) -> list[Capability]:
    return [capability for capability in Capability if not available(capability, profile)]


def describe(profile: Profile) -> str:
    return ", ".join(
        f"{capability} {'yes' if available(capability, profile) else 'no'}"
        for capability in Capability
    )


def require(capability: Capability, profile: Profile) -> None:
    if available(capability, profile):
        return
    raise CapabilityError(
        f"{capability} needs the Raspberry Pi, but the profile is {profile} on {platform.system()}"
    )
