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

    assert cli.down(Profile.PRODUCTION) == 0
    assert cli.archived(Profile.PRODUCTION, archive) == 0
    assert archived == [True]


def test_the_shutdown_command_records_the_shutdown_and_archives_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    steps: list[str] = []
    monkeypatch.setattr(recorder, "shutdown", lambda _: steps.append("shutdown"))
    monkeypatch.setattr(recorder, "archive", lambda _, done: steps.append(f"archived={done}"))

    assert cli.down(Profile.PRODUCTION) == 0
    assert steps == ["shutdown"]


@pytest.mark.parametrize(
    ("copied", "marked"), [(ARCHIVED, "archived=True"), (None, "archived=False")]
)
def test_the_run_command_marks_the_shutdown_after_the_copy(
    monkeypatch: pytest.MonkeyPatch, copied: Boot | None, marked: str
) -> None:
    steps: list[str] = []
    monkeypatch.setattr(recorder, "shutdown", lambda _: steps.append("shutdown"))
    monkeypatch.setattr(recorder, "archive", lambda _, done: steps.append(f"archived={done}"))

    def archive() -> Boot | None:
        steps.append("archive")
        return copied

    assert cli.archived(Profile.PRODUCTION, archive) == 0
    assert steps == ["archive", marked]


def test_the_cli_takes_a_shutdown_command() -> None:
    assert cli.build_parser().parse_args(["shutdown"]).command == "shutdown"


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
