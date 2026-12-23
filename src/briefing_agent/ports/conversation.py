from typing import Protocol

from briefing_agent.domain import Command


class Conversation(Protocol):
    async def poll(self) -> list[Command]: ...

    async def answer(self, command: Command, text: str) -> None: ...

    async def acknowledge(self) -> None: ...
