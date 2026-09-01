from home_platform.bus.contracts import (
    TELEGRAM_NOTIFICATIONS,
    Notification,
    ServiceState,
)
from home_platform.bus.port import Bus
from home_platform.logging import get_logger
from home_platform.notify.format import render
from home_platform.notify.port import NotifyError
from home_platform.notify.settings import SERVICE
from home_platform.notify.telegram import TelegramSender
from home_platform.presence import announce


class NotifierService:
    def __init__(self, bus: Bus, sender: TelegramSender) -> None:
        self._bus = bus
        self._sender = sender
        self._log = get_logger("home_platform.notify")

    async def start(self) -> None:
        await self._bus.subscribe(TELEGRAM_NOTIFICATIONS, self.deliver)
        await announce(self._bus, SERVICE, ServiceState.ONLINE)
        self._log.info("notifier ready")

    async def deliver(self, _: None, notification: Notification) -> None:
        try:
            await self._sender.send(render(notification))
        except NotifyError as error:
            self._log.error(
                "the alert could not be delivered",
                service=notification.service,
                title=notification.title,
                error=str(error),
            )
