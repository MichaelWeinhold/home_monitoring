import os
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from home_platform.validation import complaints

AUTHORITY: Final = "https://login.microsoftonline.com/consumers/oauth2/v2.0"
SCOPES: Final = ("Mail.ReadWrite", "User.Read", "offline_access")
DEVICE_GRANT: Final = "urn:ietf:params:oauth:grant-type:device_code"
EARLY: Final = timedelta(minutes=5)
SLOWER: Final = 5


class AuthError(RuntimeError):
    pass


class NotLoggedInError(AuthError):
    pass


class Reply(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class DeviceCode(Reply):
    device_code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    expires_in: int = Field(gt=0)
    interval: int = Field(default=5, gt=0)


class Granted(Reply):
    access_token: str = Field(min_length=1)
    refresh_token: str = Field(min_length=1)
    expires_in: int = Field(gt=0)


class Refused(Reply):
    error: str = Field(min_length=1)


class Token(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    access_token: str
    refresh_token: str
    expires_at: datetime


class TokenStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> Token | None:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        try:
            return Token.model_validate_json(text)
        except ValidationError as error:
            raise AuthError(f"{self.path} is not a token file: {complaints(error)}") from None

    def save(self, token: Token) -> None:
        private(self.path, token.model_dump_json())

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)


def private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_name(path.name + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    temporary.replace(path)


def utcnow() -> datetime:
    return datetime.now(UTC)


def parsed[T: Reply](response: httpx.Response, model: type[T]) -> T:
    try:
        payload: object = response.json()
    except ValueError:
        raise AuthError(
            f"the sign-in service answered {response.status_code} without JSON"
        ) from None
    try:
        return model.model_validate(payload)
    except ValidationError as error:
        raise AuthError(f"the sign-in service answered unexpectedly: {complaints(error)}") from None


class Authenticator:
    def __init__(
        self,
        client: httpx.Client,
        client_id: str,
        store: TokenStore,
        now: Callable[[], datetime] = utcnow,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._client_id = client_id
        self._store = store
        self._now = now
        self._sleep = sleep

    def login(self, show: Callable[[str], None]) -> None:
        started = self._post(
            f"{AUTHORITY}/devicecode",
            data={"client_id": self._client_id, "scope": " ".join(SCOPES)},
        )
        if started.status_code != httpx.codes.OK:
            raise AuthError(f"the sign-in could not start: {parsed(started, Refused).error}")
        code = parsed(started, DeviceCode)
        show(code.message)
        deadline = self._now() + timedelta(seconds=code.expires_in)
        interval = code.interval
        while self._now() < deadline:
            self._sleep(interval)
            answer = self._post(
                f"{AUTHORITY}/token",
                data={
                    "grant_type": DEVICE_GRANT,
                    "client_id": self._client_id,
                    "device_code": code.device_code,
                },
            )
            if answer.status_code == httpx.codes.OK:
                self._keep(parsed(answer, Granted))
                return
            error = parsed(answer, Refused).error
            if error == "authorization_pending":
                continue
            if error == "slow_down":
                interval += SLOWER
                continue
            raise AuthError(f"the sign-in failed: {error}")
        raise AuthError("the sign-in code expired before it was used")

    def logout(self) -> None:
        self._store.clear()

    def access_token(self) -> str:
        token = self._store.load()
        if token is None:
            raise NotLoggedInError("not signed in — run: uv run giveaways login")
        if token.expires_at - EARLY > self._now():
            return token.access_token
        answer = self._post(
            f"{AUTHORITY}/token",
            data={
                "grant_type": "refresh_token",
                "client_id": self._client_id,
                "refresh_token": token.refresh_token,
                "scope": " ".join(SCOPES),
            },
        )
        if answer.status_code != httpx.codes.OK:
            error = parsed(answer, Refused).error
            if error in {"invalid_grant", "interaction_required"}:
                raise NotLoggedInError(
                    f"the sign-in lapsed ({error}) — run: uv run giveaways login"
                )
            raise AuthError(f"the token could not be refreshed: {error}")
        return self._keep(parsed(answer, Granted)).access_token

    def _post(self, url: str, data: dict[str, str]) -> httpx.Response:
        try:
            return self._client.post(url, data=data)
        except httpx.TransportError as error:
            raise AuthError(
                f"the sign-in service could not be reached: {type(error).__name__}: {error}"
            ) from None

    def _keep(self, granted: Granted) -> Token:
        token = Token(
            access_token=granted.access_token,
            refresh_token=granted.refresh_token,
            expires_at=self._now() + timedelta(seconds=granted.expires_in),
        )
        self._store.save(token)
        return token
