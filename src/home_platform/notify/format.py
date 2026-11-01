import html
import re
from datetime import datetime
from typing import Final

from home_platform.bus.contracts import Notification, Severity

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


def raised(at: datetime, delivered: datetime) -> str:
    local = at.astimezone()
    if local.date() == delivered.astimezone().date():
        return f"{local:%H:%M}"
    return f"{local:%Y-%m-%d %H:%M}"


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
