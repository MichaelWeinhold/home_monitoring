from datetime import UTC, datetime
from pathlib import Path

import pytest

from home_platform.bus import contracts
from home_platform.bus.mqtt import MqttBus, Will, will_message
from home_platform.bus.settings import broker_settings
from home_platform.bus.topics import BusError, decode


def test_defaults_point_at_a_local_broker(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("MQTT_HOST", "MQTT_PORT", "MQTT_USERNAME", "MQTT_PASSWORD"):
        monkeypatch.delenv(key, raising=False)
    settings = broker_settings("notifier")
    assert (settings.host, settings.port) == ("localhost", 1883)
    assert settings.username is None


def test_environment_overrides_the_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MQTT_HOST", "pi.local")
    monkeypatch.setenv("MQTT_PORT", "8883")
    monkeypatch.setenv("MQTT_USERNAME", "platform")
    monkeypatch.setenv("MQTT_PASSWORD", "secret")
    settings = broker_settings("notifier")
    assert (settings.host, settings.port) == ("pi.local", 8883)
    assert (settings.username, settings.password) == ("platform", "secret")


def test_the_env_file_is_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("MQTT_HOST", "MQTT_USERNAME"):
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("MQTT_HOST=pi.local\nMQTT_USERNAME=platform\n", encoding="utf-8")
    settings = broker_settings("notifier", env_file)
    assert (settings.host, settings.username) == ("pi.local", "platform")


def test_an_unusable_port_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MQTT_PORT", "99999")
    with pytest.raises(BusError, match="broker settings are invalid"):
        broker_settings("notifier")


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
    bus = MqttBus(broker_settings("notifier"))
    with pytest.raises(BusError, match="not connected"):
        await bus.publish(
            contracts.service_status("notifier"),
            contracts.SystemStatus(
                service="notifier",
                state=contracts.ServiceState.ONLINE,
                at=datetime(2026, 9, 1, 6, 45, tzinfo=UTC),
            ),
        )
