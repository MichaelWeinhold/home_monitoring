from pathlib import Path
from typing import Final

from home_platform.config_file import GiveawaysTable, section
from home_platform.profile import Profile, layout
from home_platform.registry import AGENT_UNIT

SECTION: Final = "giveaways"
DIRECTORY: Final = "giveaways"


def settings(path: Path) -> GiveawaysTable:
    return section(path, SECTION, GiveawaysTable)


def state(profile: Profile) -> Path:
    return layout(profile).state(AGENT_UNIT) / DIRECTORY
