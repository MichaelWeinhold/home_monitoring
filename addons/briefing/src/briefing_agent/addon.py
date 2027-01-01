from typing import Final

from home_platform.addons import Addon
from home_platform.registry import TELEGRAM, Control, Credential, Outbound, Start, Unit

UNIT: Final = Unit(
    "briefing-agent.service",
    Control.FULL,
    Outbound.NAMED,
    destinations=(TELEGRAM,),
    credentials=(
        Credential("telegram-bot-token", "agent.telegram-bot-token"),
        Credential("claude-oauth-token", "agent.claude-oauth-token", required=False),
    ),
    user="briefing",
    state=True,
    restarts=True,
    start=Start.RESTART,
    entry="briefing-agent",
)
ADDON: Final = Addon("briefing", (UNIT,))
