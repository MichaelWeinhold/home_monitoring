from pathlib import Path
from typing import Final

from pydantic import Field

from home_platform.addons import known
from home_platform.config_file import Table, section
from home_platform.profile import Profile, layout
from home_platform.registry import Unit

SECTION: Final = "giveaways"
DIRECTORY: Final = "giveaways"
HOST: Final = "briefing-agent.service"


class GiveawaysError(RuntimeError):
    pass


class GiveawaysTable(Table):
    client_id: str = Field(
        pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
    )
    mailbox: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+$")
    root: str = Field(
        default="Giveaways", min_length=1, max_length=100, pattern=r"^[^/]+(/[^/]+)*$"
    )
    body_max_chars: int = Field(default=6000, ge=500, le=50000)
    grace_days: int = Field(default=14, ge=0, le=365)
    model: str = Field(default="haiku", pattern=r"^[a-z0-9][a-z0-9.\[\]-]{0,63}$")
    timeout_seconds: int = Field(default=300, ge=30, le=1800)


def settings(path: Path) -> GiveawaysTable:
    return section(path, SECTION, GiveawaysTable)


def host() -> Unit:
    found = known().by_name.get(HOST)
    if found is None:
        raise GiveawaysError(f"the giveaway triage runs inside {HOST}, which is not installed")
    return found


def state(profile: Profile) -> Path:
    return layout(profile).state(host()) / DIRECTORY
