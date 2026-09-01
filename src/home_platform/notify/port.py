from typing import Protocol

from home_platform.bus.contracts import Notification


class NotifyError(RuntimeError):
    pass


class Notifier(Protocol):
    async def notify(self, notification: Notification) -> None: ...
