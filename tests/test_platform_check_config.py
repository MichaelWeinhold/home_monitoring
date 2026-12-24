from pathlib import Path

import pytest

from home_platform.__main__ import main
from home_platform.bus.acl import render

ACL = Path(__file__).resolve().parents[1] / "deploy" / "mosquitto" / "acl"


def test_the_example_config_is_accepted_and_each_table_shown_with_its_owner(
    example_config_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--config", str(example_config_path), "check-config"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "enabled     briefing, giveaways"
    assert lines[1] == "core        [addons], [broker], [notifier], [readings], [sleep]"
    assert lines[2] == "briefing    [briefing]"
    assert lines[3] == "giveaways   [giveaways]"


def test_a_config_with_no_addon_names_none(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "config.toml"
    config.write_text("[broker]\nhost = 'pi.local'\n", encoding="utf-8")

    assert main(["--config", str(config), "check-config"]) == 0

    assert capsys.readouterr().out.splitlines() == ["enabled     none", "core        [broker]"]


def test_an_unowned_table_exits_2_and_names_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "config.toml"
    config.write_text("[weather]\nlatitude = 1.0\n", encoding="utf-8")

    assert main(["--config", str(config), "check-config"]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "[weather] — a table neither core nor an enabled add-on owns" in captured.err


def test_a_table_under_an_enabled_add_on_s_table_is_its_own(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "config.toml"
    config.write_text(
        '[addons]\nenabled = ["sample"]\n\n[sample.weather]\nlatitude = 1.0\n', encoding="utf-8"
    )

    assert main(["--config", str(config), "check-config"]) == 0

    assert capsys.readouterr().out.splitlines()[2] == "sample      [sample]"


def test_with_no_add_on_enabled_the_plan_names_only_core(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "config.toml"
    config.write_text("", encoding="utf-8")

    assert main(["--config", str(config), "install-plan"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert not any(line.startswith("addon ") for line in lines)
    assert [line for line in lines if line.startswith("package ")] == ["package home-monitoring"]


def test_an_add_on_that_is_enabled_but_not_installed_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "config.toml"
    config.write_text('[addons]\nenabled = ["absent"]\n', encoding="utf-8")

    assert main(["--config", str(config), "install-plan"]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "absent" in captured.err


def test_with_no_add_on_enabled_the_acl_is_the_tracked_core_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "config.toml"
    config.write_text("", encoding="utf-8")

    assert main(["--config", str(config), "acl"]) == 0

    assert capsys.readouterr().out == ACL.read_text(encoding="utf-8") == render()
