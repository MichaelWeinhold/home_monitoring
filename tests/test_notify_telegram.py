import httpx
import pytest
from structlog.testing import capture_logs

from home_platform.notify.port import NotifyError
from home_platform.notify.settings import NotifierSettings
from home_platform.notify.telegram import TelegramSender, Unanswered

TOKEN = "123456:secret-token-value"


def settings(**overrides: object) -> NotifierSettings:
    values: dict[str, object] = {
        "bot_token": TOKEN,
        "chat_id": 4242,
        "retry_backoff_seconds": 0.001,
    }
    values.update(overrides)
    return NotifierSettings.model_validate(values)


def sender(handler: object, **overrides: object) -> TelegramSender:
    transport = httpx.MockTransport(handler)  # type: ignore[arg-type]
    return TelegramSender(settings(**overrides), httpx.AsyncClient(transport=transport))


async def test_the_message_goes_to_the_chat_the_notifier_owns() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    await sender(handler).send("<b>hello</b>")

    assert seen[0].url.path == f"/bot{TOKEN}/sendMessage"
    assert b"chat_id=4242" in seen[0].content
    assert b"parse_mode=HTML" in seen[0].content


async def test_a_rejected_message_is_not_retried() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(400, json={"description": "bad entity"})

    with pytest.raises(NotifyError, match="rejected"):
        await sender(handler).send("boom")

    assert len(attempts) == 1


async def test_a_server_error_is_retried_and_then_reported() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(502, text="bad gateway")

    with pytest.raises(NotifyError, match="unreachable after 3 attempts"):
        await sender(handler).send("boom")

    assert len(attempts) == 3


async def test_rate_limiting_is_retried() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) < 2:
            return httpx.Response(429, text="too many requests")
        return httpx.Response(200, json={"ok": True})

    await sender(handler).send("boom")

    assert len(attempts) == 2


async def test_a_transport_failure_is_retried() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) < 3:
            raise httpx.ConnectError("no route to host")
        return httpx.Response(200, json={"ok": True})

    await sender(handler).send("boom")

    assert len(attempts) == 3


async def test_a_retry_is_logged_as_a_warning() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) < 2:
            raise httpx.ConnectError("no route to host")
        return httpx.Response(200, json={"ok": True})

    with capture_logs() as logs:
        await sender(handler).send("boom")

    retries = [entry for entry in logs if entry["event"] == "retrying the Telegram send"]
    assert [entry["log_level"] for entry in retries] == ["warning"]


async def test_the_bot_token_never_appears_in_an_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="internal error")

    with pytest.raises(NotifyError) as raised:
        await sender(handler).send("boom")

    assert TOKEN not in str(raised.value)


async def test_the_notifier_is_ready_only_once_telegram_answers_get_me() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True, "result": {"id": 1}})

    assert await sender(handler).answered() is None
    assert seen[0].url.path == f"/bot{TOKEN}/getMe"


async def test_a_refused_or_unreachable_telegram_is_named_without_the_token() -> None:
    def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"ok": False})

    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"no route to {request.url}")

    assert await sender(refused).answered() == Unanswered("HTTP 401", lasting=True)
    assert await sender(unreachable).answered() == Unanswered("ConnectError", lasting=False)
