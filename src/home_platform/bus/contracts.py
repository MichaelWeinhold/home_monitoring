import enum
import re
from collections.abc import Mapping
from datetime import datetime
from typing import Final, Literal, NamedTuple

from pydantic import Field

from home_platform.bus.topics import BusError, Model, Pattern, Subscription, Topic


class ServiceState(enum.StrEnum):
    ONLINE = "online"
    OFFLINE = "offline"
    DEGRADED = "degraded"


class Severity(enum.StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class SystemStatus(Model):
    service: str = Field(min_length=1, max_length=64)
    state: ServiceState
    detail: str = Field(default="", max_length=1000)
    at: datetime | None = None


class Notification(Model):
    severity: Severity
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=3000)
    at: datetime


SERVICE_STATUS: Final = Pattern("home/system/{service}/status", SystemStatus, retain=True)
TELEGRAM_NOTIFICATION: Final = Pattern("home/notify/{service}/telegram", Notification)


def service_status(service: str) -> Topic[SystemStatus]:
    return SERVICE_STATUS.topic(service=service)


def telegram_notification(service: str) -> Topic[Notification]:
    return TELEGRAM_NOTIFICATION.topic(service=service)


ALL_SERVICE_STATUS: Final[Subscription[str, SystemStatus]] = SERVICE_STATUS.keyed(
    lambda params: params["service"]
)

TELEGRAM_NOTIFICATIONS: Final[Subscription[str, Notification]] = TELEGRAM_NOTIFICATION.keyed(
    lambda params: params["service"]
)


SENSOR_SEGMENT: Final = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")


class Quantity(enum.StrEnum):
    TEMPERATURE = "temperature"
    HUMIDITY = "humidity"
    POWER = "power"
    ENERGY = "energy"
    CONTACT = "contact"


NumericQuantity = Literal[Quantity.TEMPERATURE, Quantity.HUMIDITY, Quantity.POWER, Quantity.ENERGY]


class ContactState(enum.StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class Sensor(NamedTuple):
    room: str
    device: str


class Reading(Model):
    at: datetime | None = None


class NumericReading(Reading):
    value: float


class Temperature(NumericReading):
    kind: Literal["temperature"]
    value: float = Field(ge=-80.0, le=80.0)


class Humidity(NumericReading):
    kind: Literal["humidity"]
    value: float = Field(ge=0.0, le=100.0)


class Power(NumericReading):
    kind: Literal["power"]
    value: float = Field(ge=-30_000.0, le=30_000.0)


class Energy(NumericReading):
    kind: Literal["energy"]
    value: float = Field(ge=0.0, le=1_000_000.0)


class Contact(Reading):
    kind: Literal["contact"]
    state: ContactState


TEMPERATURE: Final = Pattern("home/{room}/{device}/temperature", Temperature)
HUMIDITY: Final = Pattern("home/{room}/{device}/humidity", Humidity)
POWER: Final = Pattern("home/{room}/{device}/power", Power)
ENERGY: Final = Pattern("home/{room}/{device}/energy", Energy)
CONTACT: Final = Pattern("home/{room}/{device}/contact", Contact)


def segment(value: str) -> str:
    if SENSOR_SEGMENT.fullmatch(value) is None:
        raise BusError(f"not a sensor topic segment: {value!r}")
    return value


def sensor_of(params: Mapping[str, str]) -> Sensor:
    return Sensor(room=segment(params["room"]), device=segment(params["device"]))


def temperature(room: str, device: str) -> Topic[Temperature]:
    return TEMPERATURE.topic(room=segment(room), device=segment(device))


def humidity(room: str, device: str) -> Topic[Humidity]:
    return HUMIDITY.topic(room=segment(room), device=segment(device))


def power(room: str, device: str) -> Topic[Power]:
    return POWER.topic(room=segment(room), device=segment(device))


def energy(room: str, device: str) -> Topic[Energy]:
    return ENERGY.topic(room=segment(room), device=segment(device))


def contact(room: str, device: str) -> Topic[Contact]:
    return CONTACT.topic(room=segment(room), device=segment(device))


ALL_TEMPERATURE: Final[Subscription[Sensor, Temperature]] = TEMPERATURE.keyed(sensor_of)
ALL_HUMIDITY: Final[Subscription[Sensor, Humidity]] = HUMIDITY.keyed(sensor_of)
ALL_POWER: Final[Subscription[Sensor, Power]] = POWER.keyed(sensor_of)
ALL_ENERGY: Final[Subscription[Sensor, Energy]] = ENERGY.keyed(sensor_of)
ALL_CONTACT: Final[Subscription[Sensor, Contact]] = CONTACT.keyed(sensor_of)
