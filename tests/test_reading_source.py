from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError
from structlog.testing import capture_logs

from home_platform.bus import contracts
from home_platform.bus.contracts import NOTIFICATIONS, Notification, Severity
from home_platform.bus.memory import MemoryBus
from home_platform.bus.topics import BusError, P, Topic
from home_platform.config_file import ReadingsTable, ReadingThreshold
from home_platform.notify.rules import DEFAULT, Rule, Rules, write
from home_platform.readings.watch import SERVICE, Watch

NIGHT = datetime(2026, 10, 11, 3, 0, tzinfo=UTC)
WARM = ReadingThreshold(quantity=contracts.Quantity.TEMPERATURE, below=5.0, above=30.0)
KITCHEN = contracts.temperature("kitchen", "dht22")
DOOR = contracts.contact("hall", "door-north")


def tonight() -> datetime:
    return NIGHT


class Raised:
    def __init__(self) -> None:
        self.alerts: list[tuple[str, Notification]] = []

    async def __call__(self, service: str, alert: Notification) -> None:
        self.alerts.append((service, alert))

    @property
    def titles(self) -> list[str]:
        return [alert.title for _, alert in self.alerts]


async def started(
    tmp_path: Path, *thresholds: ReadingThreshold, rules: Rules | None = None
) -> tuple[MemoryBus, Raised]:
    bus = MemoryBus()
    raised = Raised()
    await bus.subscribe(NOTIFICATIONS, raised)
    file = tmp_path / "notification-rules.json"
    if rules is not None:
        write(file, rules)
    await Watch(ReadingsTable(threshold=thresholds), bus, file, clock=tonight).start()
    return bus, raised


def temperature(value: float, at: datetime | None = None) -> contracts.Temperature:
    return contracts.Temperature(kind="temperature", value=value, at=at)


def contact(state: contracts.ContactState) -> contracts.Contact:
    return contracts.Contact(kind="contact", state=state)


async def test_a_reading_inside_its_thresholds_raises_nothing(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, WARM)

    await bus.publish(KITCHEN, temperature(21.4))

    assert raised.alerts == []


async def test_a_reading_above_its_threshold_is_a_warning_on_the_readings_topic(
    tmp_path: Path,
) -> None:
    bus, raised = await started(tmp_path, WARM)

    await bus.publish(KITCHEN, temperature(34.2))

    [(service, alert)] = raised.alerts
    assert service == SERVICE == "readings"
    assert alert.severity is Severity.WARNING
    assert alert.title == "kitchen/dht22 temperature 34.2 above 30.0"


async def test_a_reading_below_its_threshold_names_the_bound_it_crossed(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, WARM)

    await bus.publish(contracts.temperature("balcony", "dht22"), temperature(-4.0))

    assert raised.titles == ["balcony/dht22 temperature -4.0 below 5.0"]


async def test_a_reading_that_stays_out_of_range_is_one_alert_rather_than_many(
    tmp_path: Path,
) -> None:
    bus, raised = await started(tmp_path, WARM)

    for value in (34.2, 35.0, 36.1):
        await bus.publish(KITCHEN, temperature(value))

    assert len(raised.alerts) == 1


async def test_coming_back_into_range_is_its_own_alert_at_info(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, WARM)

    await bus.publish(KITCHEN, temperature(34.2))
    await bus.publish(KITCHEN, temperature(21.4))

    assert raised.titles == [
        "kitchen/dht22 temperature 34.2 above 30.0",
        "kitchen/dht22 temperature 21.4 back in range",
    ]
    assert [alert.severity for _, alert in raised.alerts] == [Severity.WARNING, Severity.INFO]


async def test_jumping_from_below_to_above_is_two_crossings(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, WARM)

    await bus.publish(KITCHEN, temperature(-1.0))
    await bus.publish(KITCHEN, temperature(31.0))

    assert raised.titles == [
        "kitchen/dht22 temperature -1.0 below 5.0",
        "kitchen/dht22 temperature 31.0 above 30.0",
    ]


async def test_two_sensors_cross_their_thresholds_independently(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, WARM)

    await bus.publish(KITCHEN, temperature(34.2))
    await bus.publish(contracts.temperature("cellar", "dht22"), temperature(34.2))

    assert len(raised.alerts) == 2


async def test_a_quantity_with_no_threshold_raises_nothing(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, WARM)

    await bus.publish(
        contracts.humidity("bath", "dht22"), contracts.Humidity(kind="humidity", value=96.0)
    )
    await bus.publish(
        contracts.power("utility", "meter"), contracts.Power(kind="power", value=4200.0)
    )
    await bus.publish(
        contracts.energy("utility", "meter"), contracts.Energy(kind="energy", value=9001.0)
    )

    assert raised.alerts == []


async def test_each_numeric_quantity_is_watched_once_it_has_a_threshold(tmp_path: Path) -> None:
    thresholds = [
        ReadingThreshold(quantity=contracts.Quantity.HUMIDITY, above=70.0),
        ReadingThreshold(quantity=contracts.Quantity.POWER, above=3000.0),
        ReadingThreshold(quantity=contracts.Quantity.ENERGY, above=9000.0),
    ]
    bus, raised = await started(tmp_path, *thresholds)

    await bus.publish(
        contracts.humidity("bath", "dht22"), contracts.Humidity(kind="humidity", value=96.0)
    )
    await bus.publish(
        contracts.power("utility", "meter"), contracts.Power(kind="power", value=4200.0)
    )
    await bus.publish(
        contracts.energy("utility", "meter"), contracts.Energy(kind="energy", value=9001.0)
    )

    assert raised.titles == [
        "bath/dht22 humidity 96.0 above 70.0",
        "utility/meter power 4200.0 above 3000.0",
        "utility/meter energy 9001.0 above 9000.0",
    ]


