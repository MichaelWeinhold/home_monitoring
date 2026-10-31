from datetime import UTC, datetime
from pathlib import Path
from typing import get_args

import pytest

from home_platform.bus import contracts
from home_platform.bus.memory import MemoryBus
from home_platform.bus.topics import BusError, Topic, decode, encode

REPO_ROOT = Path(__file__).resolve().parents[1]

READINGS = (
    contracts.TEMPERATURE,
    contracts.HUMIDITY,
    contracts.POWER,
    contracts.ENERGY,
    contracts.CONTACT,
)


def reading(value: float) -> contracts.Temperature:
    return contracts.Temperature(kind="temperature", value=value)


def as_acl_rule(template: str) -> str:
    return template.replace("{room}", "<room>").replace("{device}", "<device>")


def test_each_quantity_has_its_own_topic() -> None:
    assert contracts.temperature("kitchen", "dht22").path == "home/kitchen/dht22/temperature"
    assert contracts.humidity("kitchen", "dht22").path == "home/kitchen/dht22/humidity"
    assert contracts.power("utility", "meter").path == "home/utility/meter/power"
    assert contracts.energy("utility", "meter").path == "home/utility/meter/energy"
    assert contracts.contact("hall", "door-north").path == "home/hall/door-north/contact"


def test_one_device_publishes_two_quantities_without_colliding() -> None:
    assert (
        contracts.temperature("kitchen", "dht22").path
        != contracts.humidity("kitchen", "dht22").path
    )


def test_a_reading_is_never_retained() -> None:
    retained = [
        pattern.template
        for pattern in READINGS
        if pattern.topic(room="kitchen", device="dht22").retain
    ]
    assert retained == []


async def test_the_room_and_the_device_arrive_keyed() -> None:
    bus = MemoryBus()
    seen: list[tuple[contracts.Sensor, contracts.Temperature]] = []

    async def handle(sensor: contracts.Sensor, payload: contracts.Temperature) -> None:
        seen.append((sensor, payload))

    await bus.subscribe(contracts.ALL_TEMPERATURE, handle)
    await bus.publish(contracts.temperature("kitchen", "dht22"), reading(21.4))

    assert seen == [(contracts.Sensor(room="kitchen", device="dht22"), reading(21.4))]
    assert seen[0][0].room == "kitchen"
    assert seen[0][0].device == "dht22"


async def test_a_subscription_hears_only_its_own_quantity() -> None:
    bus = MemoryBus()
    heard: list[contracts.Humidity] = []

    async def handle(_: contracts.Sensor, payload: contracts.Humidity) -> None:
        heard.append(payload)

    await bus.subscribe(contracts.ALL_HUMIDITY, handle)
    await bus.publish(contracts.temperature("kitchen", "dht22"), reading(21.4))

    assert heard == []


def test_a_node_without_a_clock_leaves_the_timestamp_out() -> None:
    assert decode(contracts.Temperature, b'{"kind": "temperature", "value": 21.4}').at is None


def test_a_node_with_a_clock_stamps_the_reading() -> None:
    stamped = contracts.Temperature(
        kind="temperature", value=21.4, at=datetime(2026, 10, 10, 6, 45, tzinfo=UTC)
    )
    assert decode(contracts.Temperature, encode(stamped)) == stamped


def test_a_payload_for_another_quantity_is_refused_on_receive() -> None:
    humid = contracts.Humidity(kind="humidity", value=48.0)
    with pytest.raises(BusError, match="not a valid Temperature"):
        decode(contracts.Temperature, encode(humid))


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(
            b'{"kind": "temperature", "value": 21.4, "unit": "celsius"}',
            id="a field a node invented",
        ),
        pytest.param(
            b'{"kind": "temperature", "value": 21.4, "room": "kitchen"}',
            id="a field a node invented, in the topic's place",
        ),
        pytest.param(b'{"kind": "temperature", "value": NaN}', id="a failed read as NaN"),
        pytest.param(b'{"kind": "temperature", "value": Infinity}', id="a failed read as +inf"),
        pytest.param(b'{"kind": "temperature", "value": -Infinity}', id="a failed read as -inf"),
    ],
)
def test_a_reading_a_node_invented_or_failed_is_refused(raw: bytes) -> None:
    with pytest.raises(BusError, match="not a valid Temperature"):
        decode(contracts.Temperature, raw)


