from briefing_agent.domain import Chunk


class NullKnowledgeStore:
    async def search(self, query: str, limit: int = 5) -> list[Chunk]:
        return []
