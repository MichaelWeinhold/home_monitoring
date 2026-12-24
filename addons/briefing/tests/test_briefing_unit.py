from pathlib import Path

from briefing_agent.addon import UNIT
from home_platform.profile import Profile, layout

ADDON = Path(__file__).resolve().parents[1]
UNIT_FILE = ADDON / "deploy" / "systemd" / UNIT.name
INSTALL = ADDON.parents[1] / "deploy" / "systemd" / "install.sh"


def test_the_agent_may_write_exactly_the_directory_systemd_makes_for_it() -> None:
    lines = UNIT_FILE.read_text(encoding="utf-8").splitlines()

    assert "ReadWritePaths=" in lines
    assert f"StateDirectory={layout(Profile.PRODUCTION).state(UNIT).name}" in lines
    assert "STATE_DIR" not in INSTALL.read_text(encoding="utf-8")


def test_the_agent_unit_is_a_long_running_one_that_restarts() -> None:
    assert UNIT.restarts


def test_the_ui_may_start_stop_and_restart_the_agent() -> None:
    assert UNIT.verbs == ("start", "stop", "restart")
