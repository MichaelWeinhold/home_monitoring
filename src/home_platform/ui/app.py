from collections.abc import AsyncIterator
from datetime import UTC, datetime
from functools import cache
from hashlib import sha256
from pathlib import Path
from typing import Final
from urllib.parse import parse_qs, quote

from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates
from starlette.types import Scope

from home_platform.bus.contracts import ServiceState, SystemStatus
from home_platform.capabilities import CapabilityError
from home_platform.ui.identity import viewer
from home_platform.ui.journal import (
    PAGE,
    UNITS,
    Entry,
    Filter,
    Include,
    Journal,
    JournalError,
    Priority,
    cursor,
)
from home_platform.ui.status import StatusBoard

PACKAGE: Final = Path(__file__).resolve().parent
STATIC: Final = PACKAGE / "static"
RETRY_MILLISECONDS: Final = 500
REFRESH_SECONDS: Final = 30.0
UNKNOWN: Final = "time unknown"
PAGES: Final = (("/", "Dashboard", "dashboard"), ("/logs", "Logs", "logs"))
HEADERS: Final = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
IMMUTABLE: Final = "public, max-age=31536000, immutable"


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


def clock(at: datetime) -> str:
    return at.astimezone().strftime("%H:%M:%S.%f")[:-3]


def unit(name: str) -> str:
    return name.removesuffix(".service")


def minute(at: datetime) -> str:
    start = at.astimezone()
    return f"{start.day} {start:%b} {start:%H:%M}"


def field(at: datetime | None) -> str:
    return "" if at is None else at.astimezone().strftime("%Y-%m-%dT%H:%M")


@cache
def version(name: str) -> str:
    return sha256((STATIC / name).read_bytes()).hexdigest()[:12]


def asset(name: str) -> str:
    return f"/static/{name}?v={version(name)}"


class Assets(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        versioned = "v" in parse_qs(bytes(scope["query_string"]).decode("latin-1"))
        response.headers["Cache-Control"] = IMMUTABLE if versioned else "no-cache"
        return response


templates: Final = Jinja2Templates(directory=PACKAGE / "templates")
templates.env.filters["ago"] = ago
templates.env.filters["since"] = since
templates.env.filters["local"] = local
templates.env.filters["when"] = when
templates.env.filters["clock"] = clock
templates.env.filters["unit"] = unit
templates.env.filters["minute"] = minute
templates.env.filters["field"] = field
templates.env.globals["pages"] = PAGES
templates.env.globals["asset"] = asset
templates.env.globals["units"] = UNITS
templates.env.globals["priorities"] = tuple(Priority)
templates.env.globals["Include"] = Include


def event(name: str, data: str, identifier: str | None = None) -> str:
    lines = "".join(f"data: {line}\n" for line in data.splitlines())
    prefix = f"id: {identifier}\n" if identifier is not None else ""
    return f"{prefix}event: {name}\n{lines}\n"


def stream_url(entries: list[Entry], chosen: Filter) -> str:
    pairs = [chosen.query()] if chosen.query() else []
    if entries:
        pairs.append(f"after={quote(entries[-1].cursor, safe='')}")
    return "/logs/stream" + ("?" + "&".join(pairs) if pairs else "")


def shown(entries: list[Entry], chosen: Filter) -> list[Entry]:
    return list(reversed(entries)) if chosen.newest_first else entries


def log_rows(entries: list[Entry], chosen: Filter) -> str:
    return templates.get_template("log_rows.html").render(entries=shown(entries, chosen))


def log_more(entries: list[Entry], chosen: Filter, oob: bool) -> str:
    return templates.get_template("log_more.html").render(
        at_start=len(entries) < PAGE, chosen=chosen, oob=oob
    )


def log_filter(request: Request, *own: str) -> Filter:
    params = request.query_params
    data: dict[str, object] = {}
    for key in dict.fromkeys(params.keys()):
        if key in own:
            continue
        values = params.getlist(key)
        if key != "unit" and len(values) > 1:
            raise HTTPException(status_code=400)
        data[key] = tuple(values) if key == "unit" else values[0]
    try:
        return Filter.model_validate(data)
    except ValidationError:
        raise HTTPException(status_code=400) from None


def resume_from(request: Request) -> str | None:
    value = request.headers.get("last-event-id") or request.query_params.get("after")
    if not value:
        return None
    try:
        return cursor(value)
    except JournalError:
        raise HTTPException(status_code=400) from None


def status_strip(
    services: list[SystemStatus], now: datetime, unreachable: str | None = None
) -> str:
    return templates.get_template("status.html").render(
        services=services, now=now, unreachable=unreachable
    )


def build_app(board: StatusBoard, journal: Journal) -> Starlette:
    def page(request: Request, name: str, context: dict[str, object]) -> Response:
        return templates.TemplateResponse(
            request,
            name,
            {"viewer": viewer(request), "current": request.url.path, **context},
            headers=HEADERS,
        )

    async def index(request: Request) -> Response:
        return page(
            request,
            "index.html",
            {
                "services": board.snapshot(),
                "now": datetime.now(UTC),
                "unreachable": board.unreachable,
            },
        )

    async def logs(request: Request) -> Response:
        chosen = log_filter(request)
        entries: list[Entry] = []
        unavailable = None
        try:
            entries = await journal.newest(chosen)
        except (CapabilityError, JournalError) as error:
            unavailable = str(error)
        return page(
            request,
            "logs.html",
            {
                "entries": shown(entries, chosen),
                "at_start": len(entries) < PAGE,
                "stream": stream_url(entries, chosen),
                "chosen": chosen,
                "unavailable": unavailable,
            },
        )

    async def status_stream(request: Request) -> Response:
        async def events() -> AsyncIterator[str]:
            yield f"retry: {RETRY_MILLISECONDS}\n\n"
            async for services in board.changes(REFRESH_SECONDS):
                yield event("status", status_strip(services, datetime.now(UTC), board.unreachable))

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={**HEADERS, "Cache-Control": "no-store"},
        )

    async def log_stream(request: Request) -> Response:
        chosen = log_filter(request, "after")
        try:
            batches = journal.follow(resume_from(request), chosen)
        except CapabilityError:
            raise HTTPException(status_code=404) from None

        async def events() -> AsyncIterator[str]:
            yield f"retry: {RETRY_MILLISECONDS}\n\n"
            async for batch in batches:
                yield event("log", log_rows(batch, chosen), batch[-1].cursor)

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={**HEADERS, "Cache-Control": "no-store"},
        )

    async def log_older(request: Request) -> Response:
        chosen = log_filter(request, "before")
        before = request.query_params.get("before", "")
        try:
            entries = await journal.older(cursor(before), chosen)
        except JournalError:
            raise HTTPException(status_code=400) from None
        except CapabilityError:
            raise HTTPException(status_code=404) from None
        return Response(
            log_rows(entries, chosen) + log_more(entries, chosen, oob=True),
            media_type="text/html",
            headers={**HEADERS, "Cache-Control": "no-store"},
        )

    return Starlette(
        routes=[
            Route("/", index),
            Route("/logs", logs),
            Route("/status/stream", status_stream),
            Route("/logs/stream", log_stream),
            Route("/logs/older", log_older),
            Mount("/static", Assets(directory=STATIC), name="static"),
        ]
    )
