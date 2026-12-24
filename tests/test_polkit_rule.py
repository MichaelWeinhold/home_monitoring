import re
from pathlib import Path

import pytest

from home_platform.addons import known
from home_platform.registry import Control

REPO = Path(__file__).resolve().parents[1]
RULE = REPO / "deploy" / "polkit" / "50-home-monitoring.rules"
SCRIPT = REPO / "deploy" / "systemd" / "install.sh"
TABLE = re.compile(r"var allowed = \{(.*?)\};", re.DOTALL)
ENTRY = re.compile(r'"([^"]+)":\s*\[([^\]]*)\]')
GRANTED = re.compile(r"var granted = \{(.*?)\};", re.DOTALL)
ACTION = re.compile(r'"([^"]+)":\s*"([^"]+)"')
RESULT = re.compile(r"polkit\.Result\.(\w+)")
RULES = re.compile(r"^polkit\.addRule\(", re.MULTILINE)
WIFI = "pi-wifi.service"
SLEEP = "pi-sleep.service"


@pytest.fixture(scope="module")
def rule() -> str:
    return RULE.read_text(encoding="utf-8")


def table(rule: str) -> dict[str, tuple[str, ...]]:
    found = TABLE.search(rule)
    assert found is not None
    return {
        unit: tuple(verb.strip().strip('"') for verb in verbs.split(",") if verb.strip())
        for unit, verbs in ENTRY.findall(found.group(1))
    }


def test_the_grant_names_exactly_the_registry_s_controllable_units_and_their_verbs(
    rule: str,
) -> None:
    assert table(rule) == {unit.name: unit.verbs for unit in known().units if unit.verbs}


def test_a_full_unit_may_be_started_stopped_and_restarted_and_the_ui_only_restarted() -> None:
    verbs = {unit.name: unit.verbs for unit in known().units}

    assert verbs["briefing-agent.service"] == ("start", "stop", "restart")
    assert verbs["platform-ui.service"] == ("restart",)
    assert all(not unit.verbs for unit in known().units if unit.control is Control.WATCH)


def test_the_rule_answers_only_for_the_ui_and_only_for_manage_units(rule: str) -> None:
    assert 'action.id !== "org.freedesktop.systemd1.manage-units"' in rule
    assert 'subject.user !== "platform-ui"' in rule


def test_a_unit_name_is_looked_up_as_an_own_property_and_never_inherited(rule: str) -> None:
    assert "Object.prototype.hasOwnProperty.call(allowed, unit)" in rule


def test_each_rule_grants_once_and_otherwise_leaves_the_decision_to_polkit(rule: str) -> None:
    assert len(RULES.findall(rule)) == 2
    assert RESULT.findall(rule).count("YES") == 2
    assert set(RESULT.findall(rule)) == {"YES", "NOT_HANDLED"}


def test_a_named_action_is_granted_to_one_unit_user_and_never_to_root(rule: str) -> None:
    found = GRANTED.search(rule)
    assert found is not None
    granted = dict(ACTION.findall(found.group(1)))
    users = {unit.user for unit in known().units if unit.user}

    assert granted == {
        "org.freedesktop.NetworkManager.network-control": known().by_name[WIFI].user,
        "org.freedesktop.login1.halt": known().by_name[SLEEP].user,
        "org.freedesktop.login1.halt-multiple-sessions": known().by_name[SLEEP].user,
    }
    assert set(granted.values()) <= users
    assert "Object.prototype.hasOwnProperty.call(granted, action.id)" in rule
    assert "subject.user === granted[action.id]" in rule


def test_install_sh_installs_the_rule_root_owned_and_world_readable() -> None:
    script = SCRIPT.read_text(encoding="utf-8")

    assert f'POLKIT_RULE="{RULE.name}"' in script
    assert 'POLKIT_DIR="/etc/polkit-1/rules.d"' in script
    assert (
        'sudo -n install -o root -g root -m 644 "$STAGED_POLKIT_RULE" "$POLKIT_DIR/$POLKIT_RULE"'
        in script
    )
