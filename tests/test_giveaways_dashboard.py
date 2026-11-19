import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from giveaway_agent import __main__ as cli
from giveaway_agent.dashboard import render
from giveaway_agent.report import report
from giveaway_agent.tracker import Entry, Ledger, Status

AT = datetime(2026, 11, 19, 9, 0, tzinfo=UTC)
TODAY = date(2026, 11, 19)
CONFIG = """[giveaways]
client_id = "00000000-0000-0000-0000-000000000000"
mailbox = "giveaways@outlook.example"
"""


def entry(
    key: str,
    status: Status,
    sponsor: str = "Shop",
    ends_on: date | None = None,
    deadline: date | None = None,
) -> Entry:
    return Entry(
        key=key,
        sponsor=sponsor,
        prize="Fernseher",
        status=status,
        first=status,
        ends_on=ends_on,
        deadline=deadline,
        first_seen=AT,
        last_seen=AT,
    )


def page(*entries: Entry) -> str:
    ledger = Ledger(entries={item.key: item for item in entries})
    return render(report(ledger, TODAY, 14), TODAY)


def test_a_value_from_a_mail_is_escaped() -> None:
    html = page(entry("evil", Status.ENTERED, sponsor="<script>alert(1)</script>"))

    assert "<script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_confirmations_come_nearest_deadline_first_and_a_missed_one_says_so() -> None:
    html = page(
        entry("later", Status.PENDING_CONFIRMATION, sponsor="Später", deadline=date(2026, 12, 1)),
        entry("sooner", Status.PENDING_CONFIRMATION, sponsor="Bald", deadline=date(2026, 11, 20)),
        entry("missed", Status.PENDING_CONFIRMATION, sponsor="Vorbei", deadline=date(2026, 11, 2)),
    )

    assert html.index("Vorbei") < html.index("Bald") < html.index("Später")
    assert "Frist verpasst</span><span>Vorbei — Fernseher, war bis 02.11.2026" in html


def test_a_finished_giveaway_asks_for_its_newsletter_to_be_cancelled() -> None:
    html = page(
        entry("lost", Status.LOST, sponsor="Verloren"),
        entry("running", Status.ENTERED, sponsor="Offen"),
    )

    assert "Newsletter von Verloren, Giveaway vorbei" in html
    assert "Newsletter von Offen" not in html


def test_the_dashboard_command_writes_a_private_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "config.toml"
    config.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("HOME_PLATFORM_PROFILE", raising=False)
    monkeypatch.setattr(sys, "argv", ["giveaways", "--config", str(config), "dashboard"])
    monkeypatch.setattr(cli, "configure_logging", lambda *_: None)

    assert cli.main() == 0

    written = Path(capsys.readouterr().out.removeprefix("dashboard").strip())
    assert written.name == "dashboard.html"
    assert written.stat().st_mode & 0o777 == 0o600
    assert "<title>Giveaway-Stand</title>" in written.read_text(encoding="utf-8")
