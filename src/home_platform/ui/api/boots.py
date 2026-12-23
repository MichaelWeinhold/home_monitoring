import asyncio
from contextlib import suppress
from datetime import datetime
from typing import Final

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from home_platform.capabilities import CapabilityError
from home_platform.journal.records import JournalError
from home_platform.ui.api.common import Strict, answer, parts
from home_platform.ui.boots import Boot, Stretch


class Span(Strict):
    seconds: float
    bounded: bool
    last_alive: datetime | None
    bound: str | None


class Run(Strict):
    identity: str
    reason: str
    started: datetime | None
    running: bool
    up: Span | None
    off: Span | None
    query: str | None
    pruned: bool
    snapshot: bool


class Runs(Strict):
    rows: list[Run]
    note: str | None
    archived: int | None


def span(stretch: Stretch | None) -> Span | None:
    if stretch is None:
        return None
    alive = stretch.alive
    return Span(
        seconds=stretch.length.total_seconds(),
        bounded=stretch.bounded,
        last_alive=None if alive is None else alive.at,
        bound=None if alive is None else alive.bound,
    )


def run(boot: Boot) -> Run:
    return Run(
        identity=boot.identity,
        reason=boot.reason,
        started=boot.started,
        running=boot.running,
        up=span(boot.up),
        off=span(boot.off),
        query=boot.query,
        pruned=boot.pruned,
        snapshot=boot.snapshot,
    )


async def boots(request: Request) -> Response:
    found = parts(request)
    section = await asyncio.to_thread(found.boots.section)
    archived: int | None = None
    with suppress(CapabilityError, JournalError):
        archived = await asyncio.to_thread(found.journal.archived)
    return answer(
        Runs(rows=[run(boot) for boot in section.rows], note=section.note, archived=archived)
    )


ROUTES: Final = [Route("/api/boots", boots)]
