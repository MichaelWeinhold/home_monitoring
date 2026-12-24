from collections.abc import Sequence
from typing import Protocol

from briefing_agent.domain import Button


class Notifier(Protocol):
    async def send(self, message: str, buttons: Sequence[Button] = ()) -> None: ...
