import time
from collections.abc import Callable, Iterator, Mapping
from datetime import datetime
from typing import Final

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from home_platform.validation import complaints

GRAPH: Final = "https://graph.microsoft.com/v1.0"
PAGE: Final = 50
RETRIES: Final = 5
TRANSIENT: Final = frozenset({429, 503, 504})
WELL_KNOWN: Final = frozenset(
    {"inbox", "junkemail", "deleteditems", "archive", "drafts", "sentitems"}
)
MESSAGE_FIELDS: Final = "id,subject,from,receivedDateTime,body,internetMessageHeaders"
FOLDER_FIELDS: Final = "id,displayName,totalItemCount,unreadItemCount,childFolderCount"


class GraphError(RuntimeError):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(
            f"Microsoft Graph answered {status} {code}" if status else f"Microsoft Graph: {code}"
        )
        self.status = status


class Reply(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True, populate_by_name=True)


class Address(Reply):
    name: str = ""
    address: str = ""


class Sender(Reply):
    email: Address = Field(alias="emailAddress")


class Body(Reply):
    content: str = ""


class Header(Reply):
    name: str
    value: str


class Message(Reply):
    id: str = Field(min_length=1)
    subject: str | None = None
    sender: Sender | None = Field(default=None, alias="from")
    received: datetime = Field(alias="receivedDateTime")
    body: Body | None = None
    headers: tuple[Header, ...] = Field(default=(), alias="internetMessageHeaders")

    @property
    def unsubscribe(self) -> bool:
        return any(header.name.lower() == "list-unsubscribe" for header in self.headers)


class Folder(Reply):
    id: str = Field(min_length=1)
    name: str = Field(alias="displayName")
    total: int = Field(default=0, alias="totalItemCount")
    unread: int = Field(default=0, alias="unreadItemCount")
    children: int = Field(default=0, alias="childFolderCount")


class Me(Reply):
    name: str | None = Field(default=None, alias="displayName")
    mail: str | None = None
    principal: str | None = Field(default=None, alias="userPrincipalName")

    @property
    def address(self) -> str:
        return (self.mail or self.principal or "").lower()


class MessagePage(Reply):
    value: tuple[Message, ...] = ()
    next: str | None = Field(default=None, alias="@odata.nextLink")


class FolderPage(Reply):
    value: tuple[Folder, ...] = ()
    next: str | None = Field(default=None, alias="@odata.nextLink")


class Moved(Reply):
    id: str = Field(min_length=1)


def escaped(name: str) -> str:
    return name.replace("'", "''")


def waited(response: httpx.Response, attempt: int) -> float:
    stated = response.headers.get("Retry-After", "")
    return float(stated) if stated.isdigit() else float(2**attempt)


class Graph:
    def __init__(
        self,
        client: httpx.Client,
        token: Callable[[], str],
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._token = token
        self._sleep = sleep
        self._folders: dict[str, str] = {}

    def me(self) -> Me:
        return self._parsed(self._request("GET", "/me"), Me)

    def folders(self) -> list[tuple[str, Folder]]:
        found: list[tuple[str, Folder]] = []
        pending: list[tuple[str, str]] = [("", "/me/mailFolders")]
        while pending:
            prefix, url = pending.pop(0)
            for folder in self._folder_pages(url):
                path = f"{prefix}{folder.name}"
                found.append((path, folder))
                if folder.children:
                    pending.append((f"{path}/", f"/me/mailFolders/{folder.id}/childFolders"))
        return found

    def folder(self, path: str, create: bool) -> str | None:
        if path.lower() in WELL_KNOWN:
            return path.lower()
        if path in self._folders:
            return self._folders[path]
        parent: str | None = None
        for part in (piece for piece in path.split("/") if piece):
            base = f"/me/mailFolders/{parent}/childFolders" if parent else "/me/mailFolders"
            params = {"$filter": f"displayName eq '{escaped(part)}'", "$select": "id,displayName"}
            matches = self._parsed(self._request("GET", base, params=params), FolderPage).value
            if matches:
                parent = matches[0].id
            elif create:
                made = self._request("POST", base, json={"displayName": part})
                parent = self._parsed(made, Folder).id
            else:
                return None
        if parent is None:
            raise GraphError(400, f"the folder path {path!r} names no folder")
        self._folders[path] = parent
        return parent

    def messages(self, folder: str) -> Iterator[Message]:
        url: str | None = f"/me/mailFolders/{folder}/messages"
        params: Mapping[str, str] | None = {
            "$select": MESSAGE_FIELDS,
            "$orderby": "receivedDateTime asc",
            "$top": str(PAGE),
        }
        while url is not None:
            page = self._parsed(self._request("GET", url, params=params, text=True), MessagePage)
            yield from page.value
            url, params = page.next, None

    def move(self, message: str, destination: str) -> str:
        moved = self._request(
            "POST", f"/me/messages/{message}/move", json={"destinationId": destination}
        )
        return self._parsed(moved, Moved).id

    def _folder_pages(self, url: str) -> Iterator[Folder]:
        next_url: str | None = url
        params: Mapping[str, str] | None = {"$top": "100", "$select": FOLDER_FIELDS}
        while next_url is not None:
            page = self._parsed(self._request("GET", next_url, params=params), FolderPage)
            yield from page.value
            next_url, params = page.next, None

    def _request(
        self,
        method: str,
        url: str,
        params: Mapping[str, str] | None = None,
        json: Mapping[str, str] | None = None,
        text: bool = False,
    ) -> object:
        target = url if url.startswith("https://") else f"{GRAPH}{url}"
        if not target.startswith(f"{GRAPH}/"):
            raise GraphError(0, f"refused a link outside {GRAPH}")
        prefer = 'IdType="ImmutableId"'
        if text:
            prefer += ', outlook.body-content-type="text"'
        response = self._send(method, target, params, json, prefer)
        if response.status_code >= httpx.codes.BAD_REQUEST:
            raise GraphError(response.status_code, code_of(response))
        if not response.content:
            return {}
        try:
            payload: object = response.json()
        except ValueError:
            raise GraphError(response.status_code, "a body that is not JSON") from None
        return payload

    def _send(
        self,
        method: str,
        target: str,
        params: Mapping[str, str] | None,
        json: Mapping[str, str] | None,
        prefer: str,
    ) -> httpx.Response:
        for attempt in range(RETRIES):
            last = attempt == RETRIES - 1
            try:
                response = self._client.request(
                    method,
                    target,
                    params=params,
                    json=json,
                    headers={"Authorization": f"Bearer {self._token()}", "Prefer": prefer},
                )
            except httpx.TransportError as error:
                if last:
                    raise GraphError(
                        0, f"no answer after {RETRIES} attempts ({type(error).__name__}: {error})"
                    ) from None
                self._sleep(float(2**attempt))
                continue
            if response.status_code not in TRANSIENT or last:
                return response
            self._sleep(waited(response, attempt))
        raise GraphError(0, "no attempt was made")

    def _parsed[T: Reply](self, payload: object, model: type[T]) -> T:
        try:
            return model.model_validate(payload)
        except ValidationError as error:
            raise GraphError(200, f"an unexpected shape: {complaints(error)}") from None


def code_of(response: httpx.Response) -> str:
    try:
        payload: object = response.json()
    except ValueError:
        return "without a JSON body"
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            code = error.get("code")
            if isinstance(code, str):
                return code
    return "with an unrecognised error"
