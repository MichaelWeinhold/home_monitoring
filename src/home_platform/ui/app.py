from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates

from home_platform.bus.contracts import ServiceState, SystemStatus
from home_platform.ui.identity import viewer
from home_platform.ui.status import StatusBoard

PACKAGE: Final = Path(__file__).resolve().parent
RETRY_MILLISECONDS: Final = 500
REFRESH_SECONDS: Final = 30.0
UNKNOWN: Final = "time unknown"
HEADERS: Final = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def ago(at: datetime, now: datetime) -> str:
    minutes = max(0, int((now - at).total_seconds())) // 60
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 24 * 60:
        return f"{minutes // 60} h ago"
    return f"{minutes // (24 * 60)} d ago"


def since(at: datetime, now: datetime) -> str:
    start = at.astimezone()
    if start.date() == now.astimezone().date():
        return f"since {start:%H:%M}"
    return f"since {start.day} {start:%b} {start:%H:%M}"


def local(at: datetime) -> str:
    return at.astimezone().strftime("%Y-%m-%d %H:%M %Z")


def when(status: SystemStatus, now: datetime) -> str:
    if status.at is None:
        return UNKNOWN
    if status.state is ServiceState.ONLINE:
        return since(status.at, now)
    return ago(status.at, now)


templates: Final = Jinja2Templates(directory=PACKAGE / "templates")
templates.env.filters["ago"] = ago
templates.env.filters["since"] = since
templates.env.filters["local"] = local
templates.env.filters["when"] = when


def event(name: str, data: str) -> str:
    lines = "".join(f"data: {line}\n" for line in data.splitlines())
    return f"event: {name}\n{lines}\n"


def status_strip(services: list[SystemStatus], now: datetime) -> str:
    return templates.get_template("status.html").render(services=services, now=now)


def build_app(board: StatusBoard) -> Starlette:
    async def index(request: Request) -> Response:
        return templates.TemplateResponse(
            request,
            "index.html",
            {"viewer": viewer(request), "services": board.snapshot(), "now": datetime.now(UTC)},
            headers=HEADERS,
        )

    async def status_stream(request: Request) -> Response:
        async def events() -> AsyncIterator[str]:
            yield f"retry: {RETRY_MILLISECONDS}\n\n"
            async for services in board.changes(REFRESH_SECONDS):
                yield event("status", status_strip(services, datetime.now(UTC)))

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={**HEADERS, "Cache-Control": "no-store"},
        )

    return Starlette(
        routes=[
            Route("/", index),
            Route("/status/stream", status_stream),
            Mount("/static", StaticFiles(directory=PACKAGE / "static"), name="static"),
        ]
    )
