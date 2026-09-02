import enum
from datetime import datetime
from typing import Final

from pydantic import Field

from home_platform.bus.topics import Model, Pattern, Subscription, Topic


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
    service: str = Field(min_length=1, max_length=64)
    severity: Severity
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=3000)
    at: datetime


SERVICE_STATUS: Final = Pattern("home/system/{service}/status", SystemStatus, retain=True)
TELEGRAM_NOTIFICATION: Final = Pattern("home/notify/telegram", Notification)


def service_status(service: str) -> Topic[SystemStatus]:
    return SERVICE_STATUS.topic(service=service)


def telegram_notification() -> Topic[Notification]:
    return TELEGRAM_NOTIFICATION.topic()


ALL_SERVICE_STATUS: Final[Subscription[str, SystemStatus]] = SERVICE_STATUS.keyed(
    lambda params: params["service"]
)

TELEGRAM_NOTIFICATIONS: Final[Subscription[None, Notification]] = TELEGRAM_NOTIFICATION.exact()
