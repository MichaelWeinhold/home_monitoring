from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest
from structlog.testing import capture_logs

from home_platform.bus.contracts import Notification, Severity
from home_platform.config_file import ChannelName
from home_platform.notify.port import NotifyError
from home_platform.notify.settings import TelegramSettings
from home_platform.notify.telegram import LIMIT, TRUNCATED, TelegramChannel, render
from home_platform.readiness import Unanswered

TOKEN = "123456:secret-token-value"
AT = datetime(2026, 9, 1, 6, 45, tzinfo=UTC)
SENDER = "metrics"


def settings(**overrides: object) -> TelegramSettings:
    values: dict[str, object] = {
        "bot_token": TOKEN,
        "chat_id": 4242,
        "retry_backoff_seconds": 0.001,
    }
    values.update(overrides)
    return TelegramSettings.model_validate(values)


def sender(handler: object, **overrides: object) -> TelegramChannel:
    transport = httpx.MockTransport(handler)  # type: ignore[arg-type]
    return TelegramChannel(settings(**overrides), httpx.AsyncClient(transport=transport))


def elsewhere(at: datetime) -> datetime:
    offset = at.astimezone().utcoffset() or timedelta()
    return at.astimezone(timezone(offset + timedelta(hours=3)))


def alert(
    title: str = "readiness timed out",
    body: str = "",
    severity: Severity | None = None,
    at: datetime | None = None,
) -> Notification:
    return Notification(
        severity=severity or Severity.CRITICAL,
        title=title,
        body=body,
        at=at or AT,
    )


async def test_the_message_goes_to_the_chat_the_notifier_owns() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    await sender(handler).send(SENDER, alert(), AT)

    assert seen[0].url.path == f"/bot{TOKEN}/sendMessage"
    assert b"chat_id=4242" in seen[0].content
    assert b"parse_mode=HTML" in seen[0].content


async def test_a_rejected_message_is_not_retried() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(400, json={"description": "bad entity"})

    with pytest.raises(NotifyError, match="rejected"):
        await sender(handler).send(SENDER, alert(), AT)

    assert len(attempts) == 1


async def test_a_server_error_is_retried_and_then_reported() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(502, text="bad gateway")

    with pytest.raises(NotifyError, match="unreachable after 3 attempts"):
        await sender(handler).send(SENDER, alert(), AT)

    assert len(attempts) == 3


async def test_rate_limiting_is_retried() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) < 2:
            return httpx.Response(429, text="too many requests")
        return httpx.Response(200, json={"ok": True})

    await sender(handler).send(SENDER, alert(), AT)

    assert len(attempts) == 2


async def test_a_transport_failure_is_retried() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) < 3:
            raise httpx.ConnectError("no route to host")
        return httpx.Response(200, json={"ok": True})

    await sender(handler).send(SENDER, alert(), AT)

    assert len(attempts) == 3


async def test_a_retry_is_logged_as_a_warning() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) < 2:
            raise httpx.ConnectError("no route to host")
        return httpx.Response(200, json={"ok": True})

    with capture_logs() as logs:
        await sender(handler).send(SENDER, alert(), AT)

    retries = [entry for entry in logs if entry["event"] == "retrying the Telegram send"]
    assert [entry["log_level"] for entry in retries] == ["warning"]


async def test_the_bot_token_never_appears_in_an_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="internal error")

    with pytest.raises(NotifyError) as raised:
        await sender(handler).send(SENDER, alert(), AT)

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


def test_the_channel_is_named_telegram() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    assert sender(handler).name is ChannelName.TELEGRAM


async def test_the_channel_renders_the_alert_itself() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    await sender(handler).send(SENDER, alert(title="<b>spoofed</b>"), AT)

    assert b"%3Cb%3E%26lt%3Bb%26gt%3Bspoofed" in seen[0].content


def test_the_header_carries_service_and_time() -> None:
    assert render(SENDER, alert(), AT) == (
        f"🔴 <b>readiness timed out</b>\n<i>metrics · {AT.astimezone():%H:%M}</i>"
    )


@pytest.mark.parametrize(
    ("severity", "marker"),
    [(Severity.INFO, "🔵"), (Severity.WARNING, "🟠"), (Severity.CRITICAL, "🔴")],
)
def test_every_severity_has_its_own_marker(severity: Severity, marker: str) -> None:
    assert render(SENDER, alert(severity=severity), AT).startswith(marker)


def test_the_body_follows_the_header() -> None:
    rendered = render(SENDER, alert(body="the unit never signalled readiness"), AT)
    assert rendered.endswith("\n\nthe unit never signalled readiness")


def test_markup_in_the_payload_cannot_reach_telegram() -> None:
    rendered = render(SENDER, alert(title="<b>spoofed</b>", body="a < b && c > d"), AT)
    assert "<b>&lt;b&gt;spoofed&lt;/b&gt;</b>" in rendered
    assert "a &lt; b &amp;&amp; c &gt; d" in rendered


def test_a_body_that_grows_past_the_limit_when_escaped_is_truncated() -> None:
    rendered = render(SENDER, alert(body="<" * 3000), AT)
    assert len(rendered) <= LIMIT
    assert rendered.endswith(TRUNCATED)


def test_a_body_that_fits_is_left_alone() -> None:
    rendered = render(SENDER, alert(body="x" * 3000), AT)
    assert len(rendered) <= LIMIT
    assert TRUNCATED not in rendered


def test_truncation_never_cuts_an_escape_sequence_in_half() -> None:
    rendered = render(SENDER, alert(body="&" * 3000), AT)
    body = rendered.removesuffix(TRUNCATED).split("\n\n", 1)[1]
    assert len(rendered) <= LIMIT
    assert not body.endswith(("&", "&a", "&am", "&amp"))
    assert body.endswith("&amp;")


def test_the_header_time_is_local_whatever_zone_it_arrives_in() -> None:
    at = elsewhere(AT)

    rendered = render(SENDER, alert(at=at), AT)

    assert f"· {at.astimezone():%H:%M}</i>" in rendered
    assert f"· {at:%H:%M}</i>" not in rendered


def test_an_alert_delivered_on_a_later_day_names_the_day_it_was_raised() -> None:
    rendered = render(SENDER, alert(), AT + timedelta(days=1))

    assert f"<i>metrics · {AT.astimezone():%Y-%m-%d %H:%M}</i>" in rendered


def test_an_alert_delivered_later_the_same_day_names_only_the_time() -> None:
    delivered = AT.astimezone().replace(hour=23, minute=59)

    rendered = render(SENDER, alert(), delivered)

    assert f"<i>metrics · {AT.astimezone():%H:%M}</i>" in rendered
