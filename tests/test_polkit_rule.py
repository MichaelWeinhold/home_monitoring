import re
from pathlib import Path

import pytest

from deployed import addon_deploy
from home_platform.addons import installed, known
from home_platform.registry import CORE, Control, Outbound, Unit

REPO = Path(__file__).resolve().parents[1]
POLKIT = REPO / "deploy" / "polkit"
RULE = POLKIT / "50-home-monitoring.rules"
ADDON_RULE = "60-addon-"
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


def addon_rules() -> dict[str, str]:
    return {
        name: path.read_text(encoding="utf-8")
        for name in sorted(installed())
        if (path := addon_deploy(name) / "polkit" / f"{ADDON_RULE}{name}.rules").is_file()
    }


def test_no_add_on_rule_is_left_in_core_s_folder() -> None:
    assert not list(POLKIT.glob(f"{ADDON_RULE}*.rules"))


def test_core_s_grant_names_exactly_core_s_controllable_units_and_their_verbs(
    rule: str,
) -> None:
    assert table(rule) == {unit.name: unit.verbs for unit in CORE.units if unit.verbs}


def test_each_add_on_with_a_controllable_unit_has_a_rule_and_no_other_does() -> None:
    assert set(addon_rules()) == {
        name for name, addon in installed().items() if any(unit.verbs for unit in addon.units)
    }


def test_an_add_on_s_rule_grants_the_ui_its_own_units_verbs_alone() -> None:
    for name, text in addon_rules().items():
        units = installed()[name].units

        assert table(text) == {unit.name: unit.verbs for unit in units if unit.verbs}, name
        assert 'action.id !== "org.freedesktop.systemd1.manage-units"' in text, name
        assert 'subject.user !== "platform-ui"' in text, name
        assert "Object.prototype.hasOwnProperty.call(allowed, unit)" in text, name
        assert len(RULES.findall(text)) == 1, name
        assert RESULT.findall(text).count("YES") == 1, name


def test_a_full_unit_may_be_started_stopped_and_restarted_and_the_ui_only_restarted() -> None:
    verbs = {unit.name: unit.verbs for unit in known().units}
    full = Unit("sample.service", Control.FULL, Outbound.NONE)

    assert full.verbs == ("start", "stop", "restart")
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
    assert 'ADDON_POLKIT="60-addon-"' in script
    assert 'rule="$ADDON_POLKIT$addon.rules"' in script
    assert 'sudo -n install -o root -g root -m 644 "$STAGE_DIR/$rule" "$POLKIT_DIR/$rule"' in script
