from pathlib import Path

import pytest

from home_platform.boots import recorder
from home_platform.boots.ledger import LedgerError
from home_platform.journal import __main__ as cli
from home_platform.journal.archive import Boot
from home_platform.profile import Profile

ARCHIVED = Boot("0a80544c0000400080000000000000a1", Path("archived"))


def refused(*_: object) -> None:
    raise LedgerError("the ledger could not be read")


def test_a_ledger_that_cannot_be_written_leaves_the_archive_and_its_exit_code_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    archived: list[bool] = []
    monkeypatch.setattr(recorder, "shutdown", refused)
    monkeypatch.setattr(recorder, "archive", refused)

    def archive() -> Boot:
        archived.append(True)
        return ARCHIVED

    assert cli.down(Profile.PRODUCTION, archive) == 0
    assert archived == [True]


def test_the_shutdown_is_recorded_before_the_archive_and_marked_after_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    steps: list[str] = []
    monkeypatch.setattr(recorder, "shutdown", lambda _: steps.append("shutdown"))
    monkeypatch.setattr(recorder, "archive", lambda _, done: steps.append(f"archived={done}"))

    def archive() -> None:
        steps.append("archive")

    assert cli.down(Profile.PRODUCTION, archive) == 0
    assert steps == ["shutdown", "archive", "archived=False"]


def test_a_boot_write_that_fails_still_exits_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(recorder, "boot", refused)

    assert cli.up(Profile.PRODUCTION) == 0


def test_check_config_reports_the_ledger_and_its_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ledger = tmp_path / "boot-ledger.json"
    monkeypatch.setattr(cli, "path", lambda _: ledger)

    assert cli.check_config(Profile.DEVELOPMENT) == 0
    assert f"ledger      {ledger}, 0 boots" in capsys.readouterr().out


def test_check_config_names_a_ledger_it_could_not_read_and_still_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ledger = tmp_path / "boot-ledger.json"
    ledger.write_text("not json", encoding="utf-8")
    monkeypatch.setattr(cli, "path", lambda _: ledger)

    assert cli.check_config(Profile.DEVELOPMENT) == 0
    assert "boot-ledger.json, unknown — " in capsys.readouterr().out
