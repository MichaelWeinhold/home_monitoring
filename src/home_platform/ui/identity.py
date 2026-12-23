import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Final

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response

from home_platform.ui.forms import LIMIT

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


def oversized(request: Request) -> bool:
    length = request.headers.get("content-length", "")
    return length.isdigit() and int(length) > LIMIT


@dataclass(frozen=True, slots=True)
class Caller:
    login: str | None
    same_site: bool

    @property
    def refusal(self) -> str | None:
        if self.login is None:
            return "no identity came with the request"
        if not self.same_site:
            return "the request came from another site"
        return None


def caller(request: Request) -> Caller:
    return Caller(viewer(request), same_origin(request))


def privileged(endpoint: PrivilegedEndpoint) -> Endpoint:
    async def guarded(request: Request) -> Response:
        asking = caller(request)
        if asking.login is None:
            raise HTTPException(status_code=404)
        if asking.refusal is not None:
            raise HTTPException(status_code=403)
        return await endpoint(request, asking.login)

    return guarded
