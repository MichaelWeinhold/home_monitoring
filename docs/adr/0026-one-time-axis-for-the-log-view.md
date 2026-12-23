# 26. The journal already is the time axis, so correlation is a query over it and no new store is created

- **Status:** Proposed
- **Date:** 2026-12-23
- **Issue:** #447; D2, D3, D4, D6 and D7 under #841
- **Supersedes:** nothing. It answers ADR 0010 D7's *"the log view shows it in place among the
  unit's own lines"* for every other source too, and it takes ADR 0021 D5's and ADR 0022 D5's
  treatment of a gap as given rather than redefining it.

## Context

#447 asks for one time axis across the histories the platform keeps apart, so that a fault on
`/logs` can be read beside what was done to its unit and what the host looked like at that
moment. When it was filed there were three histories; there are now four:

| History | Where | Kept |
|---|---|---|
| journal records | journald, volatile, plus `layout(profile).journal` per archived boot | this boot and 14 archived boots (ADR 0011 D5) |
| unit actions | `platform-audit.db`, append-only, two tables `requests` and `outcomes` | forever |
| host readings | `metrics.db`, one row a minute, five readings | 90 days (ADR 0021 D3) |
| boots | `boot-ledger.json`, one resolved reason per boot | 64 rows (ADR 0022 D8) |

The bus is not a fifth: `SERVICE_STATUS` is retained, so the broker holds the current state of
each service and no history, and it holds that only until the host goes down.

### What the journal already holds, read from the code on 2026-10-27

The issue's first question is whether correlation is a query over what exists. Reading every
place an event of interest is produced answers most of it:

| Event | Already a journal line of a platform unit? |
|---|---|
| a unit starting, stopping, failing | **yes** — `journalctl -u` matches systemd's own messages *about* a unit as well as the unit's output (`journalctl(1)`, `-u`), and `Entry.unit` takes `UNIT` before `_SYSTEMD_UNIT`, so they render under the unit's name |
| a start, stop or restart from the UI | **yes** — `Controller.perform` logs `unit control` with login, unit, verb, result, status and state, and `unit control refused` with the login or `none` (ADR 0010 D7). `platform-ui` restarts itself with `--no-block`, so even that case returns and is logged |
| a service reporting `DEGRADED` on the bus | **yes** — every `announce(..., DEGRADED, ...)` is preceded by a `log.error` with the same cause in the same process (sentinel, updates) |
| a sentinel alert sent to Telegram | **yes** — the fault, boot, restart and timer alerts are each logged at `warning` with the notification's title, so a kernel `crit` line reaches `/logs` through the sentinel's line, bounded to the title |
| the card filling | **yes** — `the card is filling` from the forecast |
| a scheduled halt | **yes** — `halting until the window ends` from `pi-sleep` |
| a boot's reason | **yes** — `a boot was given its reason` from `journal-archive`, and the boot's row on `/boots` (ADR 0022 D6) |
| a boot boundary | **derivable** — every cursor carries `b=<boot id>`, and the cursor is already projected |
| a sleep schedule or notification rule saved on `/config` | **no** — `power_set` and `notifications_set` write their files and log nothing |
| a metric crossing anything | **no** — the series is samples, not events, and only the storage forecast judges one |
| the broker's last will for a service | **no** — `mosquitto` is not a shipped unit, so its lines are outside `UNITS`; the process death that fires the will is systemd's line above |

The audit row holds one thing its journal line does not: the instant the request was *made*,
before `systemctl` ran. The journal line is written after the outcome. A request that never
returns has a row and no line — the case ADR 0010 D7 built the audit for — and it is also the
case where systemd's own lines for the unit say what happened.

### What the log view can carry

ADR 0005 D2 capped the rendered list at 2000 rows because the cost of a batch scales with the
nodes appended, and measured four elements a row. A marker that is a **row** costs nothing the
cap does not already bound; a marker that is an **extra node** between rows both costs a node
and breaks `logview.js`'s count, which trims by `children.length`. ADR 0005 D3 projects five
fields on the Pi before they reach the wire, at 239 bytes a row, and `ui/journal.py` pages at
200 records with `--after-cursor`.

`journalctl` cannot filter on anything inside `MESSAGE` except by `--grep`. Every platform unit
writes structlog JSON, so `MESSAGE` is a JSON object with an `event` key; journald does not
index it, and nothing on the platform writes native journal fields.

### What part 8's walk found, 2026-12-23

→ #582, Stage 2 and running list 5, 20 and 21.

