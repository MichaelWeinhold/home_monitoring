from home_platform.bus import contracts
from home_platform.bus.contracts import Notification
from home_platform.bus.port import Bus


class BusNotifier:
    def __init__(self, bus: Bus, service: str) -> None:
        self._bus = bus
        self._service = service

    async def notify(self, notification: Notification) -> None:
        await self._bus.publish(contracts.notification(self._service), notification)
