import enum
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, TypeVar

from home_platform.bus import contracts
from home_platform.bus.contracts import (
    ALL_CONTACT,
    ALL_ENERGY,
    ALL_HUMIDITY,
    ALL_POWER,
    ALL_TEMPERATURE,
    Contact,
    ContactState,
    Notification,
    NumericQuantity,
    NumericReading,
    Quantity,
    Sensor,
    Severity,
)
from home_platform.bus.port import Bus
from home_platform.bus.topics import BusError, Subscription
from home_platform.config_file import ReadingsTable, ReadingThreshold
from home_platform.logging import get_logger
from home_platform.notify.rules import Rule, loaded
from home_platform.registry import READINGS_UNIT

SERVICE: Final = "readings"
UNIT: Final = READINGS_UNIT.name

R = TypeVar("R", bound=NumericReading)

log: Final = get_logger("home_platform.readings")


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


def severity(band: Band) -> Severity:
    return Severity.INFO if band is Band.NORMAL else Severity.WARNING


class Watch:
    def __init__(
        self,
        table: ReadingsTable,
        bus: Bus,
        rules: Path,
        clock: Callable[[], datetime] = utc,
    ) -> None:
        self._thresholds = {rule.quantity: rule for rule in table.threshold}
        self._bus = bus
        self._rules = rules
        self._clock = clock
        self._bands: dict[tuple[Sensor, Quantity], Band] = {}
        self._contacts: dict[Sensor, ContactState] = {}

    async def start(self) -> None:
        await self._watch(Quantity.TEMPERATURE, ALL_TEMPERATURE)
        await self._watch(Quantity.HUMIDITY, ALL_HUMIDITY)
        await self._watch(Quantity.POWER, ALL_POWER)
        await self._watch(Quantity.ENERGY, ALL_ENERGY)
        await self._bus.subscribe(ALL_CONTACT, self.opened_or_closed)

    async def opened_or_closed(self, sensor: Sensor, reading: Contact) -> None:
        previous = self._contacts.get(sensor, ContactState.CLOSED)
        self._contacts[sensor] = reading.state
        if reading.state is previous:
            return
        await self._raise(
            Rule.SENSOR_CONTACT,
            Severity.INFO,
            f"{sensor.room}/{sensor.device} contact {reading.state}",
            reading.at,
        )

    async def _watch(
        self, quantity: NumericQuantity, subscription: Subscription[Sensor, R]
    ) -> None:
        async def crossed(sensor: Sensor, reading: R) -> None:
            await self._cross(sensor, quantity, reading)

        await self._bus.subscribe(subscription, crossed)

    async def _cross(
        self, sensor: Sensor, quantity: NumericQuantity, reading: NumericReading
    ) -> None:
        threshold = self._thresholds.get(quantity)
        if threshold is None:
            return
        band = band_of(reading.value, threshold)
        previous = self._bands.get((sensor, quantity), Band.NORMAL)
        self._bands[(sensor, quantity)] = band
        if band is previous:
            return
        await self._raise(
            Rule.SENSOR_THRESHOLD,
            severity(band),
            describe(sensor, quantity, reading.value, band, threshold),
            reading.at,
        )

    async def _raise(self, rule: Rule, level: Severity, title: str, at: datetime | None) -> None:
        if not loaded(self._rules).permits(rule):
            log.info("a reading alert is muted by its rule", rule=rule.value, title=title)
            return
        alert = Notification(severity=level, title=title, at=instant(at, self._clock))
        try:
            await self._bus.publish(contracts.notification(SERVICE), alert)
        except BusError as error:
            log.error("a reading alert could not be sent", title=title, error=str(error))