- **The readings strip sat between the filters and the table on every `/logs` load.** Most
  windows are longer than an hour, so most loads showed only its sentence linking to
  `/monitor`.
- **It made `logs()` read `metrics.db` synchronously** on every load.
- **The operator does not use it, and asked for it to go**, so that the table fills the
  page. Asked what should take its place, they answered "Nothing" on 2026-12-23.
- **`/monitor`'s range views span 7 and 90 days**, so a link from a window of an hour or
  less would not show that hour.

### Who reads the log view

ADR 0005 D7 makes a viewer without `Tailscale-User-Login` read-only, and `/logs` is served to
that viewer in full. ADR 0010 D7 chose to log each action with its login *so that the log view
shows it*, so a read-only viewer already sees who restarted what. `docs/SECURITY.md` bounds what
`/logs` exposes to the platform units by the `argv` the UI builds; the kernel, `sshd` and `sudo`
stay out.

## Decision

D1 answers question 1, D2 question 2, D3 question 3, D4 question 4, D5 question 5, D6
question 6 and D7 question 7.

### D1 — No new store; the journal is the axis, and two missing lines are added to it

Every event in *Context* that is not yet a journal line is either not an event (a metric sample)
or a line nobody wrote (a `/config` save). The second is fixed by writing the line, not by
building a store beside the journal that would have to be fed by every unit, written to the card
on its own schedule against ADR 0021 D4's wear budget, and pruned against the archive it would
duplicate.

- **`/config` saves are logged** by `platform-ui`: `sleep schedule saved` and `notification rules
  saved`, at `info`, with the login and the new value's summary. They are not audited:
  `platform-audit.db` records privileged `systemctl` calls whose outcome must outlive the journal
  (ADR 0010 D7), and the outcome of a save is the file itself.
- **The audit is not read for correlation.** Every row it holds within the archive's 14 boots
  has a journal line beside it; outside them there are no logs left to correlate with.
- **The bus is not read for correlation.** A retained topic is a present tense.

Correlation is therefore one `journalctl` read over the files `sources()` already lists, with the
cursor still the paging key and the SSE event id (ADR 0005 D4).

### D2 — A marker is a journal row with a kind, declared where it is emitted

A row is a **marker** when it records something done to a unit or the host, or something sent
off the Pi. Four kinds, and every other row is a plain line:

| Kind | Rows |
|---|---|
| `lifecycle` | systemd's own lines about a platform unit: `UNIT` set and different from `_SYSTEMD_UNIT` |
| `action` | `unit control`, `unit control refused`, and D1's two `/config` saves |
| `alert` | the sentinel's `the journal reported a fault`, `the previous boot did not end in a shutdown`, `a unit restarted on its own` and `a timer is not firing`, and `the card is filling` |
| `power` | `halting until the window ends` and `a boot was given its reason` |

**The event names live in one module, `home_platform.journal.markers`**, as an enum that maps
each `event` string to its kind. Each emitter imports its constant from there and logs it, so
the classifier and the call site cannot drift; the UI, the sentinel, `pi-sleep` and
`journal-archive` import a common module and not each other (architecture rule 7).
`journal.records.entry` parses `MESSAGE` as JSON only to read `event`, and a line that is not a
JSON object, or has no `event`, is a plain line. The kind is computed on the Pi, beside the rest
of the projection, and costs no new journal field.

**A boot boundary is marked on the first row of a boot**, found by comparing the `b=` of
consecutive cursors. The server renders a page or a batch knowing its neighbour — on a page,
an `/logs/older` page included, one record read past it and not rendered; on the stream,
`after` — so it marks the seam itself and the client compares nothing. This one-record
lookbehind marks every row when it is first rendered, a fresh page's first row included.
The neighbour is never `before`, the row already on the page: marking it would mean
replacing it out of band, and that row is the one `logview.js` anchors its scroll to.
→ #536.

**Metric excursions are not markers.** Marking a reading means choosing a threshold, and a
threshold that marks is an alert that does not ping: ADR 0021 D6 rejected every one but the
storage forecast. The host's readings stay on `/monitor` (D4).

### D3 — Markers are styled rows in the existing log view, and `PAGES` does not change

A row carries `data-kind` and, at a seam, `data-boot-start`, and `platform.css` styles them. No
element is added, so ADR 0005 D2's 2000-row cap and its measurement still describe the page, and
`logview.js` does not change. A marker is as old as the journal it is in, so the archive bounds
it the way it bounds every row.

A separate timeline page is rejected on ADR 0021 D8's ground: a marker is a log row, and
a second page for the same records splits one subject in two. ADR 0022 D6 draws the same
line from the other side: the boots are a subject of their own and have their own page,
while the rows that mark them stay among the others on `/logs`.

