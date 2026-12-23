import asyncio
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Final

from pydantic import ValidationError
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from home_platform.capabilities import CapabilityError
from home_platform.journal.markers import Kind
from home_platform.journal.records import Entry, JournalError, Priority, cursor
from home_platform.ui.api.common import Strict, answer, event, parts, stream
from home_platform.ui.history import Extent, Series
from home_platform.ui.journal import PAGE, Around, Filter, Page, paged, starts
from home_platform.ui.queries import log_filter, query_data, resume_from


class Line(Strict):
    cursor: str
    at: datetime
    unit: str
    priority: Priority
    message: str
    kind: Kind | None
    boot_start: bool


class Lines(Strict):
    rows: list[Line]
    at_start: bool


class Range(Strict):
    series: Series
    note: str | None
    low: float | None
    high: float | None


class Logs(Strict):
    rows: list[Line]
    at_start: bool
    after: str | None
    archived: int
    unavailable: str | None
    readings: list[Range] | None


class Window(Strict):
    query: str


def line(entry: Entry, begun: frozenset[str]) -> Line:
    return Line(
        cursor=entry.cursor,
        at=entry.at,
        unit=entry.unit,
        priority=entry.priority,
        message=entry.message,
        kind=entry.kind,
        boot_start=entry.cursor in begun,
    )


def lines(page: Page, chosen: Filter) -> list[Line]:
    ordered = reversed(page.rows) if chosen.newest_first else iter(page.rows)
    return [line(entry, page.starts) for entry in ordered]


def ranged(extent: Extent) -> Range:
    low, high = extent.bounds or (None, None)
    return Range(series=extent.series, note=extent.note, low=low, high=high)


async def logs(request: Request) -> Response:
    found = parts(request)
    chosen = log_filter(request)
    page = paged([])
    archived = 0
    unavailable = None
    try:
        page = paged(await found.journal.newest(chosen))
        archived = await asyncio.to_thread(found.journal.archived)
    except (CapabilityError, JournalError) as error:
        unavailable = str(error)
    readings = found.monitor.readings(chosen.since, chosen.until)
    return answer(
        Logs(
            rows=lines(page, chosen),
            at_start=len(page.rows) < PAGE,
            after=page.rows[-1].cursor if page.rows else None,
            archived=archived,
            unavailable=unavailable,
            readings=None if readings is None else [ranged(extent) for extent in readings],
        )
    )


async def older(request: Request) -> Response:
    chosen = log_filter(request, "before")
    try:
        page = paged(
            await parts(request).journal.older(
                cursor(request.query_params.get("before", "")), chosen
            )
        )
    except JournalError:
        raise HTTPException(status_code=400) from None
    except CapabilityError:
        raise HTTPException(status_code=404) from None
    return answer(Lines(rows=lines(page, chosen), at_start=len(page.rows) < PAGE))


async def follow(request: Request) -> Response:
    chosen = log_filter(request, "after")
    after = resume_from(request)
    try:
        batches = parts(request).journal.follow(after, chosen)
    except CapabilityError:
        raise HTTPException(status_code=404) from None

    async def events() -> AsyncIterator[str]:
        previous = after
        async for batch in batches:
            begun = starts(batch, previous)
            payload = Lines(rows=[line(entry, begun) for entry in batch], at_start=False)
            yield event("log", payload.model_dump_json(), batch[-1].cursor)
            previous = batch[-1].cursor

    return stream(events())


async def around(request: Request) -> Response:
    try:
        chosen = Around.model_validate(query_data(request)).window()
    except ValidationError:
        raise HTTPException(status_code=400) from None
    return answer(Window(query=chosen.query()))


ROUTES: Final = [
    Route("/api/logs", logs),
    Route("/api/logs/older", older),
    Route("/api/logs/stream", follow),
    Route("/api/logs/around", around),
]
