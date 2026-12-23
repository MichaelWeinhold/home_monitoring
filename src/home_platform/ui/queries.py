from pydantic import ValidationError
from starlette.exceptions import HTTPException
from starlette.requests import Request

from home_platform.journal.records import JournalError, cursor
from home_platform.ui.journal import Filter


def query_data(request: Request, *own: str) -> dict[str, object]:
    params = request.query_params
    data: dict[str, object] = {}
    for key in dict.fromkeys(params.keys()):
        if key in own:
            continue
        values = params.getlist(key)
        if key != "unit" and len(values) > 1:
            raise HTTPException(status_code=400)
        data[key] = tuple(values) if key == "unit" else values[0]
    return data


def log_filter(request: Request, *own: str) -> Filter:
    try:
        return Filter.model_validate(query_data(request, *own))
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