async def test_a_door_opening_needs_no_threshold_but_its_rule_on(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, rules=Rules(allowed=(*DEFAULT, Rule.SENSOR_CONTACT)))

    await bus.publish(DOOR, contact(contracts.ContactState.OPEN))

    [(_, alert)] = raised.alerts
    assert alert.title == "hall/door-north contact open"
    assert alert.severity is Severity.INFO
    assert alert.at == NIGHT


async def test_a_door_raises_nothing_with_no_rules_saved(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path)

    await bus.publish(DOOR, contact(contracts.ContactState.OPEN))

    assert raised.alerts == []


async def test_a_door_reported_closed_first_is_nothing_happening(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, rules=Rules(allowed=(Rule.SENSOR_CONTACT,)))

    await bus.publish(DOOR, contact(contracts.ContactState.CLOSED))

    assert raised.alerts == []


async def test_a_door_that_stays_open_is_raised_once(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, rules=Rules(allowed=(Rule.SENSOR_CONTACT,)))

    for state in (contracts.ContactState.OPEN, contracts.ContactState.OPEN):
        await bus.publish(DOOR, contact(state))

    assert len(raised.alerts) == 1


async def test_a_door_closing_again_is_raised(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, rules=Rules(allowed=(Rule.SENSOR_CONTACT,)))

    await bus.publish(DOOR, contact(contracts.ContactState.OPEN))
    await bus.publish(DOOR, contact(contracts.ContactState.CLOSED))

    assert raised.titles == ["hall/door-north contact open", "hall/door-north contact closed"]


async def test_a_crossing_raises_nothing_with_its_rule_off(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, WARM, rules=Rules(allowed=(Rule.LOG_LEVEL,)))

    await bus.publish(KITCHEN, temperature(34.2))

    assert raised.alerts == []


async def test_a_muted_crossing_still_moves_the_band(tmp_path: Path) -> None:
    file = tmp_path / "notification-rules.json"
    write(file, Rules(allowed=(Rule.LOG_LEVEL,)))
    bus = MemoryBus()
    raised = Raised()
    await bus.subscribe(NOTIFICATIONS, raised)
    await Watch(ReadingsTable(threshold=(WARM,)), bus, file, clock=tonight).start()

    await bus.publish(KITCHEN, temperature(34.2))
    write(file, Rules())
    await bus.publish(KITCHEN, temperature(35.0))

    assert raised.alerts == []


async def test_the_node_timestamp_is_when_the_alert_happened(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, WARM)
    stamped = datetime(2026, 10, 11, 2, 30, tzinfo=UTC)

    await bus.publish(KITCHEN, temperature(34.2, at=stamped))

    assert raised.alerts[0][1].at == stamped


async def test_a_node_without_a_clock_gets_our_receive_time(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, WARM)

    await bus.publish(KITCHEN, temperature(34.2))

    assert raised.alerts[0][1].at == NIGHT


async def test_a_timestamp_without_an_offset_is_no_better_than_none(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, WARM)

    await bus.publish(KITCHEN, temperature(34.2, at=datetime(2026, 10, 11, 2, 30)))

    assert raised.alerts[0][1].at == NIGHT


async def test_the_title_carries_no_unit(tmp_path: Path) -> None:
    bus, raised = await started(tmp_path, WARM)

    await bus.publish(KITCHEN, temperature(34.2))

    assert "°C" not in raised.titles[0]


class Refusing(MemoryBus):
    async def publish(self, topic: Topic[P], payload: P) -> None:
        if topic.path.startswith("home/notify/"):
            raise BusError("the broker went away")
        await super().publish(topic, payload)


async def test_an_alert_the_bus_refuses_is_logged_and_the_watch_runs_on(tmp_path: Path) -> None:
    bus = Refusing()
    await Watch(ReadingsTable(threshold=(WARM,)), bus, tmp_path / "rules.json").start()

    with capture_logs() as logs:
        await bus.publish(KITCHEN, temperature(34.2))
        await bus.publish(KITCHEN, temperature(21.4))

    refused = [line for line in logs if line["event"] == "a reading alert could not be sent"]
    assert [line["title"] for line in refused] == [
        "kitchen/dht22 temperature 34.2 above 30.0",
        "kitchen/dht22 temperature 21.4 back in range",
    ]


@pytest.mark.parametrize(
    ("threshold", "complaint"),
    [
        pytest.param({"quantity": "temperature"}, "needs below, above, or both", id="no bound"),
        pytest.param(
            {"quantity": "temperature", "below": 30.0, "above": 5.0},
            "below has to be under above",
            id="bounds the wrong way round",
        ),
        pytest.param({"quantity": "contact", "above": 1.0}, "quantity", id="a contact"),
        pytest.param(
            {"quantity": "temperature", "above": 1.0, "topic": "home/+/+/temperature"},
            "topic",
            id="a topic",
        ),
    ],
)
def test_a_malformed_threshold_is_refused(threshold: dict[str, object], complaint: str) -> None:
    with pytest.raises(ValidationError, match=complaint):
        ReadingsTable.model_validate({"threshold": [threshold]})


def test_a_quantity_takes_one_threshold() -> None:
    with pytest.raises(ValidationError, match="threshold names temperature more than once"):
        ReadingsTable(threshold=(WARM, WARM))


def test_contact_changes_are_off_and_crossings_on_by_default() -> None:
    assert Rules().permits(Rule.SENSOR_THRESHOLD)
    assert not Rules().permits(Rule.SENSOR_CONTACT)
