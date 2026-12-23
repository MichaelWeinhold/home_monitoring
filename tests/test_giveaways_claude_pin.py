import re
from pathlib import Path

from giveaway_agent import claude
from giveaway_agent.settings import state
from home_platform.profile import Profile

STEPS = Path(__file__).resolve().parents[1] / "docs" / "manual-steps" / "claude-code.md"


def test_the_pin_names_one_version_platform_and_checksum() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", claude.VERSION)
    assert claude.PLATFORM == "linux-arm64"
    assert re.fullmatch(r"[0-9a-f]{64}", claude.SHA256)


def test_the_manual_step_installs_the_pinned_version() -> None:
    text = STEPS.read_text(encoding="utf-8")

    assert re.findall(r"^V=(\S+)$", text, re.MULTILINE) == [claude.VERSION]
    assert f"/{claude.PLATFORM}/claude" in text


def test_the_giveaway_state_on_the_pi_is_the_agent_units_own() -> None:
    assert state(Profile.PRODUCTION) == Path("/var/lib/briefing-agent/giveaways")
