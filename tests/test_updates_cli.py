from collections.abc import Iterator
from pathlib import Path

import pytest
import structlog

from home_platform.profile import ENV_KEY
from home_platform.updates.__main__ import main
from home_platform.updates.state import STALE_AFTER

CREDENTIAL = "PLATFORM_MQTT_USERNAME=platform\nPLATFORM_MQTT_PASSWORD=secret-not-to-be-printed\n"


@pytest.fixture(autouse=True)
def restore_structlog() -> Iterator[None]:
    yield
    structlog.reset_defaults()


def env_file(tmp_path: Path, body: str = CREDENTIAL) -> Path:
    path = tmp_path / ".env"
    path.write_text(body, encoding="utf-8")
    return path


def config(tmp_path: Path) -> Path:
    path = tmp_path / "config.toml"
    path.write_text("[broker]\nhost = 'localhost'\n", encoding="utf-8")
    return path


def argv(tmp_path: Path, env: Path, command: str) -> list[str]:
    return [
        "platform-updates",
        "--config",
        str(config(tmp_path)),
        "--env-file",
        str(env),
        command,
    ]


def run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, command: str = "check-config") -> int:
    monkeypatch.delenv(ENV_KEY, raising=False)
    monkeypatch.setattr("sys.argv", argv(tmp_path, env_file(tmp_path), command))
    return main()


def test_check_config_reports_what_it_would_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(monkeypatch, tmp_path) == 0

    printed = capsys.readouterr().out
    assert "home/system/updates/status, retained" in printed
    assert "only when something is due" in printed
    assert f"stale after {STALE_AFTER.days} days" in printed
    assert "apt list --upgradable" in printed
    assert "rpi-eeprom-update" in printed


def test_check_config_names_the_capabilities_it_does_not_have(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(monkeypatch, tmp_path) == 0

    assert "packages no" in capsys.readouterr().out


def test_check_config_prints_no_credential(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(monkeypatch, tmp_path) == 0

    captured = capsys.readouterr()
    assert "secret-not-to-be-printed" not in captured.out
    assert "secret-not-to-be-printed" not in captured.err


def test_a_broker_credential_half_given_is_refused_without_leaking_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(ENV_KEY, raising=False)
    monkeypatch.delenv("PLATFORM_MQTT_USERNAME", raising=False)
    monkeypatch.delenv("PLATFORM_MQTT_PASSWORD", raising=False)
    half = env_file(tmp_path, "PLATFORM_MQTT_PASSWORD=secret-not-to-be-printed\n")
    monkeypatch.setattr("sys.argv", argv(tmp_path, half, "run"))

    assert main() == 2

    captured = capsys.readouterr()
    assert "secret-not-to-be-printed" not in captured.out
    assert "secret-not-to-be-printed" not in captured.err


def test_an_unknown_profile_is_refused_before_anything_is_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(ENV_KEY, "neither")
    monkeypatch.setattr("sys.argv", argv(tmp_path, env_file(tmp_path), "check-config"))

    assert main() == 2
