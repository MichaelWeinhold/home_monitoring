from collections.abc import AsyncIterator
from pathlib import Path
from typing import Final

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates

from home_platform.bus.contracts import SystemStatus
from home_platform.ui.identity import viewer
from home_platform.ui.status import StatusBoard

PACKAGE: Final = Path(__file__).resolve().parent
RETRY_MILLISECONDS: Final = 500
HEADERS: Final = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}

templates: Final = Jinja2Templates(directory=PACKAGE / "templates")


def event(name: str, data: str) -> str:
    lines = "".join(f"data: {line}\n" for line in data.splitlines())
    return f"event: {name}\n{lines}\n"


def status_strip(services: list[SystemStatus]) -> str:
    return templates.get_template("status.html").render(services=services)


def build_app(board: StatusBoard) -> Starlette:
    async def index(request: Request) -> Response:
        return templates.TemplateResponse(
            request,
            "index.html",
            {"viewer": viewer(request), "services": board.snapshot()},
            headers=HEADERS,
        )

    async def status_stream(request: Request) -> Response:
        async def events() -> AsyncIterator[str]:
            yield f"retry: {RETRY_MILLISECONDS}\n\n"
            async for services in board.changes():
                yield event("status", status_strip(services))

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
