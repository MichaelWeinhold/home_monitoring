from datetime import datetime, time
from typing import Final

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from home_platform.journal.markers import Marker
from home_platform.logging import get_logger
from home_platform.notify.rules import RULES, Rule, Rules
from home_platform.sleep.schedule import Change, Schedule, ScheduleError
from home_platform.ui.api.common import Strict, answer, failed, guarded, parts
from home_platform.ui.identity import viewer
from home_platform.ui.power import Power, now, refusal

UNSAVED: Final = "the settings could not be saved, so nothing changed: {}"

log: Final = get_logger("home_platform.ui")


class Next(Strict):
    change: Change
    at: datetime


class Sleep(Strict):
    schedule: Schedule
    next: Next | None
    awake_at: tuple[time, ...] | None
    unreadable: str | None
    controls: bool


class Choice(Strict):
    rule: Rule
    label: str


class Notifying(Strict):
    rules: Rules
    choices: list[Choice]
    controls: bool


def notifying(rules: Rules, controls: bool) -> Notifying:
    choices = [Choice(rule=rule, label=rule.label) for rule in RULES]
    return Notifying(rules=rules, choices=choices, controls=controls)


def sleep(power: Power, schedule: Schedule, controls: bool) -> Sleep:
    awake: tuple[time, ...] | None = None
    unreadable: str | None = None
    try:
        awake = power.awake()
    except ScheduleError as error:
        unreadable = str(error)
    coming = schedule.next_transition(now())
    return Sleep(
        schedule=schedule,
        next=None if coming is None else Next(change=coming.change, at=coming.at),
        awake_at=awake,
        unreadable=unreadable,
        controls=controls,
    )


async def power_view(request: Request) -> Response:
    power = parts(request).power
    return answer(sleep(power, power.current(), viewer(request) is not None))


async def power_set(request: Request) -> Response:
    found = await guarded(request, Schedule)
    if isinstance(found, Response):
        return found
    schedule, login = found
    power = parts(request).power
    try:
        complaint = refusal(schedule, power.awake())
    except ScheduleError as error:
        return failed(str(error), 422)
    if complaint is not None:
        return failed(complaint, 422)
    try:
        power.store(schedule)
    except OSError as error:
        return failed(UNSAVED.format(error), 500)
    log.info(Marker.SLEEP_SCHEDULE_SAVED, login=login, schedule=schedule.model_dump(mode="json"))
    return answer(sleep(power, schedule, controls=True))


async def notifications_view(request: Request) -> Response:
    return answer(notifying(parts(request).notifications.current(), viewer(request) is not None))


async def notifications_set(request: Request) -> Response:
    found = await guarded(request, Rules)
    if isinstance(found, Response):
        return found
    rules, login = found
    try:
        parts(request).notifications.store(rules)
    except OSError as error:
        return failed(UNSAVED.format(error), 500)
    log.info(Marker.NOTIFICATION_RULES_SAVED, login=login, rules=rules.model_dump(mode="json"))
    return answer(notifying(rules, controls=True))


ROUTES: Final = [
    Route("/api/settings/power", power_view),
    Route("/api/settings/power", power_set, methods=["POST"]),
    Route("/api/settings/notifications", notifications_view),
    Route("/api/settings/notifications", notifications_set, methods=["POST"]),
]
