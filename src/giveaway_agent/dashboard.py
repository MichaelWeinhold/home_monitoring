from datetime import date
from html import escape
from typing import Final

from giveaway_agent.report import Report
from giveaway_agent.tracker import Entry

STYLE: Final = """
:root {
  --bg: #f6f7f4; --panel: #ffffff; --fg: #1d2420; --muted: #5f6b64; --line: #dde2dc;
  --ok: #1f7a4d; --warn: #9a5b00; --bad: #b3261e;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #141816; --panel: #1c211e; --fg: #e6ebe7; --muted: #9aa69f; --line: #2d3530;
    --ok: #5cc28d; --warn: #e0a34a; --bad: #f08a80;
    color-scheme: dark;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--bg); color: var(--fg);
  font: 15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif;
}
main {
  max-width: 64rem; margin: 0 auto; padding: 2rem 1rem 3rem;
  display: flex; flex-direction: column; gap: 2rem;
}
h1 { font-size: 1.8rem; margin: 0; }
h2 { font-size: 1.1rem; margin: 0 0 0.5rem; }
.as-of { color: var(--muted); margin: 0.25rem 0 0; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(9rem, 1fr)); gap: 0.75rem; }
.tile {
  background: var(--panel); border: 1px solid var(--line); border-radius: 8px;
  padding: 1rem; display: flex; flex-direction: column; gap: 0.25rem;
}
.tile span { color: var(--muted); font-size: 0.85rem; }
.tile b { font-size: 2rem; line-height: 1; font-variant-numeric: tabular-nums; }
.ok b, .ok .tag { color: var(--ok); }
.warn b, .warn .tag { color: var(--warn); }
.bad .tag { color: var(--bad); }
ul { list-style: none; margin: 0; padding: 0; }
li { display: flex; gap: 0.75rem; padding: 0.5rem 0; border-bottom: 1px solid var(--line); }
li:last-child { border-bottom: 0; }
.tag { font-size: 0.8rem; font-weight: 600; min-width: 7.5rem; color: var(--muted); }
.scroll { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; }
th, td { text-align: left; padding: 0.4rem 0.6rem; border-bottom: 1px solid var(--line); }
th { color: var(--muted); font-size: 0.8rem; font-weight: 600; }
td.date { font-variant-numeric: tabular-nums; white-space: nowrap; }
.empty { color: var(--muted); margin: 0; }
"""


def day(value: date | None) -> str:
    return value.strftime("%d.%m.%Y") if value is not None else ""


def named(entry: Entry) -> str:
    return f"{escape(entry.sponsor)} — {escape(entry.prize)}"


def tile(label: str, count: int, tone: str) -> str:
    return f'<div class="tile {tone}"><span>{label}</span><b>{count}</b></div>'


def item(tag: str, tone: str, text: str) -> str:
    return f'<li class="{tone}"><span class="tag">{tag}</span><span>{text}</span></li>'


def todo(result: Report, today: date) -> list[str]:
    out: list[str] = []
    for entry in result.won:
        when = f", einfordern bis {day(entry.deadline)}" if entry.deadline else ""
        out.append(item("Gewinn", "ok", named(entry) + when))
    waiting = sorted(result.to_confirm, key=lambda entry: (entry.deadline or date.max, entry.key))
    for entry in waiting:
        if entry.deadline is not None and entry.deadline < today:
            late = f"{named(entry)}, war bis {day(entry.deadline)}"
            out.append(item("Frist verpasst", "bad", late))
        elif entry.deadline is not None:
            out.append(item("Bestätigen", "warn", f"{named(entry)}, bis {day(entry.deadline)}"))
        else:
            out.append(item("Bestätigen", "warn", f"{named(entry)}, keine Frist genannt"))
    for entry in (*result.won, *result.lost, *result.lapsed):
        out.append(item("Abmelden", "", f"Newsletter von {escape(entry.sponsor)}, Giveaway vorbei"))
    return out


def table(title: str, entries: tuple[Entry, ...]) -> str:
    if not entries:
        return f'<section><h2>{title} (0)</h2><p class="empty">Keine.</p></section>'
    rows = "".join(
        f"<tr><td>{escape(entry.sponsor)}</td><td>{escape(entry.prize)}</td>"
        f'<td class="date">{day(entry.ends_on)}</td>'
        f'<td class="date">{day(entry.deadline)}</td></tr>'
        for entry in entries
    )
    return (
        f'<section><h2>{title} ({len(entries)})</h2><div class="scroll"><table>'
        "<thead><tr><th>Sponsor</th><th>Preis</th><th>Ende</th><th>Frist</th></tr></thead>"
        f"<tbody>{rows}</tbody></table></div></section>"
    )


def render(result: Report, today: date) -> str:
    tasks = todo(result, today)
    listed = f"<ul>{''.join(tasks)}</ul>" if tasks else '<p class="empty">Nichts offen.</p>'
    tiles = "".join(
        (
            tile("Gewonnen", len(result.won), "ok"),
            tile("Bestätigen", len(result.to_confirm), "warn"),
            tile("Läuft", len(result.running), ""),
            tile("Nicht gewonnen", len(result.lost) + len(result.lapsed), ""),
        )
    )
    sections = "".join(
        (
            table("Gewonnen", result.won),
            table("Wartet auf Bestätigung", result.to_confirm),
            table("Läuft", result.running),
            table("Nicht gewonnen", result.lost),
            table("Beendet ohne Ergebnis", result.lapsed),
        )
    )
    return (
        '<!doctype html><html lang="de"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Giveaway-Stand</title><style>{STYLE}</style></head><body><main>"
        f'<header><h1>Giveaway-Stand</h1><p class="as-of">Stand {day(today)}</p></header>'
        f'<div class="tiles">{tiles}</div>'
        f"<section><h2>Jetzt tun</h2>{listed}</section>"
        f"{sections}</main></body></html>\n"
    )
