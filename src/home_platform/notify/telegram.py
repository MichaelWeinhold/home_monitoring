import asyncio
import html
import re
from datetime import datetime
from typing import Final

import httpx

from home_platform.bus.contracts import Notification, Severity
from home_platform.config_file import ChannelName
from home_platform.logging import get_logger
from home_platform.notify.format import raised
from home_platform.notify.port import NotifyError
from home_platform.notify.settings import TelegramSettings
from home_platform.readiness import Unanswered

RETRYABLE = frozenset({429})
LIMIT: Final = 4096
TRUNCATED: Final = "\n… (truncated)"
PARTIAL_ENTITY: Final = re.compile(r"&[a-z]{0,3}$")
MARKERS: Final = {
    Severity.INFO: "🔵",
    Severity.WARNING: "🟠",
    Severity.CRITICAL: "🔴",
}


def escape(text: str) -> str:
    return html.escape(text, quote=False)


def clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return PARTIAL_ENTITY.sub("", text[:limit])


def render(service: str, notification: Notification, delivered: datetime) -> str:
    head = (
        f"{MARKERS[notification.severity]} <b>{escape(notification.title)}</b>\n"
        f"<i>{escape(service)} · {raised(notification.at, delivered)}</i>"
    )
    if not notification.body:
        return clip(head, LIMIT)
    body = escape(notification.body)
    room = LIMIT - len(head) - 2
    if len(body) <= room:
        return f"{head}\n\n{body}"
    return f"{head}\n\n{clip(body, room - len(TRUNCATED))}{TRUNCATED}"


class TelegramChannel:
    def __init__(self, settings: TelegramSettings, client: httpx.AsyncClient | None = None) -> None:
        self._chat_id = settings.chat_id
        base = f"{settings.api_base.rstrip('/')}/bot{settings.bot_token}"
        self._url = f"{base}/sendMessage"
        self._probe = f"{base}/getMe"
        self._attempts = settings.attempts
        self._backoff = settings.retry_backoff_seconds
        self._owned = client is None
        self._client = client or httpx.AsyncClient(timeout=settings.timeout_seconds)
        self._log = get_logger("home_platform.notify")

    @property
    def name(self) -> ChannelName:
        return ChannelName.TELEGRAM

    async def send(self, service: str, notification: Notification, delivered: datetime) -> None:
        await self._post(render(service, notification, delivered))

    async def _post(self, text: str) -> None:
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

    async def answered(self) -> Unanswered | None:
        try:
            response = await self._client.post(self._probe)
        except httpx.HTTPError as error:
            return Unanswered(type(error).__name__, lasting=False)
        if not response.is_error:
            return None
        status = response.status_code
        return Unanswered(f"HTTP {status}", lasting=status < 500 and status not in RETRYABLE)

    async def close(self) -> None:
        if self._owned:
            await self._client.aclose()
