import sqlite3
from pathlib import Path

import pytest

from home_platform.audit import FILENAME, NOBODY, Audit, Result, path
from home_platform.profile import Profile, layout
from home_platform.registry import UI_UNIT


def audit(tmp_path: Path) -> Audit:
    return Audit(tmp_path / FILENAME)


def test_a_request_is_on_record_before_it_has_an_outcome(tmp_path: Path) -> None:
    log = audit(tmp_path)

    log.request("michi@example.com", "briefing-agent.service", "stop")
    [record] = log.recent()

    assert (record.login, record.unit, record.verb) == (
        "michi@example.com",
        "briefing-agent.service",
        "stop",
    )
    assert record.result is None
    assert record.status is None


def test_an_outcome_completes_its_request_with_the_status_and_the_state(tmp_path: Path) -> None:
    log = audit(tmp_path)

    entry = log.request("michi@example.com", "briefing-agent.service", "stop")
    log.outcome(entry, Result.DONE, 0, "inactive")
    [record] = log.recent()

    assert (record.result, record.status, record.state) == (Result.DONE, 0, "inactive")


def test_a_request_with_no_login_is_recorded_as_none(tmp_path: Path) -> None:
    log = audit(tmp_path)

    log.request(None, "mosquitto.service", "stop")

    assert log.recent()[0].login == NOBODY


def test_the_newest_request_comes_first(tmp_path: Path) -> None:
    log = audit(tmp_path)
    for verb in ("start", "stop", "restart"):
        log.request("michi@example.com", "briefing-agent.service", verb)

    assert [record.verb for record in log.recent(2)] == ["restart", "stop"]


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE requests SET login = 'someone-else'",
        "DELETE FROM requests",
        "UPDATE outcomes SET result = 'done'",
        "DELETE FROM outcomes",
    ],
)
def test_the_audit_refuses_to_be_rewritten(tmp_path: Path, statement: str) -> None:
    log = audit(tmp_path)
    entry = log.request("michi@example.com", "briefing-agent.service", "stop")
    log.outcome(entry, Result.REFUSED, None, "")

    with sqlite3.connect(tmp_path / FILENAME) as connection, pytest.raises(sqlite3.DatabaseError):
        connection.execute(statement)


def test_a_request_gets_one_outcome_and_never_a_second(tmp_path: Path) -> None:
    log = audit(tmp_path)
    entry = log.request("michi@example.com", "briefing-agent.service", "stop")
    log.outcome(entry, Result.DONE, 0, "inactive")

    with pytest.raises(sqlite3.IntegrityError):
        log.outcome(entry, Result.FAILED, 1, "failed")


def test_the_audit_lives_in_the_profile_s_state_directory() -> None:
    assert path(Profile.PRODUCTION) == layout(Profile.PRODUCTION).state(UI_UNIT) / FILENAME
