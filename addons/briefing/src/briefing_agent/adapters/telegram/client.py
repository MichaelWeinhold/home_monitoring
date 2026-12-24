from collections.abc import Mapping, Sequence
from typing import Final

import httpx

from briefing_agent.domain import Button

TELEGRAM_API = "https://api.telegram.org"
LIMIT: Final = 4096
TRUNCATED: Final = "\n… (truncated)"


def units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def clip(text: str) -> str:
    if units(text) <= LIMIT:
        return text
    room = (LIMIT - units(TRUNCATED)) * 2
    return text.encode("utf-16-le")[:room].decode("utf-16-le", errors="ignore") + TRUNCATED


class TelegramError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class TelegramClient:
    def __init__(
        self,
        token: str,
        client: httpx.AsyncClient | None = None,
        api_base: str = TELEGRAM_API,
        request_timeout: float = 70.0,
    ) -> None:
        self._prefix = f"{api_base.rstrip('/')}/bot{token}"
        self._owned = client is None
        self._client = client if client is not None else httpx.AsyncClient(timeout=request_timeout)

    async def call(self, method: str, payload: Mapping[str, object]) -> object:
        response = await self._client.post(f"{self._prefix}/{method}", json=dict(payload))
        if response.is_error:
            raise TelegramError(f"{method}: HTTP {response.status_code}", response.status_code)
        body: object = response.json()
        if not isinstance(body, dict):
            raise TelegramError(f"{method}: response was not an object")
        if body.get("ok") is not True:
            raise TelegramError(f"{method}: {body.get('description', 'rejected by Telegram')}")
        result: object = body.get("result")
        return result

    async def get_updates(self, offset: int | None, timeout: int) -> list[object]:
        payload: dict[str, object] = {"timeout": timeout, "allowed_updates": ["message"]}
        if offset is not None:
            payload["offset"] = offset
        result = await self.call("getUpdates", payload)
        if not isinstance(result, list):
            raise TelegramError("getUpdates: result was not a list")
        return list(result)

    async def send_message(
        self,
        chat_id: int,
        text: str,
        buttons: Sequence[Button] = (),
    ) -> None:
        payload: dict[str, object] = {"chat_id": chat_id, "text": clip(text)}
        if buttons:
            keyboard = [
                [{"text": button.text, "callback_data": button.callback_data}] for button in buttons
            ]
            payload["reply_markup"] = {"inline_keyboard": keyboard}
        await self.call("sendMessage", payload)

    async def close(self) -> None:
        if self._owned:
            await self._client.aclose()
