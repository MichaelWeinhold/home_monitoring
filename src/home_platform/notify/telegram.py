import asyncio

import httpx

from home_platform.logging import get_logger
from home_platform.notify.port import NotifyError
from home_platform.notify.settings import NotifierSettings

RETRYABLE = frozenset({429})


class TelegramSender:
    def __init__(self, settings: NotifierSettings, client: httpx.AsyncClient | None = None) -> None:
        self._chat_id = settings.chat_id
        self._url = f"{settings.api_base.rstrip('/')}/bot{settings.bot_token}/sendMessage"
        self._attempts = settings.attempts
        self._backoff = settings.retry_backoff_seconds
        self._owned = client is None
        self._client = client or httpx.AsyncClient(timeout=settings.timeout_seconds)
        self._log = get_logger("home_platform.notify")

    async def send(self, text: str) -> None:
        payload = {"chat_id": self._chat_id, "text": text, "parse_mode": "HTML"}
        for attempt in range(1, self._attempts + 1):
            try:
                response = await self._client.post(self._url, data=payload)
            except httpx.HTTPError as error:
                failure = f"{type(error).__name__}: {error}"
            else:
                if not response.is_error:
                    return
                failure = f"HTTP {response.status_code}: {response.text[:200]}"
                if response.status_code < 500 and response.status_code not in RETRYABLE:
                    raise NotifyError(f"Telegram rejected the message, {failure}")
            if attempt == self._attempts:
                raise NotifyError(
                    f"Telegram unreachable after {self._attempts} attempts, {failure}"
                )
            self._log.warning("retrying the Telegram send", attempt=attempt, error=failure)
            await asyncio.sleep(self._backoff * attempt)

    async def close(self) -> None:
        if self._owned:
            await self._client.aclose()
