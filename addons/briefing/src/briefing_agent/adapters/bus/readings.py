import enum
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Final, TypeVar

from briefing_agent.config import ReadingSourceConfig, ReadingThreshold
from briefing_agent.domain import Signal, SignalKind
from home_platform.bus.contracts import (
    ALL_CONTACT,
    ALL_ENERGY,
    ALL_HUMIDITY,
    ALL_POWER,
    ALL_TEMPERATURE,
    Contact,
    ContactState,
    NumericQuantity,
    NumericReading,
    Quantity,
    Sensor,
)
from home_platform.bus.port import Bus
from home_platform.bus.topics import Subscription
from home_platform.logging import get_logger

PENDING: Final = 256

R = TypeVar("R", bound=NumericReading)


class Band(enum.StrEnum):
    BELOW = "below"
    NORMAL = "normal"
    ABOVE = "above"


def utc() -> datetime:
    return datetime.now(UTC)


def instant(at: datetime | None, clock: Callable[[], datetime]) -> datetime:
    if at is None or at.tzinfo is None:
        return clock()
    return at


def band_of(value: float, threshold: ReadingThreshold) -> Band:
    if threshold.below is not None and value < threshold.below:
        return Band.BELOW
    if threshold.above is not None and value > threshold.above:
        return Band.ABOVE
    return Band.NORMAL


def describe(
    sensor: Sensor, quantity: Quantity, value: float, band: Band, threshold: ReadingThreshold
) -> str:
    where = f"{sensor.room}/{sensor.device} {quantity}"
    if band is Band.BELOW:
        return f"{where} {value} below {threshold.below}"
    if band is Band.ABOVE:
        return f"{where} {value} above {threshold.above}"
    return f"{where} {value} back in range"


class ReadingSource:
    def __init__(
        self,
        config: ReadingSourceConfig,
        bus: Bus,
        clock: Callable[[], datetime] = utc,
        pending: int = PENDING,
    ) -> None:
        self._name = config.name
        self._thresholds = {rule.quantity: rule for rule in config.threshold}
        self._bus = bus
        self._clock = clock
        self._limit = pending
        self._pending: deque[Signal] = deque(maxlen=pending)
        self._bands: dict[tuple[Sensor, Quantity], Band] = {}
        self._contacts: dict[Sensor, ContactState] = {}
        self._log = get_logger("briefing_agent.readings")

    @property
    def name(self) -> str:
        return self._name

    async def start(self) -> None:
        await self._watch(Quantity.TEMPERATURE, ALL_TEMPERATURE)
        await self._watch(Quantity.HUMIDITY, ALL_HUMIDITY)
        await self._watch(Quantity.POWER, ALL_POWER)
        await self._watch(Quantity.ENERGY, ALL_ENERGY)
        await self._bus.subscribe(ALL_CONTACT, self.opened_or_closed)

    async def fetch(self, since: datetime) -> list[Signal]:
        drained = list(self._pending)
        self._pending.clear()
        return [signal for signal in drained if signal.received_at >= since]

    async def opened_or_closed(self, sensor: Sensor, reading: Contact) -> None:
        previous = self._contacts.get(sensor, ContactState.CLOSED)
        self._contacts[sensor] = reading.state
        if reading.state is previous:
            return
        self._remember(
            sensor,
            Quantity.CONTACT,
            f"{sensor.room}/{sensor.device} contact {reading.state}",
            reading.at,
        )

    async def _watch(
        self, quantity: NumericQuantity, subscription: Subscription[Sensor, R]
    ) -> None:
        async def crossed(sensor: Sensor, reading: R) -> None:
            self._cross(sensor, quantity, reading)

        await self._bus.subscribe(subscription, crossed)

    def _cross(self, sensor: Sensor, quantity: NumericQuantity, reading: NumericReading) -> None:
        threshold = self._thresholds.get(quantity)
        if threshold is None:
            return
        band = band_of(reading.value, threshold)
        previous = self._bands.get((sensor, quantity), Band.NORMAL)
        self._bands[(sensor, quantity)] = band
        if band is previous:
            return
        self._remember(
            sensor,
            quantity,
            describe(sensor, quantity, reading.value, band, threshold),
            reading.at,
        )

    def _remember(
        self, sensor: Sensor, quantity: Quantity, subject: str, at: datetime | None
    ) -> None:
        received = instant(at, self._clock)
        if len(self._pending) == self._limit:
            self._log.warning("the oldest pending reading was dropped", source=self._name)
        self._pending.append(
            Signal(
                id=f"{sensor.room}/{sensor.device}/{quantity}@{received.isoformat()}",
                source=self._name,
                kind=SignalKind.ALERT,
                received_at=received,
                subject=subject,
                thread_ref=f"{sensor.room}/{sensor.device}/{quantity}",
            )
        )