### D4 — "What else happened" is a redirect to a `/logs` window of log rows alone

Clicking a row's time opens `/logs/around?at=<the row's datetime>`, which answers `303` to
`/logs?<query>` for the window from **two minutes before** that instant, floored to the minute,
to **two minutes after**, ceiled — every platform unit, every level, no search, the order kept.
`Filter` already holds a window of days and minutes, and `ui/boots.py` already builds one for a
boot's span with `floored`, `ceiled` and `ending`; those move to `ui/journal.py` as
`Filter.around(at)`, and the links on `/boots` use the same code (ADR 0022 D6).

- `at` is a query parameter on a trust boundary: parsed as an aware `datetime`, refused with
  `400` if it is not one or is in the future. Nothing from it reaches `argv` but the two epoch
  seconds `Filter.flags()` already renders.
- The click is one delegated listener on the log list, not an `<a>` in every row: an anchor per
  row is a fifth element per row, which ADR 0005 D2's measurement charges for at every batch.
  The time cell gets a pointer cursor and a title; the row stays as keyboard-reachable as it is
  today, which is not at all.
- **Two minutes** is a constant. A restart completes in seconds and the sentinel alerts
  within its own tick, so the window holds the act and its echo, and stays one page at the
  platform's ordinary rate.

**`/logs` shows the host's readings for no window, and links to them from none.** The
filters and the table are the page. A strip of readings above the rows pushed the table
down on every load and was rarely read (*Context*, 2026-12-23), and `/monitor` already
holds the readings. A link from a short window would land on a range view of 7 days at
least, which does not show the hour asked about.

### D5 — `MESSAGE` is parsed for `event` only; no field filter is built

#448 settled search as literal, case-insensitive `--grep` on `MESSAGE`, and a search for
`"event": "unit control"` already finds every action exactly. A filter on any other key would
have to run after `journalctl` has returned its 200 records, which empties pages and breaks the
`--after-cursor` paging the view rests on, or it would need every unit to write native journal
fields that journald indexes. Neither is worth it for a single operator who can type the event
name. The message is still displayed as written.

### D6 — Who sees a marker does not change

The `action` rows are lines `/logs` already serves to every viewer, login included, because
ADR 0010 D7 chose that. Styling them exposes nothing a read-only viewer does not already read,
and D1's two new lines carry the login on the same terms. The kernel, `sshd` and `sudo`
stay outside the jump window, because `docs/SECURITY.md` bounds the UI's journal to the
platform units and correlation is not a reason to widen it; a kernel fault that mattered
already arrives through the sentinel's `alert` row.

`docs/SECURITY.md` gains the sentence that the log view shows each UI action's login to every
viewer, which is true today and stated nowhere.

### D7 — Across a boot the axis is journald's realtime, uncorrected

A page read spans this boot and every archived boot through `--file=`, so a window that
straddles a seam returns both boots' records, and D2 marks where the second one starts. A live
follow covers this boot alone and adds nothing to a window that has ended.

**Records written before a boot's clock was set carry a wrong realtime** — ADR 0022 *Context* 3
measured `first_entry` out by 33 h on one boot — so they sit in the wrong place on the axis and
a window around a power cut may miss them or catch them elsewhere. They are not moved: a
correction would be an inference from a clock, which ADR 0022 D4 forbids, and the boot-start
marker makes the misplacement visible as a boot starting where `/boots` says it did not.

## Follow-ups

Filed under #447, which closes when the last of them closes. The first is the dependency for
the second; the others are independent.

1. **Feat** — `home_platform.journal.markers`, the emitters switched to its constants, the `kind`
   on `Entry`, and the two `/config` save lines (D1, D2).
2. **Feat** — markers and boot seams styled in the log view, and `docs/SECURITY.md`'s sentence on
   who sees an action's login (D3, D6).
3. **Feat** — `/logs/around` and `Filter.around`, with the boot links moved onto it (D4).
4. **Feat** — the host's readings for a log window of an hour or less. It was built, and
   D4 now drops it; #838 builds `/logs` without it.

## Consequences

**The question #447 asks is answered without a second copy of anything.** Every marker is a line
journald already keeps and the archive already carries across boots, so correlation reaches
exactly as far back as the logs do and no further — which is the only distance where it means
anything.

**The axis is only as good as the event names.** A unit that logs a new kind of action without a
constant in `markers` produces a plain line. Nothing enforces that every action is declared;
review is the only check.

**Two minutes is a guess with reasons, not a measurement.** If the platform's ordinary rate rises
enough that four minutes no longer fits one page, the window still works and pages like any
other.

**The audit and the journal stay two records of one action.** They agree by construction, since
one call writes both, and the page shows only the journal's.

**A misplaced early-boot record stays misplaced**, on purpose (D7).

**The log table has `/logs` to itself, and `logs()` reads no `metrics.db`** (D4).

**The host's readings for a short window are shown nowhere.** `/monitor`'s range views
span 7 and 90 days, so the minutes around a fault are read from the log rows alone, with
the sentinel's `alert` rows and `the card is filling` as the host's voice among them.

## Alternatives considered

**A new `events.db` written by every unit.** One query, no parsing, and an axis that outlives the
journal archive. Rejected in D1: every event it would hold is already a journal line, it would
need a writer in every unit and a second retention policy, and it adds card writes ADR 0021 D4
budgets for. **Reopens** if the journal stops being kept for 14 boots, or if an event worth
correlating can only be recorded somewhere that cannot write the journal.

**Merging audit rows into the log stream.** The audit has the request instant and outlives the
archive. Rejected: an audit row has no journal cursor, and the cursor is both the paging key and
the SSE resume id (ADR 0005 D4), so a merged stream would need a second resume token for no row
the journal lacks. **Reopens** if a UI action is ever recorded without a journal line.

**A separate timeline page in `PAGES`.** Rejected in D3, on ADR 0021 D8's ground, which
ADR 0022 D6 meets from the other side. **Reopens** if a correlation has to span something
that is not log rows, such as a chart the log list cannot hold.

**Markers as their own elements between rows.** Clearer to look at. Rejected in D3: each one is a
node ADR 0005 D2 counted, and `logview.js` trims by child count. **Reopens** if the list is ever
virtualized, which ADR 0005 D2 names as the next step.

**The host's readings above the rows for a window of an hour or less, and a link to
`/monitor` for a longer one.** The host's state beside a fault without leaving the page.
It was built as follow-up 4, and D4 drops it under #841: most loads showed only the link,
the strip pushed the table down the page, and the operator did not use it. **Reopens** if
a fault is misread because the host's readings were not beside its rows.

**A link to `/monitor` from a window of an hour or less, in the strip's place.** Rejected
in D4 by the operator, 2026-12-23: `/monitor`'s range views would not show that hour.
**Reopens** if `/monitor` gains a range view of an hour or less.

**Metric excursions as markers.** Rejected in D2: it needs thresholds, and ADR 0021 D6 rejected
thresholds for everything but storage. **Reopens** when a reading gains a threshold something
already acts on, such as an alert rule for temperature.

**Kernel lines in the jump window.** The kernel is the most useful neighbour of a hardware fault.
Rejected in D6: it widens what the UI serves over HTTP beyond the platform units, a boundary
`docs/SECURITY.md` draws on purpose, and the sentinel already relays the kernel lines that cross
its level. **Reopens** on a fault that the window could not explain and a kernel line below
`crit` would have, decided together with `docs/SECURITY.md`.

**Filtering by structured field.** Sharper than search. Rejected in D5: post-filtering breaks
paging, and native journal fields mean changing how every unit logs. **Reopens** if a search for
an event name returns enough unrelated lines that the operator cannot use it.

**An `<a>` on every row's time.** Accessible from the keyboard. Rejected in D4 for the node it
adds per row. **Reopens** together with virtualization, or if the log view is ever made
keyboard-navigable as a whole.

## Sources

- The code at `5423e7f` on `main`: `journal/records.py`, `journal/follow.py`,
  `journal/archive.py`, `ui/journal.py`, `ui/control.py`, `ui/units.py`, `ui/boots.py`,
  `ui/app.py`, `ui/static/logview.js`, `audit.py`, `presence.py`, `metrics/store.py`, and every
  `log.` call in `sentinel/`, `metrics/`, `boots/`, `sleep/` and `updates/`.
- `journalctl(1)`, `-u`: the unit match includes systemd's own messages about the unit.
- ADR 0005 D2–D4, ADR 0010 D7, ADR 0011 D5, ADR 0021 D3–D8, ADR 0022 D4–D8,
  `docs/SECURITY.md` on the UI's journal boundary, and #448.
- #582, part 8's walk of the UI, Stage 2 and the operator's answers of 2026-12-23, read at
  `origin/main` `668e2b8`:
  https://github.com/MichaelWeinhold/home_monitoring/issues/582#issuecomment-7988468373
