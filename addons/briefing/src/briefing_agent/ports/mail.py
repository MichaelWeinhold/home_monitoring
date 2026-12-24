from typing import Protocol

from briefing_agent.domain import DraftReply


class MailWriter(Protocol):
    async def create_draft(self, draft: DraftReply) -> DraftReply: ...

    async def send_draft(self, draft: DraftReply) -> DraftReply: ...
