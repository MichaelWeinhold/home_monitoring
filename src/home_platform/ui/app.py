import asyncio
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import UTC, date, datetime, time
from functools import cache
from hashlib import sha256
from pathlib import Path
from typing import Final
from urllib.parse import parse_qs, quote

from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates
from starlette.types import Scope

from home_platform.audit import Result
from home_platform.bus.contracts import ServiceState, SystemStatus
from home_platform.capabilities import CapabilityError
from home_platform.journal.markers import Marker
from home_platform.journal.records import UNITS, Entry, JournalError, Priority, cursor
from home_platform.logging import get_logger
from home_platform.notify.rules import RULES, Rules
from home_platform.sleep.schedule import WEEKDAYS, Change, Schedule, ScheduleError
from home_platform.systemd import headline
from home_platform.ui.api import ROUTES
from home_platform.ui.api.common import REFRESH_SECONDS, event, stream
from home_platform.ui.control import AuditError, ControlError, requested
from home_platform.ui.forms import FormError
from home_platform.ui.frontend import Built, Frontend, Secured, security
from home_platform.ui.history import HEIGHT, SPANS, WIDTH, Series
from home_platform.ui.identity import oversized, privileged, same_origin, viewer
from home_platform.ui.journal import (
    PAGE,
    SEARCH,
    Around,
    Filter,
    Include,
    Page,
    paged,
    starts,
)
from home_platform.ui.monitor import LABELS, Gauge, duration
from home_platform.ui.notifications import submitted as rules_submitted
from home_platform.ui.parts import Parts
from home_platform.ui.power import now, refusal
from home_platform.ui.power import submitted as window_submitted
from home_platform.ui.queries import log_filter, query_data, resume_from
from home_platform.ui.units import Row
from home_platform.ui.units import table as table_of

PACKAGE: Final = Path(__file__).resolve().parent
STATIC: Final = PACKAGE / "static"
HUES: Final = 10
UNKNOWN: Final = "time unknown"
PAGES: Final = (
    ("/", "Dashboard", "dashboard"),
    ("/logs", "Logs", "logs"),
    ("/monitor", "Monitor", "monitor"),
    ("/config", "Config", "config"),
)
POWER: Final = "/config/power"
NOTIFICATIONS: Final = "/config/notifications"
SECTIONS: Final = (
    (POWER, "Power"),
    (NOTIFICATIONS, "Notifications"),
)
DEFAULT_DAYS: Final = "7"
REFUSED: Final = 422
UNDONE: Final = 502
UNRECORDED: Final = 500
NO_STORE: Final = {"Cache-Control": "no-store"}
IMMUTABLE: Final = "public, max-age=31536000, immutable"

log: Final = get_logger("home_platform.ui")


def top(path: str) -> str:
    return "/" + path.split("/", 2)[1]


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
    return at.astimezone().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def unit(name: str) -> str:
    return name.removesuffix(".service")


def hue(name: str) -> int | None:
    return UNITS.index(name) % HUES if name in UNITS else None


def day(on: date, today: date) -> str:
    return "Today" if on == today else f"{on.day} {on:%b}"


def span(start: str, end: str) -> str:
    return start if start == end else f"{start} \N{EN DASH} {end}"


def period(chosen: Filter) -> str:
    today = date.today()
    days = span(day(chosen.from_day, today), day(chosen.to_day, today))
    if chosen.start is None and chosen.end is None:
        return days
    end = "24:00" if chosen.end is None else hhmm(chosen.end)
    return f"{days}, {span(hhmm(chosen.start or time.min), end)}"


def stamp(at: datetime) -> str:
    return f"{at:%a} {at.day} {at:%b}, {at:%H:%M}"


def hhmm(at: time) -> str:
    return at.isoformat(timespec="minutes")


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
templates.env.filters["duration"] = duration
templates.env.filters["local"] = local
templates.env.filters["when"] = when
templates.env.filters["clock"] = clock
templates.env.filters["unit"] = unit
templates.env.filters["hue"] = hue
templates.env.filters["period"] = period
templates.env.filters["stamp"] = stamp
templates.env.filters["hhmm"] = hhmm
templates.env.globals["pages"] = PAGES
templates.env.globals["asset"] = asset
templates.env.globals["units"] = UNITS
templates.env.globals["priorities"] = tuple(Priority)
templates.env.globals["Include"] = Include
templates.env.globals["search_limit"] = SEARCH
templates.env.globals["today"] = date.today
templates.env.globals["weekdays"] = WEEKDAYS
templates.env.globals["Change"] = Change
templates.env.globals["sections"] = SECTIONS
templates.env.globals["notify_rules"] = RULES
templates.env.globals["spark_width"] = WIDTH
templates.env.globals["spark_height"] = HEIGHT
templates.env.globals["spans"] = SPANS
templates.env.globals["series_labels"] = LABELS


def stream_url(entries: list[Entry], chosen: Filter) -> str:
    pairs = [chosen.query()] if chosen.query() else []
    if entries:
        pairs.append(f"after={quote(entries[-1].cursor, safe='')}")
    return "/logs/stream" + ("?" + "&".join(pairs) if pairs else "")


