from collections.abc import AsyncIterator
from typing import Final

from pydantic import BaseModel, ConfigDict, ValidationError
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse

from home_platform.ui.forms import LIMIT
from home_platform.ui.identity import Caller, caller, oversized
from home_platform.ui.parts import Parts
from home_platform.validation import complaints

JSON: Final = "application/json"
RETRY_MILLISECONDS: Final = 500
REFRESH_SECONDS: Final = 30.0
NO_STORE: Final = {"Cache-Control": "no-store"}
TOO_LARGE: Final = "the request is larger than this API accepts"
NOT_JSON: Final = "the request did not arrive as JSON"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Failure(Strict):
    reason: str
    acted: bool


def parts(request: Request) -> Parts:
    found: object = request.app.state.parts
    if not isinstance(found, Parts):
        raise TypeError("the application carries no platform parts")
    return found


def answer(payload: BaseModel, status: int = 200) -> Response:
    return Response(
        payload.model_dump_json(), status_code=status, media_type=JSON, headers=NO_STORE
    )


def failed(reason: str, status: int, acted: bool = False) -> Response:
    return answer(Failure(reason=reason, acted=acted), status)


def event(name: str, data: str, identifier: str | None = None) -> str:
    lines = "".join(f"data: {line}\n" for line in data.splitlines())
    prefix = f"id: {identifier}\n" if identifier is not None else ""
    return f"{prefix}event: {name}\n{lines}\n"


def stream(events: AsyncIterator[str]) -> Response:
    async def framed() -> AsyncIterator[str]:
        yield f"retry: {RETRY_MILLISECONDS}\n\n"
        async for each in events:
            yield each

    return StreamingResponse(framed(), media_type="text/event-stream", headers=NO_STORE)


async def accepted[B: BaseModel](request: Request, model: type[B]) -> tuple[B, Caller] | Response:
    if oversized(request):
        return failed(TOO_LARGE, 413)
    if request.headers.get("content-type", "").partition(";")[0].strip() != JSON:
        return failed(NOT_JSON, 415)
    body = await request.body()
    if len(body) > LIMIT:
        return failed(TOO_LARGE, 413)
    try:
        submitted = model.model_validate_json(body)
    except ValidationError as error:
        return failed(complaints(error), 422)
    return submitted, caller(request)


async def guarded[B: BaseModel](request: Request, model: type[B]) -> tuple[B, str] | Response:
    found = await accepted(request, model)
    if isinstance(found, Response):
        return found
    submitted, asking = found
    if asking.login is None or asking.refusal is not None:
        return failed(asking.refusal or "", 403)
    return submitted, asking.login
