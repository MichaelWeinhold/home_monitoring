from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from home_platform.bus.contracts import Notification


class NotifyError(RuntimeError):
    pass


class Notifier(Protocol):
    async def notify(self, notification: Notification) -> None: ...


class ChannelName(StrEnum):
    TELEGRAM = "telegram"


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
