from dataclasses import dataclass
from datetime import date, timedelta

from giveaway_agent.tracker import Entry, Ledger, Status


@dataclass(frozen=True)
class Report:
    won: tuple[Entry, ...]
    lost: tuple[Entry, ...]
    lapsed: tuple[Entry, ...]
    to_confirm: tuple[Entry, ...]
    running: tuple[Entry, ...]


def ended(entry: Entry, today: date, grace: timedelta) -> bool:
    return entry.ends_on is not None and entry.ends_on + grace < today


def report(ledger: Ledger, today: date, grace_days: int) -> Report:
    grace = timedelta(days=grace_days)
    entries = sorted(
        ledger.entries.values(), key=lambda entry: (entry.ends_on or date.max, entry.key)
    )
    open_ = [entry for entry in entries if entry.status not in {Status.WON, Status.LOST}]
    return Report(
        won=tuple(entry for entry in entries if entry.status is Status.WON),
        lost=tuple(entry for entry in entries if entry.status is Status.LOST),
        lapsed=tuple(entry for entry in open_ if ended(entry, today, grace)),
        to_confirm=tuple(
            entry
            for entry in open_
            if entry.status is Status.PENDING_CONFIRMATION and not ended(entry, today, grace)
        ),
        running=tuple(
            entry
            for entry in open_
            if entry.status is Status.ENTERED and not ended(entry, today, grace)
        ),
    )


def line(entry: Entry) -> str:
    parts = [f"{entry.key}: {entry.sponsor} — {entry.prize}"]
    if entry.ends_on is not None:
        parts.append(f"ends {entry.ends_on.isoformat()}")
    if entry.deadline is not None:
        parts.append(f"act by {entry.deadline.isoformat()}")
    if entry.status is Status.WON and entry.first is Status.WON:
        parts.append("no entry on record — check it is genuine")
    return "  " + ", ".join(parts)


def lines(result: Report) -> list[str]:
    sections = (
        ("Won", result.won),
        ("Not won — told so", result.lost),
        ("Not won — ended without a result", result.lapsed),
        ("Waiting for your confirmation click", result.to_confirm),
        ("Entered, still running", result.running),
    )
    out: list[str] = []
    for title, entries in sections:
        out.append(f"{title} ({len(entries)})")
        out.extend(line(entry) for entry in entries)
    return out
