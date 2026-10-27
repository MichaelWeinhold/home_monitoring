import os
import platform
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final

from home_platform.registry import Unit

ENV_KEY: Final = "HOME_PLATFORM_PROFILE"
APPLICATION: Final = "home_monitoring"
PRODUCTION_SYSTEM: Final = "Linux"
PRODUCTION_STATE: Final = Path("/var/lib")
PRODUCTION_JOURNAL: Final = Path("/var/lib/home-platform-journal")


class ProfileError(RuntimeError):
    pass


class Profile(StrEnum):
    DEVELOPMENT = "development"
    PRODUCTION = "production"

    @property
    def is_production(self) -> bool:
        return self is Profile.PRODUCTION


@dataclass(frozen=True, slots=True)
class Layout:
    states: Path
    journal: Path
    shared: bool = True

    def state(self, unit: Unit) -> Path:
        return self.states if self.shared else self.states / unit.directory


def resolve(value: str | None = None) -> Profile:
    raw = (value if value is not None else os.environ.get(ENV_KEY, "")).strip().lower()
    if not raw:
        return Profile.DEVELOPMENT
    try:
        profile = Profile(raw)
    except ValueError:
        known = ", ".join(member.value for member in Profile)
        raise ProfileError(f"{ENV_KEY}={raw!r} is not a profile, expected one of {known}") from None
    system = platform.system()
    if profile.is_production and system != PRODUCTION_SYSTEM:
        raise ProfileError(
            f"{ENV_KEY}=production is only valid on the Raspberry Pi, but this is {system}"
        )
    return profile


def user_base() -> Path:
    system = platform.system()
    if system == "Windows":
        root = os.environ.get("LOCALAPPDATA")
        base = Path(root) if root else Path.home() / "AppData" / "Local"
    elif system == "Darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        root = os.environ.get("XDG_STATE_HOME")
        base = Path(root) if root else Path.home() / ".local" / "state"
    return base / APPLICATION


def layout(profile: Profile) -> Layout:
    if profile.is_production:
        return Layout(PRODUCTION_STATE, PRODUCTION_JOURNAL, shared=False)
    return Layout(user_base(), user_base() / "journal")
