from collections.abc import AsyncIterator, Mapping
from datetime import datetime
from typing import Final, Literal

from pydantic import Field
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from home_platform.audit import Result
from home_platform.bus.contracts import ServiceState, SystemStatus
from home_platform.capabilities import CapabilityError
from home_platform.systemd import headline
from home_platform.ui.api.common import (
    REFRESH_SECONDS,
    Strict,
    accepted,
    answer,
    event,
    failed,
    parts,
    stream,
)
from home_platform.ui.control import AuditError
from home_platform.ui.identity import viewer
from home_platform.ui.parts import Parts
from home_platform.ui.units import Reading, Row, table

UNREGISTERED: Final = "that is not a registered unit"
SILENT: Final = "systemctl gave no reason"


class Service(Strict):
    name: str
    state: ServiceState
    detail: str
    at: datetime | None


class Secret(Strict):
    name: str
    store: str
    shared: bool
    required: bool


class UnitRow(Strict):
    name: str
    service: str | None
    bus: ServiceState | None
    credentials: list[Secret]
    verbs: list[str]
    reading: Reading
    attention: bool
    load: str | None
    active: str | None
    sub: str | None
    restarts: int | None
    uptime_seconds: float | None


class Status(Strict):
    services: list[Service]
    unreachable: str | None
    units: list[UnitRow]
    unread: str | None
    controls: bool


class UnitRequest(Strict):
    unit: str = Field(min_length=1, max_length=64)
    verb: Literal["start", "stop", "restart"]


class Done(Strict):
    unit: str
    verb: str
    result: Result
    state: str
    reason: str


def unit_row(row: Row) -> UnitRow:
    seen = row.observed
    return UnitRow(
        name=row.unit.name,
        service=row.unit.bus,
        bus=None if row.status is None else row.status.state,
        credentials=[
            Secret(
                name=credential.name,
                store=credential.store,
                shared=credential.shared,
                required=credential.required,
            )
            for credential in row.unit.credentials
        ],
        verbs=list(row.unit.verbs),
        reading=row.reading,
        attention=row.attention,
        load=None if seen is None else seen.load,
        active=None if seen is None else seen.active,
        sub=None if seen is None else seen.sub,
        restarts=None if seen is None else seen.restarts,
        uptime_seconds=None if seen is None or seen.uptime is None else seen.uptime.total_seconds(),
    )


async def reported(found: Parts, services: Mapping[str, SystemStatus], controls: bool) -> Status:
    rows, unread = await table(found.units, services)
    return Status(
        services=[
            Service(name=name, state=status.state, detail=status.detail, at=status.at)
            for name, status in services.items()
        ],
        unreachable=found.board.unreachable,
        units=[unit_row(row) for row in rows],
        unread=unread,
        controls=controls,
    )


async def status(request: Request) -> Response:
    found = parts(request)
    return answer(await reported(found, found.board.snapshot(), viewer(request) is not None))


async def status_stream(request: Request) -> Response:
    found = parts(request)
    controls = viewer(request) is not None

    async def events() -> AsyncIterator[str]:
        async for services in found.board.changes(REFRESH_SECONDS):
            current = await reported(found, services, controls)
            yield event("status", current.model_dump_json())

    return stream(events())


async def unit_control(request: Request) -> Response:
    found = await accepted(request, UnitRequest)
    if isinstance(found, Response):
        return found
    asked, asking = found
    unit = next((row for row in parts(request).units.registered if row.name == asked.unit), None)
    if unit is None:
        return failed(UNREGISTERED, 422)
    try:
        outcome = await parts(request).control.perform(
            asking.login, unit, asked.verb, asking.same_site
        )
    except AuditError as error:
        return failed(str(error), 500)
    except CapabilityError as error:
        return failed(str(error), 409)
    if outcome.result is Result.REFUSED:
        return failed(outcome.reason, 403)
    if outcome.result is Result.FAILED:
        said = headline(outcome.reason) or SILENT
        return failed(f"{asked.verb} {unit.name} failed: {said}", 502, acted=True)
    if not outcome.recorded:
        ran = f"{asked.verb} {unit.name} ran, but the audit could not record its outcome"
        return failed(ran, 500, acted=True)
    return answer(
        Done(
            unit=unit.name,
            verb=asked.verb,
            result=outcome.result,
            state=outcome.state,
            reason=outcome.reason,
        )
    )


ROUTES: Final = [
    Route("/api/status", status),
    Route("/api/status/stream", status_stream),
    Route("/api/units", unit_control, methods=["POST"]),
]
