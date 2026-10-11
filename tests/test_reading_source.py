from datetime import UTC, datetime, timedelta

from briefing_agent.adapters.bus import ReadingSource
from briefing_agent.config import ReadingSourceConfig, ReadingThreshold
from briefing_agent.domain import Signal, SignalKind
from briefing_agent.ports import SignalSource
from home_platform.bus import contracts
from home_platform.bus.memory import MemoryBus

NIGHT = datetime(2026, 10, 11, 3, 0, tzinfo=UTC)
EARLIER = NIGHT - timedelta(hours=1)
WARM = ReadingThreshold(quantity=contracts.Quantity.TEMPERATURE, below=5.0, above=30.0)


def tonight() -> datetime:
    return NIGHT


def configured(*thresholds: ReadingThreshold) -> ReadingSourceConfig:
    return ReadingSourceConfig(name="readings", type="readings", threshold=list(thresholds))


async def started(*thresholds: ReadingThreshold) -> tuple[MemoryBus, ReadingSource]:
    bus = MemoryBus()
    source = ReadingSource(configured(*thresholds), bus, clock=tonight)
    await source.start()
    return bus, source


def temperature(value: float, at: datetime | None = None) -> contracts.Temperature:
    return contracts.Temperature(kind="temperature", value=value, at=at)


def contact(state: contracts.ContactState) -> contracts.Contact:
    return contracts.Contact(kind="contact", state=state)


async def collected(source: ReadingSource) -> list[Signal]:
    return await source.fetch(EARLIER)


def test_a_reading_source_is_a_signal_source() -> None:
    source: SignalSource = ReadingSource(configured(WARM), MemoryBus())

    assert source.name == "readings"


async def test_a_reading_inside_its_thresholds_is_no_signal() -> None:
    bus, source = await started(WARM)

    await bus.publish(contracts.temperature("kitchen", "dht22"), temperature(21.4))

    assert await collected(source) == []


async def test_a_reading_above_its_threshold_reaches_the_briefing() -> None:
    bus, source = await started(WARM)

    await bus.publish(contracts.temperature("kitchen", "dht22"), temperature(34.2))
    signals = await collected(source)

    assert len(signals) == 1
    assert signals[0].kind is SignalKind.ALERT
    assert signals[0].source == "readings"
    assert signals[0].subject == "kitchen/dht22 temperature 34.2 above 30.0"
    assert signals[0].thread_ref == "kitchen/dht22/temperature"


async def test_a_reading_below_its_threshold_names_the_bound_it_crossed() -> None:
    bus, source = await started(WARM)

    await bus.publish(contracts.temperature("balcony", "dht22"), temperature(-4.0))
    signals = await collected(source)

    assert signals[0].subject == "balcony/dht22 temperature -4.0 below 5.0"


async def test_a_reading_that_stays_out_of_range_is_one_signal_rather_than_many() -> None:
    bus, source = await started(WARM)

    for value in (34.2, 35.0, 36.1):
        await bus.publish(contracts.temperature("kitchen", "dht22"), temperature(value))

    assert len(await collected(source)) == 1


async def test_coming_back_into_range_is_its_own_signal() -> None:
    bus, source = await started(WARM)

    await bus.publish(contracts.temperature("kitchen", "dht22"), temperature(34.2))
    await bus.publish(contracts.temperature("kitchen", "dht22"), temperature(21.4))
    signals = await collected(source)

    assert [signal.subject for signal in signals] == [
        "kitchen/dht22 temperature 34.2 above 30.0",
        "kitchen/dht22 temperature 21.4 back in range",
    ]


async def test_two_sensors_cross_their_thresholds_independently() -> None:
    bus, source = await started(WARM)

    await bus.publish(contracts.temperature("kitchen", "dht22"), temperature(34.2))
    await bus.publish(contracts.temperature("cellar", "dht22"), temperature(34.2))

    assert len(await collected(source)) == 2


