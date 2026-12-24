from datetime import time
from pathlib import Path

import pytest

from briefing_agent.__main__ import check_config
from briefing_agent.config import ConfigError, kept_awake, load_config
from home_platform.profile import Profile

AGENT = '[briefing]\nsend_at = "06:45"\n\n[briefing.weather]\nlatitude = 1.0\nlongitude = 2.0\n\n'
TELEGRAM = "[briefing.telegram]\nchat_id = 1\n"


def written(tmp_path: Path, sleep: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(f"{AGENT}{TELEGRAM}{sleep}", encoding="utf-8")
    return path


def test_the_example_config_keeps_the_pi_awake_for_the_briefing(
    example_config_path: Path,
) -> None:
    config = load_config(example_config_path)

    assert kept_awake(example_config_path, config) == time(6, 45)


def test_a_send_time_among_the_awake_times_passes_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = written(tmp_path, '\n[sleep]\nawake_at = ["18:00", "06:45"]\n')

    assert check_config(Profile.DEVELOPMENT, load_config(path), path) == 0

    assert "briefing    06:45:00 Europe/Berlin, in [sleep] awake_at" in capsys.readouterr().out


@pytest.mark.parametrize(
    "sleep",
    [
        pytest.param("", id="no sleep table"),
        pytest.param("\n[sleep]\nawake_at = []\n", id="no awake time"),
        pytest.param('\n[sleep]\nawake_at = ["06:35"]\n', id="another time"),
    ],
)
def test_a_send_time_the_pi_may_sleep_through_fails_the_check(tmp_path: Path, sleep: str) -> None:
    path = written(tmp_path, sleep)

    with pytest.raises(ConfigError, match=r"send_at 06:45 is not in \[sleep\] awake_at"):
        check_config(Profile.DEVELOPMENT, load_config(path), path)


def test_an_unusable_sleep_table_fails_the_check_without_echoing_it(tmp_path: Path) -> None:
    path = written(tmp_path, '\n[sleep]\nawake_at = ["hunter2"]\n')

    with pytest.raises(ConfigError, match=r"\[sleep\]") as refused:
        kept_awake(path, load_config(path))

    assert "hunter2" not in str(refused.value)


def test_a_production_state_db_outside_the_agent_s_directory_fails_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        f'[briefing.general]\nstate_db = "{tmp_path / "state.db"}"\n\n{AGENT}{TELEGRAM}',
        encoding="utf-8",
    )

    assert check_config(Profile.PRODUCTION, load_config(path), path) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "outside /var/lib/briefing-agent" in captured.err
