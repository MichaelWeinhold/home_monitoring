from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from giveaway_agent.auth import (
    Authenticator,
    AuthError,
    NotLoggedInError,
    Token,
    TokenStore,
)

CLIENT = "704db532-ecda-4dc7-a8ea-b49efb225ef4"
START = datetime(2026, 11, 19, 9, 0, tzinfo=UTC)

Handler = Callable[[httpx.Request], httpx.Response]


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def form(request: httpx.Request) -> dict[str, str]:
    return {key: values[0] for key, values in parse_qs(request.content.decode()).items()}


def authenticator(handler: Handler, tmp_path: Path, clock: Clock) -> Authenticator:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    store = TokenStore(tmp_path / "giveaways" / "token.json")
    return Authenticator(client, CLIENT, store, now=clock, sleep=clock.sleep)


def granted(access: str = "access-1", refresh: str = "refresh-1") -> httpx.Response:
    body = {"access_token": access, "refresh_token": refresh, "expires_in": 3600}
    return httpx.Response(200, json=body)


def test_the_device_flow_polls_until_the_operator_signs_in(tmp_path: Path) -> None:
    clock = Clock()
    answers = iter(
        [
            httpx.Response(400, json={"error": "authorization_pending"}),
            httpx.Response(400, json={"error": "slow_down"}),
            granted(),
        ]
    )
    shown: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/devicecode"):
            assert form(request)["scope"] == "Mail.ReadWrite User.Read offline_access"
            body = {"device_code": "dc", "message": "go to aka.ms", "expires_in": 900}
            return httpx.Response(200, json=body)
        assert form(request)["device_code"] == "dc"
        return next(answers)

    auth = authenticator(handler, tmp_path, clock)
    auth.login(shown.append)

    assert shown == ["go to aka.ms"]
    assert clock.now == START + timedelta(seconds=5 + 5 + 10)
    assert auth.access_token() == "access-1"


def test_the_token_file_is_readable_by_its_owner_only(tmp_path: Path) -> None:
    store = TokenStore(tmp_path / "giveaways" / "token.json")
    store.save(Token(access_token="a", refresh_token="r", expires_at=START))

    assert store.path.stat().st_mode & 0o777 == 0o600
    assert store.load() == Token(access_token="a", refresh_token="r", expires_at=START)


def test_a_declined_sign_in_is_reported(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/devicecode"):
            body = {"device_code": "dc", "message": "m", "expires_in": 900}
            return httpx.Response(200, json=body)
        return httpx.Response(400, json={"error": "authorization_declined"})

    with pytest.raises(AuthError, match="authorization_declined"):
        authenticator(handler, tmp_path, Clock()).login(print)


def test_an_unused_code_expires(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/devicecode"):
            body = {"device_code": "dc", "message": "m", "expires_in": 12}
            return httpx.Response(200, json=body)
        return httpx.Response(400, json={"error": "authorization_pending"})

    with pytest.raises(AuthError, match="expired"):
        authenticator(handler, tmp_path, Clock()).login(print)


def test_no_token_file_means_not_signed_in(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("nothing is asked of the sign-in service")

    with pytest.raises(NotLoggedInError, match="giveaways login"):
        authenticator(handler, tmp_path, Clock()).access_token()


def test_an_expiring_token_is_refreshed_and_the_new_refresh_token_kept(tmp_path: Path) -> None:
    clock = Clock()
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(form(request))
        return granted("access-2", "refresh-2")

    auth = authenticator(handler, tmp_path, clock)
    store = TokenStore(tmp_path / "giveaways" / "token.json")
    store.save(Token(access_token="old", refresh_token="refresh-1", expires_at=START))

    assert auth.access_token() == "access-2"
    assert seen[0]["grant_type"] == "refresh_token"
    assert seen[0]["refresh_token"] == "refresh-1"
    loaded = store.load()
    assert loaded is not None
    assert loaded.refresh_token == "refresh-2"


def test_a_fresh_token_is_used_as_it_is(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("a fresh token needs no refresh")

    store = TokenStore(tmp_path / "giveaways" / "token.json")
    store.save(Token(access_token="a", refresh_token="r", expires_at=START + timedelta(hours=1)))

    assert authenticator(handler, tmp_path, Clock()).access_token() == "a"


def test_a_revoked_refresh_token_asks_for_a_new_sign_in(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "invalid_grant"})

    store = TokenStore(tmp_path / "giveaways" / "token.json")
    store.save(Token(access_token="a", refresh_token="r", expires_at=START))

    with pytest.raises(NotLoggedInError, match="lapsed"):
        authenticator(handler, tmp_path, Clock()).access_token()


def test_a_corrupt_token_file_names_no_secret(tmp_path: Path) -> None:
    store = TokenStore(tmp_path / "token.json")
    store.path.write_text('{"access_token": "leaked-secret"}', encoding="utf-8")

    with pytest.raises(AuthError) as raised:
        store.load()

    assert "leaked-secret" not in str(raised.value)


def test_a_network_drop_during_a_refresh_is_an_auth_error(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network is unreachable", request=request)

    store = TokenStore(tmp_path / "giveaways" / "token.json")
    store.save(Token(access_token="a", refresh_token="r", expires_at=START))

    with pytest.raises(AuthError, match="could not be reached") as raised:
        authenticator(handler, tmp_path, Clock()).access_token()

    assert not isinstance(raised.value, NotLoggedInError)
