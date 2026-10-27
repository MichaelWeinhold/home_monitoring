from datetime import UTC, datetime
from pathlib import Path

import pytest

from home_platform.bus import contracts
from home_platform.bus.mqtt import MqttBus, Will, will_message
from home_platform.bus.settings import broker_settings
from home_platform.bus.topics import BusError, decode
from home_platform.profile import Profile
from home_platform.secrets import ENV_KEY

UNIT = "platform-notifier.service"
KEYS = ("MQTT_HOST", "MQTT_PORT", "PLATFORM_MQTT_USERNAME", "PLATFORM_MQTT_PASSWORD", ENV_KEY)


@pytest.fixture(autouse=True)
def _unset(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)


def granted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **files: str) -> None:
    for name, value in files.items():
        (tmp_path / name.replace("_", "-")).write_text(value, encoding="utf-8")
    monkeypatch.setenv(ENV_KEY, str(tmp_path))


def test_defaults_point_at_a_local_broker() -> None:
    settings = broker_settings("notifier", Profile.DEVELOPMENT, UNIT)
    assert (settings.host, settings.port) == ("localhost", 1883)
    assert settings.username is None
    assert settings.is_anonymous is True


def config(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(body, encoding="utf-8")
    return path


def test_the_broker_table_overrides_the_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PLATFORM_MQTT_USERNAME", "platform")
    monkeypatch.setenv("PLATFORM_MQTT_PASSWORD", "secret")
    path = config(tmp_path, "[broker]\nhost = 'pi.local'\nport = 8883\n")
    settings = broker_settings("notifier", Profile.DEVELOPMENT, UNIT, config=path)
    assert (settings.host, settings.port) == ("pi.local", 8883)
    assert (settings.username, settings.password) == ("platform", "secret")
    assert settings.is_anonymous is False


def test_a_config_without_a_broker_table_takes_the_defaults(tmp_path: Path) -> None:
    path = config(tmp_path, "[briefing]\nsend_at = '06:45'\n")
    settings = broker_settings("notifier", Profile.DEVELOPMENT, UNIT, config=path)
    assert (settings.host, settings.port) == ("localhost", 1883)


def test_the_old_host_keys_are_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MQTT_HOST", "pi.local")
    monkeypatch.setenv("MQTT_PORT", "8883")
    settings = broker_settings("notifier", Profile.DEVELOPMENT, UNIT)
    assert (settings.host, settings.port) == ("localhost", 1883)


def test_the_env_file_is_read(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "PLATFORM_MQTT_USERNAME=platform\nPLATFORM_MQTT_PASSWORD=secret\n", encoding="utf-8"
    )
    settings = broker_settings("notifier", Profile.DEVELOPMENT, UNIT, env_file=env_file)
    assert settings.username == "platform"


def test_the_old_key_is_no_longer_a_credential(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MQTT_USERNAME", "platform")
    monkeypatch.setenv("MQTT_PASSWORD", "secret")
    assert broker_settings("notifier", Profile.DEVELOPMENT, UNIT).is_anonymous is True


def test_an_unusable_port_is_refused(tmp_path: Path) -> None:
    path = config(tmp_path, "[broker]\nport = 99999\n")
    with pytest.raises(BusError, match=r"\[broker\] .* is invalid: port"):
        broker_settings("notifier", Profile.DEVELOPMENT, UNIT, config=path)


def test_an_unknown_broker_key_is_refused(tmp_path: Path) -> None:
    path = config(tmp_path, "[broker]\npassword = 'hunter2'\n")
    with pytest.raises(BusError, match="password") as refused:
        broker_settings("notifier", Profile.DEVELOPMENT, UNIT, config=path)
    assert "hunter2" not in str(refused.value)


@pytest.mark.parametrize(
    ("given", "missing"),
    [("PLATFORM_MQTT_USERNAME", "mqtt-password"), ("PLATFORM_MQTT_PASSWORD", "mqtt-username")],
)
def test_half_a_credential_is_refused_in_development(
    given: str, missing: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(given, "half")
    with pytest.raises(BusError, match=missing):
        broker_settings("notifier", Profile.DEVELOPMENT, UNIT)


def test_a_refusal_carries_no_value_it_was_given(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLATFORM_MQTT_PASSWORD", "hunter2")
    with pytest.raises(BusError) as refused:
        broker_settings("notifier", Profile.DEVELOPMENT, UNIT)
    assert "mqtt-username" in str(refused.value)
    assert "hunter2" not in str(refused.value)
    assert "input_value" not in str(refused.value)


def test_production_reads_the_credentials_systemd_supplies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    granted(tmp_path, monkeypatch, mqtt_username="platform\n", mqtt_password="secret\n")
    settings = broker_settings("notifier", Profile.PRODUCTION, UNIT)
    assert (settings.username, settings.password) == ("platform", "secret")


def test_production_ignores_a_credential_in_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    granted(tmp_path, monkeypatch, mqtt_username="platform", mqtt_password="secret")
    monkeypatch.setenv("PLATFORM_MQTT_PASSWORD", "from-the-environment")
    assert broker_settings("notifier", Profile.PRODUCTION, UNIT).password == "secret"


def test_production_refuses_an_anonymous_broker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    granted(tmp_path, monkeypatch)
    with pytest.raises(BusError, match=r"mqtt-username, stored as platform\.mqtt-username"):
        broker_settings("notifier", Profile.PRODUCTION, UNIT)


def test_production_refuses_half_a_credential_without_printing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    granted(tmp_path, monkeypatch, mqtt_password="hunter2")
    with pytest.raises(BusError, match="mqtt-username") as refused:
        broker_settings("notifier", Profile.PRODUCTION, UNIT)
    assert "hunter2" not in str(refused.value)


def test_production_refuses_to_start_without_a_credentials_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "PLATFORM_MQTT_USERNAME=platform\nPLATFORM_MQTT_PASSWORD=secret\n", encoding="utf-8"
    )
    with pytest.raises(BusError, match=ENV_KEY):
        broker_settings("notifier", Profile.PRODUCTION, UNIT, env_file=env_file)


def test_development_still_talks_to_an_anonymous_broker() -> None:
    settings = broker_settings("notifier", Profile.DEVELOPMENT, UNIT)
    assert settings.is_anonymous is True


def test_the_will_announces_the_service_as_offline() -> None:
    offline = contracts.SystemStatus(
        service="notifier",
        state=contracts.ServiceState.OFFLINE,
        detail="connection lost",
        at=datetime(2026, 9, 1, 6, 45, tzinfo=UTC),
    )
    will = will_message(Will(contracts.service_status("notifier"), offline))

    assert will.topic == "home/system/notifier/status"
    assert will.retain is True
    assert isinstance(will.payload, bytes)
    assert decode(contracts.SystemStatus, will.payload) == offline


async def test_publishing_before_the_broker_answers_is_an_error() -> None:
    bus = MqttBus(broker_settings("notifier", Profile.DEVELOPMENT, UNIT))
    with pytest.raises(BusError, match="not connected"):
        await bus.publish(
            contracts.service_status("notifier"),
            contracts.SystemStatus(
                service="notifier",
                state=contracts.ServiceState.ONLINE,
                at=datetime(2026, 9, 1, 6, 45, tzinfo=UTC),
            ),
        )
