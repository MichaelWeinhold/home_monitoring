from pathlib import Path

import pytest

from home_platform.__main__ import main


def test_the_example_config_is_accepted_and_each_table_shown_with_its_owner(
    example_config_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--config", str(example_config_path), "check-config"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "enabled     briefing, giveaways"
    assert lines[1] == "core        [addons], [broker], [notifier], [sleep]"
    assert lines[2].startswith("briefing    [briefing], [drafts], [general]")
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
    assert "[weather], which is briefing's" in captured.err
