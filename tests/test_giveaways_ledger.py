import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from giveaway_agent.__main__ import target
from giveaway_agent.plan import Category, Decision, GiveawayRef, PlanError, plan
from giveaway_agent.report import lines, report
from giveaway_agent.tracker import Status, Tracker, TrackerError

AT = datetime(2026, 11, 19, 9, 0, tzinfo=UTC)


def ref(key: str = "shop-tv", ends_on: date | None = None) -> GiveawayRef:
    return GiveawayRef(key=key, sponsor="Shop", prize="Fernseher", ends_on=ends_on)


def decision(identifier: str, category: Category, giveaway: GiveawayRef | None) -> Decision:
    return Decision(
        id=identifier,
        subject="Betreff",
        sender="news@shop.example",
        category=category,
        summary="kurz",
        giveaway=giveaway,
    )


def written(tmp_path: Path, decisions: list[dict[str, object]]) -> Path:
    path = tmp_path / "plan.json"
    path.write_text(json.dumps({"decisions": decisions}), encoding="utf-8")
    return path


def raw(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "AAMk-1",
        "subject": "Du hast gewonnen",
        "sender": "win@shop.example",
        "category": "won",
        "summary": "Gewinnbenachrichtigung",
        "giveaway": {"key": "shop-tv", "sponsor": "Shop", "prize": "TV", "deadline": "2026-12-01"},
    }
    values.update(overrides)
    return values


def test_a_plan_is_read_with_its_dates(tmp_path: Path) -> None:
    decided = plan(written(tmp_path, [raw()]))

    assert decided.decisions[0].giveaway is not None
    assert decided.decisions[0].giveaway.deadline == date(2026, 12, 1)


def test_an_unexpected_field_fails_the_plan(tmp_path: Path) -> None:
    with pytest.raises(PlanError, match="Extra inputs"):
        plan(written(tmp_path, [raw(recipient="someone@example.com")]))


def test_a_tracked_category_without_a_giveaway_fails_without_echoing_the_mail(
    tmp_path: Path,
) -> None:
    with pytest.raises(PlanError) as raised:
        plan(written(tmp_path, [raw(giveaway=None, summary="secret-body-text")]))

    assert "names no giveaway" in str(raised.value)
    assert "secret-body-text" not in str(raised.value)


def test_marketing_names_no_giveaway(tmp_path: Path) -> None:
    with pytest.raises(PlanError, match="names a giveaway"):
        plan(written(tmp_path, [raw(category="marketing")]))


def test_a_message_decided_twice_fails_the_plan(tmp_path: Path) -> None:
    with pytest.raises(PlanError, match="more than once"):
        plan(written(tmp_path, [raw(), raw()]))


def test_each_category_has_its_folder() -> None:
    assert target(Category.MARKETING, "Giveaways") == "deleteditems"
    assert target(Category.SCAM, "Giveaways") == "deleteditems"
    assert target(Category.CONFIRM_ENTRY, "Giveaways") == "deleteditems"
    assert target(Category.ENTERED, "Giveaways") == "Giveaways/Teilgenommen"
    assert target(Category.WON, "Home/Giveaways") == "Home/Giveaways/Gewonnen"
    assert target(Category.OTHER, "Giveaways") == "Giveaways/Sonstiges"


@pytest.mark.parametrize("category", list(Category))
def test_no_category_leaves_a_mail_in_the_inbox_or_junk(category: Category) -> None:
    assert target(category, "Giveaways") not in {"inbox", "junkemail"}


def test_a_status_only_moves_forward_and_a_win_outranks_a_loss(tmp_path: Path) -> None:
    tracker = Tracker(tmp_path)
    tracker.record(decision("1", Category.ENTERED, ref()), AT)
    tracker.record(decision("2", Category.WON, ref()), AT)
    tracker.record(decision("3", Category.LOST, ref()), AT)
    tracker.record(decision("4", Category.CONFIRM_ENTRY, ref()), AT)

    entry = Tracker(tmp_path).ledger.entries["shop-tv"]
    assert entry.status is Status.WON
    assert entry.messages == ("1", "2", "3", "4")


def test_a_confirmation_mail_counts_as_entered(tmp_path: Path) -> None:
    tracker = Tracker(tmp_path)
    tracker.record(decision("1", Category.CONFIRM_ENTRY, ref("click", date(2026, 12, 24))), AT)

    result = report(Tracker(tmp_path).ledger, date(2026, 11, 19), grace_days=14)

    assert [entry.key for entry in result.running] == ["click"]
    assert result.running[0].first is Status.ENTERED


def test_every_recorded_message_is_seen_even_when_it_stays(tmp_path: Path) -> None:
    tracker = Tracker(tmp_path)
    tracker.record(decision("other-1", Category.OTHER, None), AT)

    assert Tracker(tmp_path).seen("other-1")
    assert Tracker(tmp_path).ledger.entries == {}
    assert (tmp_path / "entries.json").stat().st_mode & 0o777 == 0o600


def test_a_corrupt_ledger_is_refused(tmp_path: Path) -> None:
    (tmp_path / "entries.json").write_text('{"entries": 3}', encoding="utf-8")

    with pytest.raises(TrackerError):
        Tracker(tmp_path)


def test_an_entry_past_its_end_and_grace_counts_as_not_won(tmp_path: Path) -> None:
    tracker = Tracker(tmp_path)
    tracker.record(decision("1", Category.ENTERED, ref("old", date(2026, 10, 1))), AT)
    tracker.record(decision("2", Category.ENTERED, ref("recent", date(2026, 11, 10))), AT)
    tracker.record(decision("4", Category.WON, ref("tv")), AT)
    tracker.record(decision("5", Category.LOST, ref("car")), AT)

    result = report(tracker.ledger, date(2026, 11, 19), grace_days=14)

    assert [entry.key for entry in result.lapsed] == ["old"]
    assert [entry.key for entry in result.running] == ["recent"]
    assert [entry.key for entry in result.won] == ["tv"]
    assert [entry.key for entry in result.lost] == ["car"]
    assert lines(result)[0] == "Won (1)"


def test_a_win_without_an_entry_on_record_is_flagged(tmp_path: Path) -> None:
    tracker = Tracker(tmp_path)
    tracker.record(decision("1", Category.WON, ref("surprise")), AT)
    tracker.record(decision("2", Category.ENTERED, ref("known")), AT)
    tracker.record(decision("3", Category.WON, ref("known")), AT)

    shown = lines(report(tracker.ledger, date(2026, 11, 19), grace_days=14))

    flagged = [row for row in shown if "check it is genuine" in row]
    assert flagged == ["  surprise: Shop — Fernseher, no entry on record — check it is genuine"]
