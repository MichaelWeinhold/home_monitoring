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
KEYS = ("MQTT_HOST", "MQTT_PORT", "NOTIFIER_MQTT_PASSWORD", "PLATFORM_MQTT_PASSWORD", ENV_KEY)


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
    monkeypatch.setenv("NOTIFIER_MQTT_PASSWORD", "secret")
    path = config(tmp_path, "[broker]\nhost = 'pi.local'\nport = 8883\n")
    settings = broker_settings("notifier", Profile.DEVELOPMENT, UNIT, config=path)
    assert (settings.host, settings.port) == ("pi.local", 8883)
    assert (settings.username, settings.password) == ("notifier", "secret")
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
    env_file.write_text("NOTIFIER_MQTT_PASSWORD=secret\n", encoding="utf-8")
    settings = broker_settings("notifier", Profile.DEVELOPMENT, UNIT, env_file=env_file)
    assert settings.username == "notifier"


@pytest.mark.parametrize("key", ["MQTT_PASSWORD", "PLATFORM_MQTT_PASSWORD"])
def test_an_old_key_is_no_longer_a_credential(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(key, "secret")
    assert broker_settings("notifier", Profile.DEVELOPMENT, UNIT).is_anonymous is True


@pytest.mark.parametrize(
    ("unit", "username"),
    [
        ("platform-ui.service", "platform-ui"),
        ("platform-notifier.service", "notifier"),
        ("platform-sentinel.service", "sentinel"),
        ("platform-metrics.service", "metrics"),
        ("platform-updates.service", "updates"),
    ],
)
def test_each_unit_connects_as_its_own_bus_name(
    unit: str, username: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    granted(tmp_path, monkeypatch, mqtt_password="secret")
    settings = broker_settings("check", Profile.PRODUCTION, unit)
    assert (settings.username, settings.password) == (username, "secret")


def test_a_unit_without_a_bus_name_has_no_broker_account() -> None:
    with pytest.raises(BusError, match="no bus name"):
        broker_settings("agent", Profile.DEVELOPMENT, "briefing-agent.service")


def test_an_unusable_port_is_refused(tmp_path: Path) -> None:
    path = config(tmp_path, "[broker]\nport = 99999\n")
    with pytest.raises(BusError, match=r"\[broker\] .* is invalid: port"):
        broker_settings("notifier", Profile.DEVELOPMENT, UNIT, config=path)


def test_an_unknown_broker_key_is_refused(tmp_path: Path) -> None:
    path = config(tmp_path, "[broker]\npassword = 'hunter2'\n")
    with pytest.raises(BusError, match="password") as refused:
        broker_settings("notifier", Profile.DEVELOPMENT, UNIT, config=path)
    assert "hunter2" not in str(refused.value)


def test_a_refusal_carries_no_value_it_was_given(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOTIFIER_MQTT_PASSWORD", "hunter2")
    monkeypatch.setattr("home_platform.bus.settings.account", lambda _: None)
    with pytest.raises(BusError) as refused:
        broker_settings("notifier", Profile.DEVELOPMENT, UNIT)
    assert "a username and a password, or neither" in str(refused.value)
    assert "hunter2" not in str(refused.value)
    assert "input_value" not in str(refused.value)


def test_production_reads_the_credentials_systemd_supplies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    granted(tmp_path, monkeypatch, mqtt_password="secret\n")
    settings = broker_settings("notifier", Profile.PRODUCTION, UNIT)
    assert (settings.username, settings.password) == ("notifier", "secret")


def test_production_ignores_a_credential_in_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    granted(tmp_path, monkeypatch, mqtt_password="secret")
    monkeypatch.setenv("NOTIFIER_MQTT_PASSWORD", "from-the-environment")
    assert broker_settings("notifier", Profile.PRODUCTION, UNIT).password == "secret"


def test_production_refuses_an_anonymous_broker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    granted(tmp_path, monkeypatch)
    with pytest.raises(BusError, match=r"mqtt-password, stored as notifier\.mqtt-password"):
        broker_settings("notifier", Profile.PRODUCTION, UNIT)


def test_production_refuses_to_start_without_a_credentials_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("NOTIFIER_MQTT_PASSWORD=secret\n", encoding="utf-8")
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