def test_a_reading_with_no_kind_is_refused() -> None:
    with pytest.raises(BusError, match="kind: Field required"):
        decode(contracts.Temperature, b'{"value": 21.4}')


@pytest.mark.parametrize(
    ("payload", "raw"),
    [
        (contracts.Temperature, b'{"kind": "temperature", "value": 120}'),
        (contracts.Temperature, b'{"kind": "temperature", "value": -273.15}'),
        (contracts.Humidity, b'{"kind": "humidity", "value": 101}'),
        (contracts.Humidity, b'{"kind": "humidity", "value": -1}'),
        (contracts.Power, b'{"kind": "power", "value": 99000}'),
        (contracts.Energy, b'{"kind": "energy", "value": -1}'),
    ],
)
def test_a_value_outside_the_allowed_range_is_refused(
    payload: type[contracts.NumericReading], raw: bytes
) -> None:
    with pytest.raises(BusError, match=f"not a valid {payload.__name__}"):
        decode(payload, raw)


def test_a_contact_is_an_enum_rather_than_a_number() -> None:
    opened = decode(contracts.Contact, b'{"kind": "contact", "state": "open"}')
    assert opened.state is contracts.ContactState.OPEN
    with pytest.raises(BusError, match="state: Input should be 'open' or 'closed'"):
        decode(contracts.Contact, b'{"kind": "contact", "state": "ajar"}')


def test_a_refused_reading_does_not_echo_the_payload() -> None:
    with pytest.raises(BusError) as refused:
        decode(contracts.Contact, b'{"kind": "contact", "state": "a-value-from-the-bus"}')

    assert "a-value-from-the-bus" not in str(refused.value)


@pytest.mark.parametrize("value", ["Kitchen", "küche", "", "-kitchen", "kitchen_sink", "k" * 33])
def test_a_room_or_device_outside_the_naming_allowlist_is_refused(value: str) -> None:
    with pytest.raises(BusError, match="not a sensor topic segment"):
        contracts.temperature(value, "dht22")
    with pytest.raises(BusError, match="not a sensor topic segment"):
        contracts.temperature("kitchen", value)


def test_a_forged_segment_cannot_reach_another_topic() -> None:
    with pytest.raises(BusError, match="not a sensor topic segment"):
        contracts.temperature("kitchen/dht22/temperature", "dht22")


def test_a_segment_the_allowlist_refuses_is_dropped_on_receive() -> None:
    with pytest.raises(BusError, match="not a sensor topic segment"):
        contracts.ALL_TEMPERATURE.key("home/Kitchen/dht22/temperature")


async def test_the_runtime_carries_a_mismatched_payload_that_mypy_refuses() -> None:
    bus = MemoryBus()
    humid = contracts.Humidity(kind="humidity", value=48.0)

    await bus.publish(contracts.temperature("kitchen", "dht22"), humid)  # type: ignore[misc]

    assert bus.delivered[0].path == "home/kitchen/dht22/temperature"
    with pytest.raises(BusError, match="not a valid Temperature"):
        decode(contracts.Temperature, bus.delivered[0].payload)


async def test_a_handler_for_another_quantity_is_a_type_error() -> None:
    bus = MemoryBus()

    async def handle(_sensor: contracts.Sensor, _payload: contracts.Humidity) -> None: ...

    await bus.subscribe(contracts.ALL_TEMPERATURE, handle)  # type: ignore[arg-type]


def test_a_misspelled_topic_parameter_is_a_type_error() -> None:
    def misspelled() -> Topic[contracts.Temperature]:
        return contracts.temperature("kitchen", devise="dht22")  # type: ignore[call-arg]


def test_the_acl_sketch_authorises_every_reading_topic() -> None:
    manual = (REPO_ROOT / "docs" / "manual-steps" / "mqtt-broker.md").read_text(encoding="utf-8")
    missing = [
        pattern.template for pattern in READINGS if as_acl_rule(pattern.template) not in manual
    ]
    assert missing == []


def test_every_quantity_is_the_last_segment_of_exactly_one_topic() -> None:
    quantities = {pattern.template.rsplit("/", 1)[1] for pattern in READINGS}

    assert quantities == {quantity.value for quantity in contracts.Quantity}


def test_every_quantity_is_the_kind_its_payload_carries() -> None:
    kinds = {get_args(pattern.payload.model_fields["kind"].annotation)[0] for pattern in READINGS}

    assert kinds == {quantity.value for quantity in contracts.Quantity}
