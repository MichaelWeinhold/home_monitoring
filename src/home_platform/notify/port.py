from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from home_platform.bus.contracts import Notification
from home_platform.config_file import ChannelName


class NotifyError(RuntimeError):
    pass


class Notifier(Protocol):
    async def notify(self, notification: Notification) -> None: ...


@dataclass(frozen=True, slots=True)
class Unanswered:
    reason: str
    lasting: bool


class Channel(Protocol):
    @property
    def name(self) -> ChannelName: ...

    async def send(self, service: str, notification: Notification, delivered: datetime) -> None: ...

    async def answered(self) -> Unanswered | None: ...

    async def close(self) -> None: ...
