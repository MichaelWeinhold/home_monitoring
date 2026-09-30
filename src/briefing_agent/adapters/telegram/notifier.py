from collections.abc import Sequence

from briefing_agent.adapters.telegram.client import TelegramClient
from briefing_agent.domain import Button


class TelegramNotifier:
    def __init__(self, client: TelegramClient, chat_id: int) -> None:
        self._client = client
        self._chat_id = chat_id

    async def send(self, message: str, buttons: Sequence[Button] = ()) -> None:
        await self._client.send_message(self._chat_id, message, buttons)
