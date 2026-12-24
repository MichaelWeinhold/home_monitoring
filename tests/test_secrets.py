from pathlib import Path

import pytest

from home_platform.addons import installed
from home_platform.profile import Profile
from home_platform.registry import Credential
from home_platform.secrets import (
    ENV_KEY,
    SecretsError,
    credentials,
    described,
    environment,
    main,
    required,
)

UNIT = "platform-notifier.service"
TOKEN = "mqtt-password"
KEY = "telegram-bot-token"
VALUE = "123:secret-not-to-be-printed"


@pytest.fixture(autouse=True)
def _unset(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (ENV_KEY, "NOTIFIER_MQTT_PASSWORD", "NOTIFIER_TELEGRAM_BOT_TOKEN"):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "credentials"
    path.mkdir()
    monkeypatch.setenv(ENV_KEY, str(path))
    return path


def test_the_development_key_is_the_owner_and_the_name() -> None:
    assert Credential("telegram-bot-token", "notifier.telegram-bot-token").env_key == (
        "NOTIFIER_TELEGRAM_BOT_TOKEN"
    )
    assert Credential("mqtt-password", "notifier.mqtt-password").env_key == (
        "NOTIFIER_MQTT_PASSWORD"
    )


def test_development_reads_the_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"NOTIFIER_MQTT_PASSWORD={VALUE}\n", encoding="utf-8")

    assert credentials(UNIT, (TOKEN,), Profile.DEVELOPMENT, env_file) == {TOKEN: VALUE}


def test_development_lets_the_environment_override_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("NOTIFIER_MQTT_PASSWORD=from-the-file\n", encoding="utf-8")
    monkeypatch.setenv("NOTIFIER_MQTT_PASSWORD", VALUE)

    assert credentials(UNIT, (TOKEN,), Profile.DEVELOPMENT, env_file) == {TOKEN: VALUE}


def test_a_blank_value_is_a_missing_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"NOTIFIER_MQTT_PASSWORD={VALUE}\n", encoding="utf-8")
    monkeypatch.setenv("NOTIFIER_MQTT_PASSWORD", "  ")

    assert environment(env_file)["NOTIFIER_MQTT_PASSWORD"] == VALUE


def test_development_leaves_a_missing_credential_to_the_loader() -> None:
    assert credentials(UNIT, (TOKEN, KEY), Profile.DEVELOPMENT) == {}


def test_production_reads_the_credentials_directory(directory: Path) -> None:
    (directory / TOKEN).write_text(f"{VALUE}\n", encoding="utf-8")

    assert credentials(UNIT, (TOKEN,), Profile.PRODUCTION) == {TOKEN: VALUE}


def test_production_never_reads_the_environment_or_the_env_file(
    directory: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (directory / TOKEN).write_text(VALUE, encoding="utf-8")
    env_file = tmp_path / ".env"
    env_file.write_text("NOTIFIER_TELEGRAM_BOT_TOKEN=from-the-file\n", encoding="utf-8")
    monkeypatch.setenv("NOTIFIER_TELEGRAM_BOT_TOKEN", "from-the-environment")

    assert credentials(UNIT, (TOKEN, KEY), Profile.PRODUCTION, env_file) == {TOKEN: VALUE}


def test_production_refuses_an_unset_directory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOTIFIER_MQTT_PASSWORD", VALUE)

    with pytest.raises(SecretsError, match=ENV_KEY):
        credentials(UNIT, (TOKEN,), Profile.PRODUCTION)


def test_production_names_a_missing_required_credential(directory: Path) -> None:
    with pytest.raises(SecretsError, match=r"mqtt-password, stored as notifier\.mqtt-pass"):
        credentials(UNIT, (TOKEN,), Profile.PRODUCTION)


def test_production_treats_an_empty_required_credential_as_missing(directory: Path) -> None:
    (directory / TOKEN).write_text("\n", encoding="utf-8")

    with pytest.raises(SecretsError, match="did not supply it"):
        credentials(UNIT, (TOKEN,), Profile.PRODUCTION)


def test_production_skips_a_missing_optional_credential(directory: Path) -> None:
    assert credentials(UNIT, (KEY,), Profile.PRODUCTION) == {}


def test_a_credential_that_is_not_text_is_refused_without_its_bytes(directory: Path) -> None:
    (directory / TOKEN).write_bytes(b"\xff\xfe" + VALUE.encode())

    with pytest.raises(SecretsError, match="is not UTF-8") as refused:
        credentials(UNIT, (TOKEN,), Profile.PRODUCTION)

    assert "0xff" not in str(refused.value)
    assert VALUE not in str(refused.value)


@pytest.mark.parametrize("profile", list(Profile))
def test_a_credential_the_unit_does_not_declare_is_refused(
    profile: Profile, directory: Path
) -> None:
    (directory / "bot-token").write_text(VALUE, encoding="utf-8")

    with pytest.raises(SecretsError, match="declares no credential bot-token"):
        credentials(UNIT, ("bot-token",), profile)


def test_a_unit_outside_the_registry_has_no_credentials() -> None:
    with pytest.raises(SecretsError, match=r"nowhere\.service"):
        credentials("nowhere.service", (TOKEN,), Profile.DEVELOPMENT)


@pytest.mark.parametrize(
    ("unit", "description"),
    [
        pytest.param(
            "platform-notifier.service",
            "notifier.telegram-bot-token (optional), notifier.mqtt-password",
            id="by where its credentials are stored",
        ),
        pytest.param("unknown.service", "none", id="a unit without credentials"),
    ],
)
def test_production_describes_a_unit_by_its_credentials(unit: str, description: str) -> None:
    assert described(unit, Profile.PRODUCTION) == description


def test_development_describes_a_unit_by_its_env_keys_and_marks_the_optional() -> None:
    assert described(UNIT, Profile.DEVELOPMENT) == (
        "NOTIFIER_TELEGRAM_BOT_TOKEN (optional), NOTIFIER_MQTT_PASSWORD"
    )


def test_core_alone_requires_its_broker_passwords_once_each() -> None:
    added = {
        credential.store
        for addon in installed().values()
        for unit in addon.units
        for credential in unit.credentials
    }

    assert tuple(store for store in required() if store not in added) == (
        "ui.mqtt-password",
        "notifier.mqtt-password",
        "sentinel.mqtt-password",
        "metrics.mqtt-password",
        "readings.mqtt-password",
        "updates.mqtt-password",
    )


def test_the_command_prints_one_store_per_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.argv", ["python -m home_platform.secrets", "required"])

    assert main() == 0
    assert capsys.readouterr().out.splitlines() == list(required())
