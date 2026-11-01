from datetime import UTC, datetime, timedelta, timezone

import pytest

from home_platform.bus.contracts import Notification, Severity
from home_platform.notify.format import LIMIT, TRUNCATED, render

AT = datetime(2026, 9, 1, 6, 45, tzinfo=UTC)
SENDER = "metrics"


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
