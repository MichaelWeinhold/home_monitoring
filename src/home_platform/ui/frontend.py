from base64 import b64encode
from dataclasses import dataclass
from hashlib import sha256
from html.parser import HTMLParser
from http import HTTPStatus
from pathlib import Path
from typing import Final

from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from home_platform.logging import get_logger

INDEX: Final = "index.html"
PAGE: Final = ".html"
IMMUTABLE: Final = "_app/immutable/"
FOREVER: Final = "public, max-age=31536000, immutable"
DEFAULT: Final = "default-src 'self'"
FRAMES: Final = "frame-ancestors 'none'"

log: Final = get_logger("home_platform.ui")


class Inline(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.scripts: list[str] = []
        self._open: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script" and not any(name == "src" for name, _ in attrs):
            self._open = []

    def handle_data(self, data: str) -> None:
        if self._open is not None:
            self._open.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._open is not None:
            self.scripts.append("".join(self._open))
            self._open = None


def digest(script: str) -> str:
    return f"sha256-{b64encode(sha256(script.encode('utf-8')).digest()).decode('ascii')}"


def hashes(page: str) -> tuple[str, ...]:
    parser = Inline()
    parser.feed(page)
    parser.close()
    return tuple(digest(script) for script in parser.scripts)


def pages(build: Path) -> list[Path]:
    return sorted(path for path in build.rglob(f"*{PAGE}") if path.is_file())


@dataclass(frozen=True, slots=True)
class Frontend:
    build: Path
    scripts: tuple[str, ...]

    @classmethod
    def read(cls, build: Path) -> "Frontend | None":
        try:
            read = [page.read_text(encoding="utf-8") for page in pages(build)]
        except OSError as error:
            log.warning("the frontend build is unreadable", build=str(build), error=str(error))
            return None
        if not (build / INDEX).is_file():
            log.warning("the frontend build is absent", build=str(build))
            return None
        found = [script for page in read for script in hashes(page)]
        return cls(build, tuple(dict.fromkeys(found)))


def policy(frontend: Frontend | None) -> str:
    if frontend is None or not frontend.scripts:
        return f"{DEFAULT}; {FRAMES}"
    sources = " ".join(f"'{script}'" for script in frontend.scripts)
    return f"{DEFAULT}; script-src 'self' {sources}; {FRAMES}"


def security(frontend: Frontend | None) -> dict[str, str]:
    return {
        "Content-Security-Policy": policy(frontend),
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
    }


class Secured:
    def __init__(self, app: ASGIApp, headers: dict[str, str]) -> None:
        self.app = app
        self.headers = headers

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def sending(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in self.headers.items():
                    headers[name] = value
            await send(message)

        await self.app(scope, receive, sending)


class Built(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != HTTPStatus.NOT_FOUND or not path or Path(path).suffix:
                raise
            response = await super().get_response(f"{path}{PAGE}", scope)
        lasting = path.startswith(IMMUTABLE) and response.status_code == HTTPStatus.OK
        response.headers["Cache-Control"] = FOREVER if lasting else "no-cache"
        return response