def shown(entries: list[Entry], chosen: Filter) -> list[Entry]:
    return list(reversed(entries)) if chosen.newest_first else entries


def log_rows(page: Page, chosen: Filter) -> str:
    return templates.get_template("log_rows.html").render(
        entries=shown(page.rows, chosen), starts=page.starts
    )


def log_more(entries: list[Entry], chosen: Filter, oob: bool) -> str:
    return templates.get_template("log_more.html").render(
        at_start=len(entries) < PAGE, chosen=chosen, oob=oob
    )


def status_strip(
    services: Mapping[str, SystemStatus],
    now: datetime,
    unreachable: str | None = None,
    units: Sequence[Row] = (),
    unread: str | None = None,
    controls: bool = False,
) -> str:
    return templates.get_template("status.html").render(
        services=services,
        now=now,
        unreachable=unreachable,
        units=units,
        unread=unread,
        controls=controls,
    )


def gauge_grid(gauges: list[Gauge]) -> str:
    return templates.get_template("gauges.html").render(gauges=gauges)


def build_app(parts: Parts, frontend: Frontend | None = None) -> Starlette:
    board, journal, power, units = parts.board, parts.journal, parts.power, parts.units
    control, monitor, notifications, boots = (
        parts.control,
        parts.monitor,
        parts.notifications,
        parts.boots,
    )

    def page(
        request: Request, name: str, context: dict[str, object], status: int = 200
    ) -> Response:
        return templates.TemplateResponse(
            request,
            name,
            {"viewer": viewer(request), "current": top(request.url.path), **context},
            status_code=status,
        )

    async def index(request: Request) -> Response:
        return await index_page(request)

    async def index_page(
        request: Request, problem: str | None = None, status: int = 200
    ) -> Response:
        services = board.snapshot()
        table, unread = await table_of(units, services)
        return page(
            request,
            "index.html",
            {
                "services": services,
                "now": datetime.now(UTC),
                "unreachable": board.unreachable,
                "units": table,
                "unread": unread,
                "controls": viewer(request) is not None,
                "problem": problem,
            },
            status,
        )

    async def logs(request: Request) -> Response:
        chosen = log_filter(request)
        entries = paged([])
        archived = 0
        unavailable = None
        try:
            entries = paged(await journal.newest(chosen))
            archived = journal.archived()
        except (CapabilityError, JournalError) as error:
            unavailable = str(error)
        return page(
            request,
            "logs.html",
            {
                "entries": shown(entries.rows, chosen),
                "starts": entries.starts,
                "at_start": len(entries.rows) < PAGE,
                "stream": stream_url(entries.rows, chosen),
                "chosen": chosen,
                "archived": archived,
                "unavailable": unavailable,
                "boots": await asyncio.to_thread(boots.section),
                "readings": monitor.readings(chosen.since, chosen.until),
            },
        )

    async def monitor_view(request: Request) -> Response:
        return page(request, "monitor.html", {"gauges": monitor.gauges()})

    async def monitor_stream(request: Request) -> Response:
        async def events() -> AsyncIterator[str]:
            async for gauges in monitor.changes():
                yield event("gauges", gauge_grid(gauges))

        return stream(events())

    async def monitor_range(request: Request) -> Response:
        try:
            series = Series(request.path_params["series"])
            span = SPANS[int(request.query_params.get("days", DEFAULT_DAYS))]
        except (ValueError, KeyError):
            raise HTTPException(status_code=404) from None
        return page(
            request,
            "monitor_range.html",
            {"label": LABELS[series], "chart": monitor.history(series, span)},
        )

    def power_page(
        request: Request,
        schedule: Schedule,
        problem: str | None = None,
        status: int = 200,
    ) -> Response:
        briefing: time | None = None
        unreadable: str | None = None
        try:
            briefing = power.briefing()
        except ScheduleError as error:
            unreadable = str(error)
        return page(
            request,
            "config_power.html",
            {
                "section": POWER,
                "schedule": schedule,
                "next": schedule.next_transition(now()),
                "briefing": briefing,
                "unreadable": unreadable,
                "problem": problem,
            },
            status,
        )

    def notifications_page(
        request: Request, allowed: Rules, problem: str | None = None, status: int = 200
    ) -> Response:
        return page(
            request,
            "config_notify.html",
            {"section": NOTIFICATIONS, "allowed": allowed, "problem": problem},
            status,
        )

    async def config_moved(request: Request) -> Response:
        return RedirectResponse(POWER, status_code=303)

    async def power_moved(request: Request) -> Response:
        return RedirectResponse(POWER, status_code=303)

    async def power_view(request: Request) -> Response:
        return power_page(request, power.current())

    async def notifications_view(request: Request) -> Response:
        return notifications_page(request, notifications.current())

    async def power_set(request: Request, login: str) -> Response:
        if oversized(request):
            return power_page(request, power.current(), "that is more than a form", REFUSED)
        try:
            content = request.headers.get("content-type", "")
            schedule = window_submitted(content, await request.body())
        except FormError as error:
            return power_page(request, power.current(), str(error), REFUSED)
        try:
            complaint = refusal(schedule, power.briefing())
        except ScheduleError as error:
            return power_page(request, schedule, str(error), REFUSED)
        if complaint is not None:
            return power_page(request, schedule, complaint, REFUSED)
        power.store(schedule)
        log.info(
            Marker.SLEEP_SCHEDULE_SAVED, login=login, schedule=schedule.model_dump(mode="json")
        )
        return RedirectResponse(POWER, status_code=303)

    async def notifications_set(request: Request, login: str) -> Response:
        if oversized(request):
            return notifications_page(
                request, notifications.current(), "that is more than a form", REFUSED
            )
        try:
            content = request.headers.get("content-type", "")
            allowed = rules_submitted(content, await request.body())
        except FormError as error:
            return notifications_page(request, notifications.current(), str(error), REFUSED)
        notifications.store(allowed)
        log.info(
            Marker.NOTIFICATION_RULES_SAVED, login=login, rules=allowed.model_dump(mode="json")
        )
        return RedirectResponse(NOTIFICATIONS, status_code=303)

    async def unit_control(request: Request) -> Response:
        if oversized(request):
            raise HTTPException(status_code=413)
        try:
            unit, verb = requested(request.headers.get("content-type", ""), await request.body())
        except ControlError:
            raise HTTPException(status_code=400) from None
        try:
            outcome = await control.perform(viewer(request), unit, verb, same_origin(request))
        except AuditError as error:
            return await index_page(request, str(error), UNRECORDED)
        except CapabilityError as error:
            return Response(str(error), status_code=409, media_type="text/plain")
        if outcome.result is Result.REFUSED:
            raise HTTPException(status_code=403)
        if outcome.result is Result.FAILED:
            said = headline(outcome.reason) or "systemctl gave no reason"
            return await index_page(request, f"{verb} {unit.name} failed: {said}", UNDONE)
        if not outcome.recorded:
            ran = f"{verb} {unit.name} ran, but the audit could not record its outcome"
            return await index_page(request, ran, UNRECORDED)
        return RedirectResponse("/", status_code=303)

    async def status_stream(request: Request) -> Response:
        async def events() -> AsyncIterator[str]:
            async for services in board.changes(REFRESH_SECONDS):
                table, unread = await table_of(units, services)
                strip = status_strip(
                    services,
                    datetime.now(UTC),
                    board.unreachable,
                    table,
                    unread,
                    viewer(request) is not None,
                )
                yield event("status", strip)

        return stream(events())

    async def log_stream(request: Request) -> Response:
        chosen = log_filter(request, "after")
        after = resume_from(request)
        try:
            batches = journal.follow(after, chosen)
        except CapabilityError:
            raise HTTPException(status_code=404) from None

        async def events() -> AsyncIterator[str]:
            previous = after
            async for batch in batches:
                yield event(
                    "log", log_rows(Page(batch, starts(batch, previous)), chosen), batch[-1].cursor
                )
                previous = batch[-1].cursor

        return stream(events())

    async def log_around(request: Request) -> Response:
        try:
            chosen = Around.model_validate(query_data(request)).window()
        except ValidationError:
            raise HTTPException(status_code=400) from None
        return RedirectResponse(f"/logs?{chosen.query()}", status_code=303)

    async def log_older(request: Request) -> Response:
        chosen = log_filter(request, "before")
        before = request.query_params.get("before", "")
        try:
            entries = paged(await journal.older(cursor(before), chosen))
        except JournalError:
            raise HTTPException(status_code=400) from None
        except CapabilityError:
            raise HTTPException(status_code=404) from None
        return Response(
            log_rows(entries, chosen) + log_more(entries.rows, chosen, oob=True),
            media_type="text/html",
            headers=NO_STORE,
        )

    served = [] if frontend is None else [Mount("/", Built(directory=frontend.build, html=True))]
    app = Starlette(
        routes=[
            *ROUTES,
            Route("/", index),
            Route("/logs", logs),
            Route("/monitor", monitor_view),
            Route("/monitor/stream", monitor_stream),
            Route("/monitor/{series}", monitor_range),
            Route("/config", config_moved),
            Route(POWER, power_view),
            Route(POWER, privileged(power_set), methods=["POST"]),
            Route(NOTIFICATIONS, notifications_view),
            Route(NOTIFICATIONS, privileged(notifications_set), methods=["POST"]),
            Route("/power", power_moved),
            Route("/units", unit_control, methods=["POST"]),
            Route("/status/stream", status_stream),
            Route("/logs/stream", log_stream),
            Route("/logs/older", log_older),
            Route("/logs/around", log_around),
            Mount("/static", Assets(directory=STATIC), name="static"),
            *served,
        ],
        middleware=[Middleware(Secured, headers=security(frontend))],
    )
    app.state.parts = parts
    return app
