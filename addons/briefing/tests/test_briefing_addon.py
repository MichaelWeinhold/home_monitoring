from pathlib import Path

import pytest

from briefing_agent.addon import ADDON
from home_platform.__main__ import main
from home_platform.addons import configured, distributions, installed
from home_platform.registry import CORE


def test_the_briefing_add_on_is_installed_with_its_one_unit() -> None:
    assert installed()["briefing"] == ADDON
    assert [unit.name for unit in ADDON.units] == ["briefing-agent.service"]


def test_the_briefing_add_on_ships_in_its_own_distribution() -> None:
    assert distributions()["briefing"] == "home-briefing"


def test_the_configured_registry_adds_the_briefing_unit_once_enabled(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text('[addons]\nenabled = ["briefing"]\n', encoding="utf-8")

    assert configured(config).units == (*CORE.units, *ADDON.units)


def test_the_example_config_composes(example_config_path: Path) -> None:
    assert "briefing-agent.service" in configured(example_config_path).by_name


def test_the_install_plan_names_the_briefing_unit_with_its_owner(
    example_config_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--config", str(example_config_path), "install-plan"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert "package home-briefing" in lines
    assert "addon briefing" in lines
    assert "unit briefing-agent.service briefing ExecStart=briefing-agent restart briefing" in lines
    assert not any(line.startswith("off briefing ") for line in lines)


def test_with_the_briefing_turned_off_the_plan_names_its_unit_as_off(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "config.toml"
    config.write_text("", encoding="utf-8")

    assert main(["--config", str(config), "install-plan"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert "off briefing briefing-agent.service briefing" in lines
    assert "package home-briefing" not in lines
    assert not any("briefing" in line for line in lines if line.startswith("unit "))
