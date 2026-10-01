from pathlib import Path

import pytest

from home_platform.bus.__main__ import main
from home_platform.profile import ENV_KEY

KEYS = ("MQTT_HOST", "MQTT_PORT", "MQTT_USERNAME", "MQTT_PASSWORD")


@pytest.fixture
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (*KEYS, ENV_KEY):
        monkeypatch.delenv(key, raising=False)


def run(monkeypatch: pytest.MonkeyPatch, env_file: Path) -> int:
    monkeypatch.setattr(
        "sys.argv", ["python -m home_platform.bus", "--env-file", str(env_file), "check-config"]
    )
    return main()


def test_an_anonymous_broker_is_reported_and_accepted_in_development(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(monkeypatch, tmp_path / ".env") == 0
    printed = capsys.readouterr().out
    assert "profile     development" in printed
    assert "broker      localhost:1883" in printed
    assert "credential  none" in printed


def test_the_password_is_never_printed(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("MQTT_USERNAME=platform\nMQTT_PASSWORD=hunter2\n", encoding="utf-8")
    assert run(monkeypatch, env_file) == 0
    printed = capsys.readouterr().out
    assert "platform" in printed
    assert "hunter2" not in printed


def test_half_a_credential_exits_non_zero(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("MQTT_USERNAME=platform\n", encoding="utf-8")
    assert run(monkeypatch, env_file) == 2
    assert "MQTT_PASSWORD" in capsys.readouterr().err


def test_a_refusal_never_echoes_the_values_it_was_given(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("MQTT_PORT=99999\nMQTT_PASSWORD=hunter2\n", encoding="utf-8")
    assert run(monkeypatch, env_file) == 2
    complaint = capsys.readouterr().err
    assert "port" in complaint
    assert "hunter2" not in complaint
    assert "99999" not in complaint


def test_an_unknown_profile_exits_non_zero(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(ENV_KEY, "staging")
    assert run(monkeypatch, tmp_path / ".env") == 2
    assert "is not a profile" in capsys.readouterr().err
