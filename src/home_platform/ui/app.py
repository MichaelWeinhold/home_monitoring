from collections.abc import AsyncIterator
from datetime import datetime, time
from functools import cache
from hashlib import sha256
from pathlib import Path
from typing import Final
from urllib.parse import parse_qs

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

from home_platform.journal.markers import Marker
from home_platform.journal.records import Priority
from home_platform.logging import get_logger
from home_platform.notify.rules import RULES, Rules
from home_platform.sleep.schedule import WEEKDAYS, Change, Schedule, ScheduleError
from home_platform.ui.api import ROUTES
from home_platform.ui.api.common import event, stream
from home_platform.ui.forms import FormError
from home_platform.ui.frontend import Built, Frontend, Secured, security
from home_platform.ui.history import HEIGHT, SPANS, WIDTH, Series
from home_platform.ui.identity import oversized, privileged, viewer
from home_platform.ui.journal import Around
from home_platform.ui.monitor import LABELS, Gauge
from home_platform.ui.notifications import submitted as rules_submitted
from home_platform.ui.parts import Parts
from home_platform.ui.power import now, refusal
from home_platform.ui.power import submitted as window_submitted
from home_platform.ui.queries import query_data

PACKAGE: Final = Path(__file__).resolve().parent
STATIC: Final = PACKAGE / "static"
POWER: Final = "/settings/power"
NOTIFICATIONS: Final = "/settings/notifications"
PAGES: Final = (
    ("/", "Dashboard", "dashboard"),
    ("/logs", "Logs", "logs"),
    ("/boots", "Boots", "boots"),
    ("/monitor", "Monitor", "monitor"),
    (POWER, "Settings", "config"),
)
SECTIONS: Final = (
    (POWER, "Power"),
    (NOTIFICATIONS, "Notifications"),
)
DEFAULT_DAYS: Final = "7"
REFUSED: Final = 422
IMMUTABLE: Final = "public, max-age=31536000, immutable"

log: Final = get_logger("home_platform.ui")


def top(path: str) -> str:
    return "/" + path.split("/", 2)[1]


def current(path: str) -> str | None:
    return next((page for page, _, _ in PAGES if top(page) == top(path)), None)


def local(at: datetime) -> str:
    return at.astimezone().strftime("%Y-%m-%d %H:%M %Z")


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
templates.env.filters["local"] = local
templates.env.filters["stamp"] = stamp
templates.env.filters["hhmm"] = hhmm
templates.env.globals["pages"] = PAGES
templates.env.globals["asset"] = asset
templates.env.globals["priorities"] = tuple(Priority)
templates.env.globals["weekdays"] = WEEKDAYS
templates.env.globals["Change"] = Change
templates.env.globals["sections"] = SECTIONS
templates.env.globals["notify_rules"] = RULES
templates.env.globals["spark_width"] = WIDTH
templates.env.globals["spark_height"] = HEIGHT
templates.env.globals["spans"] = SPANS
templates.env.globals["series_labels"] = LABELS


def gauge_grid(gauges: list[Gauge]) -> str:
    return templates.get_template("gauges.html").render(gauges=gauges)


def build_app(parts: Parts, frontend: Frontend | None = None) -> Starlette:
    power, monitor, notifications = parts.power, parts.monitor, parts.notifications

    def page(
        request: Request, name: str, context: dict[str, object], status: int = 200
    ) -> Response:
        return templates.TemplateResponse(
            request,
            name,
            {"viewer": viewer(request), "current": current(request.url.path), **context},
            status_code=status,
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

    async def log_around(request: Request) -> Response:
        try:
            chosen = Around.model_validate(query_data(request)).window()
        except ValidationError:
            raise HTTPException(status_code=400) from None
        return RedirectResponse(f"/logs?{chosen.query()}", status_code=303)

    served = [] if frontend is None else [Mount("/", Built(directory=frontend.build, html=True))]
    app = Starlette(
        routes=[
            *ROUTES,
            Route("/monitor", monitor_view),
            Route("/monitor/stream", monitor_stream),
            Route("/monitor/{series}", monitor_range),
            Route(POWER, power_view),
            Route(POWER, privileged(power_set), methods=["POST"]),
            Route(NOTIFICATIONS, notifications_view),
            Route(NOTIFICATIONS, privileged(notifications_set), methods=["POST"]),
            Route("/logs/around", log_around),
            Mount("/static", Assets(directory=STATIC), name="static"),
            *served,
        ],
        middleware=[Middleware(Secured, headers=security(frontend))],
    )
    app.state.parts = parts
    return app
