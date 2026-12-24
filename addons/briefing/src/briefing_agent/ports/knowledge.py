from typing import Protocol

from briefing_agent.domain import Chunk


class KnowledgeStore(Protocol):
    async def search(self, query: str, limit: int = 5) -> list[Chunk]: ...
