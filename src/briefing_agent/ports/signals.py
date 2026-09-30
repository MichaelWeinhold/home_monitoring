from datetime import datetime
from typing import Protocol

from briefing_agent.domain import Signal


class SignalSource(Protocol):
    @property
    def name(self) -> str: ...

    async def fetch(self, since: datetime) -> list[Signal]: ...
