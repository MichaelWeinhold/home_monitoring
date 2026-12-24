from typing import Final

from home_platform.addons import Addon
from home_platform.registry import TELEGRAM, Control, Credential, Outbound, Unit

OPTIONAL: Final = (
    "anthropic-api-key",
    "claude-oauth-token",
    "gemini-api-key",
    "google-client-id",
    "google-client-secret",
    "ms-client-id",
    "token-encryption-key",
)

UNIT: Final = Unit(
    "briefing-agent.service",
    Control.FULL,
    Outbound.NAMED,
    destinations=(TELEGRAM,),
    credentials=(
        Credential("telegram-bot-token", "agent.telegram-bot-token"),
        *(Credential(name, f"agent.{name}", required=False) for name in OPTIONAL),
    ),
    user="briefing",
    state=True,
    restarts=True,
)
ADDON: Final = Addon("briefing", (UNIT,))
