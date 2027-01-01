from datetime import datetime
from typing import Protocol

from home_platform.bus.contracts import Notification
from home_platform.config_file import ChannelName
from home_platform.readiness import Unanswered


class NotifyError(RuntimeError):
    pass


class Notifier(Protocol):
    async def notify(self, notification: Notification) -> None: ...


class Channel(Protocol):
    @property
    def name(self) -> ChannelName: ...

    async def send(self, service: str, notification: Notification, delivered: datetime) -> None: ...

    async def answered(self) -> Unanswered | None: ...

    async def close(self) -> None: ...
