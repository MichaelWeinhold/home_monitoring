from datetime import UTC, datetime
from pathlib import Path

import pytest

from home_platform.profile import Profile
from home_platform.updates.sent import FILENAME, SentError, SentMissingError, path, read

NOW = datetime(2026, 10, 10, 6, 40, tzinfo=UTC)


def test_the_record_lives_in_the_units_own_state_directory() -> None:
    assert path(Profile.PRODUCTION) == Path("/var/lib/platform-updates") / FILENAME


def test_a_missing_record_is_told_apart(tmp_path: Path) -> None:
    with pytest.raises(SentMissingError):
        read(tmp_path / FILENAME, NOW)


def test_a_refused_record_names_the_field_and_not_its_content(tmp_path: Path) -> None:
    file = tmp_path / FILENAME
    file.write_text('{"reasons": ["a reboot is pending"], "note": "kept-out"}', encoding="utf-8")

    with pytest.raises(SentError) as raised:
        read(file, NOW)

    message = str(raised.value)
    assert "at" in message
    assert "note" in message
    assert "kept-out" not in message
    assert "a reboot is pending" not in message
