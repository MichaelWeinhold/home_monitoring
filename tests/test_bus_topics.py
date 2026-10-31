from datetime import UTC, datetime

import pytest
from pydantic import Field

from home_platform.bus import contracts
from home_platform.bus.topics import (
    BusError,
    Model,
    Pattern,
    decode,
    encode,
    filter_of,
    matches,
    parse,
    render,
)


class Sample(Model):
    name: str = Field(min_length=1)
    at: datetime


SAMPLE = Pattern("home/{room}/{device}/value", Sample)


def test_topic_renders_its_parameters() -> None:
    topic = SAMPLE.topic(room="kitchen", device="temperature")
    assert topic.path == "home/kitchen/temperature/value"
    assert topic.payload is Sample
    assert topic.retain is False


def test_pattern_carries_the_retain_policy() -> None:
    assert contracts.service_status("briefing-agent").retain is True
    assert contracts.telegram_notification("metrics").retain is False


def test_missing_parameter_is_refused() -> None:
    with pytest.raises(BusError, match="missing parameters"):
        SAMPLE.topic(room="kitchen")


def test_unknown_parameter_is_refused() -> None:
    with pytest.raises(BusError, match="unknown parameters"):
        SAMPLE.topic(room="kitchen", device="temperature", extra="nope")


@pytest.mark.parametrize("value", ["kitchen/extra", "kit+chen", "kitchen#", ""])
def test_parameter_cannot_forge_extra_topic_levels(value: str) -> None:
    with pytest.raises(BusError, match="invalid value"):
        SAMPLE.topic(room=value, device="temperature")


def test_filter_replaces_every_placeholder() -> None:
    assert filter_of("home/{room}/{device}/value") == "home/+/+/value"
    assert filter_of("home/system/uptime") == "home/system/uptime"


def test_parse_extracts_the_placeholders() -> None:
    assert parse("home/{room}/{device}/value", "home/kitchen/temperature/value") == {
        "room": "kitchen",
        "device": "temperature",
    }


@pytest.mark.parametrize(
    "path",
    [
        "home/kitchen/value",
        "away/kitchen/temperature/value",
        "home/kitchen/temperature/value/extra",
    ],
)
def test_parse_refuses_a_path_from_another_topic(path: str) -> None:
    with pytest.raises(BusError, match="does not match"):
        parse("home/{room}/{device}/value", path)


@pytest.mark.parametrize(
    ("subscription_filter", "path", "expected"),
    [
        ("home/system/+/status", "home/system/agent/status", True),
        ("home/system/+/status", "home/system/agent/log", False),
        ("home/system/+/status", "home/system/a/b/status", False),
        ("home/system/+/status", "home/system/status", False),
        ("home/system/#", "home/system/agent/status", True),
        ("home/system/#", "home/system", True),
        ("home/system/#", "home/notify/metrics/telegram", False),
        ("#", "anything/at/all", True),
        ("home/notify/+/telegram", "home/notify/metrics/telegram", True),
        ("home/notify/+/telegram", "home/notify/metrics/telegram/extra", False),
    ],
)
def test_filter_matching_follows_mqtt_rules(
    subscription_filter: str, path: str, expected: bool
) -> None:
    assert matches(subscription_filter, path) is expected


def test_payload_round_trips_through_json() -> None:
    payload = Sample(name="probe", at=datetime(2026, 9, 1, 6, 45, tzinfo=UTC))
    assert decode(Sample, encode(payload)) == payload


def test_a_status_naming_its_service_in_the_payload_is_refused() -> None:
    payload = b'{"service": "sentinel", "state": "online"}'
    with pytest.raises(BusError, match="not a valid SystemStatus"):
        decode(contracts.SystemStatus, payload)


def test_decoding_refuses_a_payload_of_the_wrong_shape() -> None:
    status = contracts.SystemStatus(state=contracts.ServiceState.ONLINE, at=datetime.now(UTC))
    with pytest.raises(BusError, match="not a valid Notification"):
        decode(contracts.Notification, encode(status))


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(
            b'{"name": "probe", "at": "2026-09-01T06:45:00Z", "extra": 1}', id="an unknown field"
        ),
        pytest.param(b"{not json", id="malformed json"),
    ],
)
def test_decoding_refuses_a_payload_that_is_not_the_model(raw: bytes) -> None:
    with pytest.raises(BusError, match="not a valid Sample"):
        decode(Sample, raw)


def test_decoding_a_payload_missing_a_field_does_not_echo_the_payload() -> None:
    with pytest.raises(BusError) as refused:
        decode(Sample, b'{"name": "a-value-from-the-bus"}')

    message = str(refused.value)
    assert "at: " in message
    assert "a-value-from-the-bus" not in message
    assert "input_value" not in message


def test_keyed_subscription_returns_the_wildcard_segment() -> None:
    subscription = contracts.ALL_SERVICE_STATUS
    assert subscription.filter == "home/system/+/status"
    assert subscription.key("home/system/briefing-agent/status") == "briefing-agent"


def test_an_alert_is_keyed_by_its_sender() -> None:
    subscription = contracts.TELEGRAM_NOTIFICATIONS
    assert subscription.filter == "home/notify/+/telegram"
    assert subscription.key("home/notify/metrics/telegram") == "metrics"


def test_render_rejects_a_template_it_cannot_fill() -> None:
    with pytest.raises(BusError, match="missing parameters"):
        render("home/{room}/value", {})
