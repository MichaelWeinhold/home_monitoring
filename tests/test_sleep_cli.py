from collections.abc import Iterator
from pathlib import Path

import pytest
import structlog

from home_platform.profile import ENV_KEY, Layout
from home_platform.sleep.__main__ import main
from home_platform.sleep.schedule import FILENAME, Schedule, Window, write

NIGHTS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
AWAKE = '[sleep]\nawake_at = ["06:45"]\n'


@pytest.fixture(autouse=True)
def restore_structlog() -> Iterator[None]:
    yield
    structlog.reset_defaults()


@pytest.fixture
def state(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.delenv(ENV_KEY, raising=False)
    monkeypatch.setattr(
        "home_platform.sleep.schedule.layout", lambda _: Layout(tmp_path, tmp_path / "journal")
    )
    return tmp_path / FILENAME


def window(**values: object) -> Window:
    return Window.model_validate({"days": NIGHTS, "start": "23:00", "end": "06:30", **values})


def run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, config: str = AWAKE) -> int:
    settings = tmp_path / "config.toml"
    settings.write_text(config, encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["pi-sleep", "--config", str(settings), "check-config"])
    return main()


def refuse_every_read(monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(*_: object, **__: object) -> str:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "read_text", denied)


def test_an_absent_schedule_is_reported_as_never_sleeping(
    state: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(monkeypatch, tmp_path) == 0
    printed = capsys.readouterr().out

    assert "window      none — the host never sleeps" in printed
    assert "now         outside every window" in printed


def test_a_stored_window_is_reported_as_itself(
    state: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write(state, Schedule(sleep=window()))

    assert run(monkeypatch, tmp_path) == 0

    assert "window      mon tue wed thu fri sat sun 23:00-06:30" in capsys.readouterr().out


def test_a_schedule_that_cannot_be_read_is_not_reported_as_never_sleeping(
    state: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write(state, Schedule(sleep=window()))
    refuse_every_read(monkeypatch)

    code = run(monkeypatch, tmp_path)
    printed = capsys.readouterr().out

    assert "none — the host never sleeps" not in printed
    assert "could not be read" in printed
    assert "Permission denied" in printed
    assert code == 0


def test_a_schedule_that_cannot_be_read_claims_nothing_about_the_window_now(
    state: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write(state, Schedule(sleep=window()))
    refuse_every_read(monkeypatch)

    assert run(monkeypatch, tmp_path) == 0
    printed = capsys.readouterr().out

    assert "outside every window" not in printed
    assert "in a window until" not in printed


def test_a_window_that_covers_an_awake_time_is_still_refused(
    state: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write(state, Schedule(sleep=window(end="07:00")))

    assert run(monkeypatch, tmp_path) == 2

    assert "refused     the window covers 06:45" in capsys.readouterr().err


def test_the_awake_times_are_reported_from_the_sleep_table(
    state: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(monkeypatch, tmp_path, '[sleep]\nawake_at = ["06:45", "18:00"]\n') == 0

    assert "awake at    06:45, 18:00 from [sleep]" in capsys.readouterr().out


def test_a_configuration_with_no_awake_times_passes_with_a_window(
    state: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write(state, Schedule(sleep=window(end="07:00")))

    assert run(monkeypatch, tmp_path, "[addons]\nenabled = []\n") == 0

    assert "awake at    none" in capsys.readouterr().out


def test_an_invalid_sleep_table_fails_the_check(
    state: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(monkeypatch, tmp_path, '[sleep]\nawake_at = ["noon"]\n') == 2

    assert "awake at    [sleep]" in capsys.readouterr().err
