from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from home_platform.notify import format as plain
from home_platform.notify.format import raised

AT = datetime(2026, 9, 1, 6, 45, tzinfo=UTC)


def elsewhere(at: datetime) -> datetime:
    offset = at.astimezone().utcoffset() or timedelta()
    return at.astimezone(timezone(offset + timedelta(hours=3)))


def test_the_raised_time_is_local_whatever_zone_it_arrives_in() -> None:
    at = elsewhere(AT)

    assert raised(at, AT) == f"{at.astimezone():%H:%M}"


def test_an_alert_delivered_on_a_later_day_names_the_day_it_was_raised() -> None:
    assert raised(AT, AT + timedelta(days=1)) == f"{AT.astimezone():%Y-%m-%d %H:%M}"


def test_an_alert_delivered_later_the_same_day_names_only_the_time() -> None:
    delivered = AT.astimezone().replace(hour=23, minute=59)

    assert raised(AT, delivered) == f"{AT.astimezone():%H:%M}"


def test_the_shared_helpers_hold_no_channel_markup() -> None:
    source = Path(plain.__file__).read_text()

    assert "<" not in source
    assert "html" not in source
