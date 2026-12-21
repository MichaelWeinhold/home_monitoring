from collections.abc import Callable
from datetime import UTC, datetime

from home_platform.bus.contracts import (
    TELEGRAM_NOTIFICATIONS,
    Notification,
    ServiceState,
)
from home_platform.bus.port import Bus
from home_platform.logging import get_logger
from home_platform.notify.port import Channel, NotifyError
from home_platform.notify.settings import SERVICE
from home_platform.presence import announce
from home_platform.registry import ALERTERS


def now_utc() -> datetime:
    return datetime.now(UTC)


class NotifierService:
    def __init__(
        self,
        bus: Bus,
        channels: tuple[Channel, ...],
        clock: Callable[[], datetime] = now_utc,
    ) -> None:
        self._bus = bus
        self._channels = channels
        self._clock = clock
        self._log = get_logger("home_platform.notify")

    async def listen(self) -> None:
        await self._bus.subscribe(TELEGRAM_NOTIFICATIONS, self.deliver)

    async def start(self) -> None:
        await announce(self._bus, SERVICE, ServiceState.ONLINE)
        self._log.info("notifier ready")

    async def deliver(self, service: str, notification: Notification) -> None:
        if service not in ALERTERS:
            self._log.warning(
                "an alert from an unknown sender was dropped",
                service=service,
                title=notification.title,
            )
            return
        delivered = self._clock()
        for channel in self._channels:
            await self._deliver(channel, service, notification, delivered)

    async def _deliver(
        self, channel: Channel, service: str, notification: Notification, delivered: datetime
    ) -> None:
        try:
            await channel.send(service, notification, delivered)
        except NotifyError as error:
            self._log.error(
                "the alert could not be delivered",
                service=service,
                title=notification.title,
                error=str(error),
            )
            return
        self._log.info("the alert was delivered", service=service, title=notification.title)