async def test_a_quantity_with_no_threshold_produces_nothing() -> None:
    bus, source = await started(WARM)

    await bus.publish(
        contracts.humidity("bath", "dht22"), contracts.Humidity(kind="humidity", value=96.0)
    )
    await bus.publish(
        contracts.power("utility", "meter"), contracts.Power(kind="power", value=4200.0)
    )
    await bus.publish(
        contracts.energy("utility", "meter"), contracts.Energy(kind="energy", value=9001.0)
    )

    assert await collected(source) == []


async def test_a_door_opening_needs_no_threshold() -> None:
    bus, source = await started()

    await bus.publish(contracts.contact("hall", "door-north"), contact(contracts.ContactState.OPEN))
    signals = await collected(source)

    assert len(signals) == 1
    assert signals[0].subject == "hall/door-north contact open"
    assert signals[0].received_at == NIGHT


async def test_a_door_reported_closed_first_is_nothing_happening() -> None:
    bus, source = await started()

    await bus.publish(
        contracts.contact("hall", "door-north"), contact(contracts.ContactState.CLOSED)
    )

    assert await collected(source) == []


async def test_a_door_that_stays_open_is_reported_once() -> None:
    bus, source = await started()

    for state in (contracts.ContactState.OPEN, contracts.ContactState.OPEN):
        await bus.publish(contracts.contact("hall", "door-north"), contact(state))

    assert len(await collected(source)) == 1


async def test_a_door_closing_again_is_reported() -> None:
    bus, source = await started()

    await bus.publish(contracts.contact("hall", "door-north"), contact(contracts.ContactState.OPEN))
    await bus.publish(
        contracts.contact("hall", "door-north"), contact(contracts.ContactState.CLOSED)
    )

    assert [signal.subject for signal in await collected(source)] == [
        "hall/door-north contact open",
        "hall/door-north contact closed",
    ]


async def test_the_node_timestamp_is_when_the_signal_arrived() -> None:
    bus, source = await started(WARM)
    stamped = datetime(2026, 10, 11, 2, 30, tzinfo=UTC)

    await bus.publish(contracts.temperature("kitchen", "dht22"), temperature(34.2, at=stamped))

    assert (await collected(source))[0].received_at == stamped


async def test_a_node_without_a_clock_gets_our_receive_time() -> None:
    bus, source = await started(WARM)

    await bus.publish(contracts.temperature("kitchen", "dht22"), temperature(34.2))

    assert (await collected(source))[0].received_at == NIGHT


async def test_a_timestamp_without_an_offset_is_no_better_than_none() -> None:
    bus, source = await started(WARM)
    unplaceable = datetime(2026, 10, 11, 2, 30)

    await bus.publish(contracts.temperature("kitchen", "dht22"), temperature(34.2, at=unplaceable))

    assert (await collected(source))[0].received_at == NIGHT


async def test_a_fetch_drains_what_it_returned() -> None:
    bus, source = await started(WARM)

    await bus.publish(contracts.temperature("kitchen", "dht22"), temperature(34.2))

    assert len(await collected(source)) == 1
    assert await collected(source) == []


async def test_a_fetch_leaves_out_what_is_older_than_it_asked_for() -> None:
    bus, source = await started(WARM)
    stale = NIGHT - timedelta(days=1)

    await bus.publish(contracts.temperature("kitchen", "dht22"), temperature(34.2, at=stale))

    assert await source.fetch(NIGHT) == []


async def test_the_pending_queue_is_bounded() -> None:
    bus = MemoryBus()
    source = ReadingSource(configured(WARM), bus, clock=tonight, pending=2)
    await source.start()

    for value in (34.2, 21.4, 34.2, 21.4):
        await bus.publish(contracts.temperature("kitchen", "dht22"), temperature(value))

    assert len(await collected(source)) == 2


async def test_the_subject_carries_no_unit() -> None:
    bus, source = await started(WARM)

    await bus.publish(contracts.temperature("kitchen", "dht22"), temperature(34.2))

    assert "°C" not in (await collected(source))[0].subject
