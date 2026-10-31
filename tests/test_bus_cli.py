from pathlib import Path

import pytest

from home_platform.bus.__main__ import BROKER_UNITS, main
from home_platform.bus.mqtt import Attempt, Reach
from home_platform.bus.settings import BrokerSettings
from home_platform.profile import ENV_KEY

KEYS = ("MQTT_HOST", "MQTT_PORT", "UI_MQTT_PASSWORD", "NOTIFIER_MQTT_PASSWORD")
CREDENTIAL = "UI_MQTT_PASSWORD=hunter2\nNOTIFIER_MQTT_PASSWORD=swordfish\n"


@pytest.fixture
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (*KEYS, ENV_KEY):
        monkeypatch.delenv(key, raising=False)


def run(
    monkeypatch: pytest.MonkeyPatch,
    env_file: Path,
    command: str = "check-config",
    unit: tuple[str, ...] = (),
) -> int:
    config = env_file.parent / "config.toml"
    if not config.exists():
        config.write_text("[broker]\nport = 1883\n", encoding="utf-8")
    monkeypatch.setattr(
        "sys.argv",
        [
            "python -m home_platform.bus",
            "--config",
            str(config),
            "--env-file",
            str(env_file),
            *unit,
            command,
        ],
    )
    return main()


def answer(monkeypatch: pytest.MonkeyPatch, offered: Attempt, without: Attempt) -> None:
    async def attempt(_: BrokerSettings, *, anonymous: bool = False) -> Attempt:
        return without if anonymous else offered

    monkeypatch.setattr("home_platform.bus.__main__.attempt_connection", attempt)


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
    assert "credentials UI_MQTT_PASSWORD" in printed


def test_check_config_reads_no_credential_so_production_needs_no_directory(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setenv(ENV_KEY, "production")
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    assert run(monkeypatch, tmp_path / ".env") == 0
    assert "credentials ui.mqtt-password" in capsys.readouterr().out


def test_check_broker_under_production_needs_the_credentials_systemd_supplies(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setenv(ENV_KEY, "production")
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    assert run(monkeypatch, tmp_path / ".env", "check-broker") == 2
    assert "CREDENTIALS_DIRECTORY" in capsys.readouterr().err


def test_the_password_is_never_printed(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(CREDENTIAL, encoding="utf-8")
    unreachable = Attempt(Reach.UNREACHABLE, "MqttError: [Errno 61] Connection refused")
    answer(monkeypatch, unreachable, unreachable)
    assert run(monkeypatch, env_file, "check-broker") == 2
    printed = capsys.readouterr().out
    assert "platform-ui, with a password of 7 characters" in printed
    assert "hunter2" not in printed


def test_check_broker_names_each_unit_by_its_own_account(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(CREDENTIAL, encoding="utf-8")
    answer(monkeypatch, Attempt(Reach.ACCEPTED), Attempt(Reach.REFUSED, "Not authorized"))
    unit = ("--unit", "platform-notifier.service")
    assert run(monkeypatch, env_file, "check-broker", unit) == 0
    printed = capsys.readouterr().out
    assert "notifier, with a password of 9 characters" in printed
    assert "as notifier accepted" in printed
    assert "swordfish" not in printed


def test_every_broker_unit_can_be_checked() -> None:
    assert BROKER_UNITS == (
        "platform-ui.service",
        "platform-notifier.service",
        "platform-sentinel.service",
        "platform-metrics.service",
        "platform-updates.service",
    )


def test_an_unknown_profile_exits_non_zero(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(ENV_KEY, "staging")
    assert run(monkeypatch, tmp_path / ".env") == 2
    assert "is not a profile" in capsys.readouterr().err


def test_a_broker_that_takes_an_anonymous_client_enforces_nothing(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    accepted = Attempt(Reach.ACCEPTED)
    answer(monkeypatch, accepted, accepted)
    assert run(monkeypatch, tmp_path / ".env", "check-broker") == 0
    printed = capsys.readouterr().out
    assert "anonymous   accepted" in printed
    assert "verdict     it accepts anonymous clients, so it enforces nothing" in printed
    assert "as " not in printed


def test_a_credential_an_anonymous_broker_ignored_is_not_a_credential_it_checked(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(CREDENTIAL, encoding="utf-8")
    accepted = Attempt(Reach.ACCEPTED)
    answer(monkeypatch, accepted, accepted)
    assert run(monkeypatch, env_file, "check-broker") == 0
    printed = capsys.readouterr().out
    assert "as platform-ui accepted" in printed
    assert "ignored, not checked" in printed
    assert "hunter2" not in printed


def test_a_refused_anonymous_client_and_an_accepted_account_is_enforcement(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(CREDENTIAL, encoding="utf-8")
    answer(monkeypatch, Attempt(Reach.ACCEPTED), Attempt(Reach.REFUSED, "Not authorized"))
    assert run(monkeypatch, env_file, "check-broker") == 0
    printed = capsys.readouterr().out
    assert "anonymous   refused — Not authorized" in printed
    assert "verdict     it enforces credentials, and this account is accepted" in printed


def test_an_account_the_broker_refuses_exits_one_and_names_who_is_locked_out(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(CREDENTIAL, encoding="utf-8")
    refused = Attempt(Reach.REFUSED, "Bad user name or password")
    answer(monkeypatch, refused, refused)
    assert run(monkeypatch, env_file, "check-broker") == 1
    printed = capsys.readouterr().out
    assert "verdict     it enforces credentials and refuses this account" in printed
    assert "loopback included" in printed


def test_a_broker_that_cannot_be_reached_exits_two_and_claims_nothing(
    clean_environment: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    unreachable = Attempt(Reach.UNREACHABLE, "MqttError: [Errno 61] Connection refused")
    answer(monkeypatch, unreachable, unreachable)
    assert run(monkeypatch, tmp_path / ".env", "check-broker") == 2
    printed = capsys.readouterr().out
    assert "verdict     it could not be reached, so nothing is proven" in printed
