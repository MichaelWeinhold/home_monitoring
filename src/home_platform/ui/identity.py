import re
from collections.abc import Awaitable, Callable
from typing import Final

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response

HEADER: Final = "Tailscale-User-Login"
LOGIN: Final = re.compile(r"[^\s@]{1,64}@[^\s@]{1,190}")

type Endpoint = Callable[[Request], Awaitable[Response]]
type PrivilegedEndpoint = Callable[[Request, str], Awaitable[Response]]


def viewer(request: Request) -> str | None:
    values = request.headers.getlist(HEADER)
    if len(values) != 1 or LOGIN.fullmatch(values[0]) is None:
        return None
    return values[0]


def same_origin(request: Request) -> bool:
    return request.headers.get("sec-fetch-site", "same-origin") == "same-origin"


def privileged(endpoint: PrivilegedEndpoint) -> Endpoint:
    async def guarded(request: Request) -> Response:
        login = viewer(request)
        if login is None:
            raise HTTPException(status_code=404)
        if not same_origin(request):
            raise HTTPException(status_code=403)
        return await endpoint(request, login)

    return guarded
