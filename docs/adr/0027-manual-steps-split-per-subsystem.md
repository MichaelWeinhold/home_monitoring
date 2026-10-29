# 27. `docs/MANUAL_STEPS.md` becomes an index of one file per subsystem, after rationale and file contents leave it

- **Status:** Accepted
- **Date:** 2026-10-27
- **Issue:** #525
- **Supersedes:** nothing. It **amends ADR 0016** in three places. D1's kinds of text gain
  two that leave the file (D1 below). D3's section shape becomes a file's shape (D2). D5's
  single ceiling becomes one ceiling per file (D3). ADR 0016 D2, the record in
  `docs/pi-history/<section>.md`, is unchanged. **ADR 0004 D2 is unchanged in substance**:
  the Pi stays derivable from the tip of `production` plus `docs/MANUAL_STEPS.md`, which
  now names the files it indexes, as D2 below says.

## Context

#525 asks: "is constantly on line limt / find out how it coud be cut down or splitt or what
the best thing is for the future like mabe splitting between having to do and is allradye
done find out what the best appraoch is".

### The gauge no longer prompts a move

ADR 0016 D5 set a ceiling so that "a change that hits it moves the record out". #351 set it
at 1,500 on 2026-10-22, from 1,470 measured at 642f5c8. Measured on `main` at e7fd77f:

| | Lines |
|---|---|
| After #351 | 1,470 |
| Added since, by fifteen changes | +152 |
| Removed since, by seven | −124 |
| Now | 1,498 |

The additions are not record. They are the state of what the platform gained: the vendor
sudoers files (#412, +51), the off-host sudoers draft (#388, +28), the watchdog, the timer
switch and the boot alert (#449, #451, #483, +35 together), the attended upgrade's state
(#490, +7). Of the 124 lines removed, **89 are one change**: #409 moved the sudoers block
into `deploy/sudoers/020_briefing-deploy` and the file pointed at it. The rest is the
record moved out as ADR 0016 intended, and compression.

Four merges in a row — #523, #527, #532, #534 — landed at exactly 1,500/1,500, each adding
content and shortening prose elsewhere to pay for it. The ceiling has become a reason to
compress, which nothing in ADR 0016 asked for, and each change starts with no headroom. At
152 lines of new state in five days, any one-time trim is used up in weeks.

### What the file holds now

1,498 lines, a 15-line preamble and 24 `##` sections. 203 lines are inside fenced blocks,
333 are blank, 73 are ⚠️ lines, and 48 carry a date or a commit hash. There are 40 open
boxes and 9 ticked ones.

Reading it whole shows **two kinds of text that ADR 0016 D1's four kinds do not cover**,
besides the record that is still left over:

1. **Rationale for a tracked file.** *SSH and sudo on the Pi*, *1. The sudoers allowlist*
   spends about 60 lines on why each entry of `deploy/sudoers/020_briefing-deploy` is
   there and which properties are deliberate. That is the reasoning behind a file in this
   repository, not the host's state, and `AGENTS.md`, *Where a new rule goes*, sends
   rationale elsewhere. *GitHub* has about 16 more lines of the same, on why the rulesets
   are what they are.
2. **Readings of vendor state nothing here changed.** *The other five files in
   `/etc/sudoers.d`* is 49 lines on files no step installs, and its **Undo** reads
   "Nothing was changed". It is a reading, so it is record. Two of its facts constrain a
   command and stay as ⚠️ lines: `timestamp_type=global` and `secure_path`.

And one kind ADR 0016's #349 amendment called unshortenable:

3. **A file's contents, in a fence.** `/etc/nftables.conf` and its drop-in, the apt policy
   `52home-monitoring`, `10-hardening.conf`, `auth.conf`, the ACL sketch and `lan.conf`,
   and the deploy key's `~/.ssh/config` alias come to about 73 fenced lines. Their
   reproduction pastes them, which is why the file carries three ⚠️ lines about wrapped and
   indented pastes. #409 showed they *can* be shortened: put the file in `deploy/`, install
   it from a named revision, and record its hash. That is still the operator installing it
   by hand, so it widens no allowlist, and ADR 0016's rejection of moving steps into
   `install.sh` does not apply.

The leftover record — dated readings such as *Sized on 2026-10-24*, the watchdog's and the
rule reload's proofs, the last attended run, the `ssh-keygen -F` measurement, and the
`[x]` boxes ADR 0016 D3 rule 1 says to delete — is about 40 lines. Together the four come
to about **250 lines**, by reading, not by a tool.

### The request's split, measured

"Having to do" and "already done" is a real axis, and the file does not separate them. But
"done" is the host's state, which is nearly all of it. The 40 open boxes, with their
continuation lines, are about 100 lines. Fourteen of them are the Google and Microsoft
setups, short checklists in sections of their own. Most of the rest sits next to the state
it acts on: the `mosquitto` upgrade boxes beside the password file's ownership, the LAN
listener beside authentication, the sentinel's demonstrations beside its rules. Moving the
boxes out would leave a 1,400-line file and separate each box from its ⚠️ lines.

### What reads the file mechanically

| Reader | What it needs |
|---|---|
| `deploy/systemd/install.sh` | five constants of the form `'docs/MANUAL_STEPS.md, "<heading>"'`, printed in its refusals |
| `scripts/pi_preflight.py`, `scripts/prompt_audit.py` | the path, and the headings they print |
| `tests/test_manual_steps_headings.py` | asserts every cited heading exists in the one file |
| `tests/test_install_allowlist.py` | the recorded `sha256` of the sudoers file |
| `tests/test_bus_readings.py` | the ACL sketch, one `topic write` line per reading topic |
| `scripts/check_instructions.py` | the gauge, and its test in `tests/test_check_instructions.py` |
| `AGENTS.md`, `README.md`, `docs/SECURITY.md`, `docs/ARCHITECTURE.md`, four skills | 28 citations of the path or a heading in it |

## Decision

### D1 — Rationale, readings and file contents leave the file, each to where it belongs

ADR 0016 D1 holds: the file keeps state, reproduction, one verification, the undo, a ⚠️ per
lesson and the open work. Three more things leave:

- **Rationale for a tracked file** goes into a `README.md` beside that file, such as
  `deploy/sudoers/README.md`. It is read by whoever edits the file and by nobody else. The
  section keeps one pointer line. A property no test enforces that would weaken security if
  dropped stays as a ⚠️ line here, because this file is required reading and a `README.md`
  in `deploy/` is not. A rule for editing the file goes in `.claude/rules/` only once that
  budget has room; it is at 1,000/1,000 today.
- **A reading of state nothing here changed** is record and goes to `docs/pi-history/`, as
  ADR 0016 D2 says. A fact from it that constrains a command stays as one ⚠️ line.
- **A file's contents** go into `deploy/<subsystem>/<file>`, tracked, the way
  `deploy/sudoers/020_briefing-deploy` already is. The section names the path and the hash
  of the installed copy, and **Reproduce** becomes copy from a named revision, compare the
  hash at both ends, parse, install. A test asserts that the recorded hash matches the
  tracked file, as `tests/test_install_allowlist.py` already does for sudoers. Who installs
  it does not change: the operator, with a password.

**ADR 0016 D1's invariant holds without change**: nothing needed to rebuild the Pi exists
only in `docs/pi-history/`. A tracked file under `deploy/` is at the tip of `production`,
which is the other half of ADR 0004 D2's source.

### D2 — One file per subsystem, under `docs/manual-steps/`, with `docs/MANUAL_STEPS.md` as the index

Each `##` section becomes **`docs/manual-steps/<slug>.md`**, with **the same slug as its
`docs/pi-history/` file**: `ssh-and-sudo.md`, `mqtt-broker.md`, `host-firewall.md`. Small
sections that describe one subsystem go together: the two *Telegram* sections become one
file.

**`docs/MANUAL_STEPS.md` stays, at the same path, as the index.** It holds the preamble's
rules, then a table with one row per file: the file, what it covers, and the order in which
a new card is rebuilt. Keeping the path means ADR 0004 D2, `AGENTS.md` and the accepted ADRs
still name something that exists. `AGENTS.md`'s two sentences change to say "and the files
it indexes".

**The required reading becomes the index and the file for the subsystem being changed**,
not the whole set. That is what *Read before changing anything they describe* already
asks for; it just stops costing 1,500 lines for any change to any subsystem.

**The move is verbatim**, as ADR 0016 D2's was. Headings keep their wording, so a citation
in an accepted ADR — "in `docs/MANUAL_STEPS.md`, *X*" — means "in `docs/manual-steps/`,
under the same heading". Accepted ADRs are not edited. Live documents and code are
repointed in the same change. A cross-reference between sections, such as *for the reason
*Cockpit* gives*, becomes a relative link.

A section's shape is ADR 0016 D3's, unchanged, applied per file. A new subsystem is a new
file and a new row in the index.

### D3 — One ceiling per file, a smaller one for the index, and no ceiling on the set

`scripts/check_instructions.py` replaces the single gauge with:

- **A ceiling for each `docs/manual-steps/*.md`**, the same number for every file. It is
  set by the change that splits, from the largest file measured after D1's moves, rounded
  up to the next fifty — the rule ADR 0016 D5 used, at a smaller grain. Measured, not
  estimated here, because ADR 0016 D5 estimated and missed.
- **A ceiling of 100 lines for the index**, which holds rules and a table and has no reason
  to grow faster than the subsystems do.
- **The total, and the open boxes per file, printed and never failed on.** A platform that
  gains a subsystem gains a file, and that is not a fault. The open-box count per file is
  the "still to do" view the request asked for, derived from the files, so it cannot go
  stale.

The failure message names the moves, never "shorten": the record to `docs/pi-history/`,
rationale to a `README.md` beside the tracked file, a file's contents to `deploy/`, and a
second subsystem in one file to a file of its own.

**Until the split lands, `MANUAL_STEPS_CEILING` stays 1,500**, and D1's moves are what pay
for new state in the meantime.

### D4 — The readers move with the file, and each gains a check

- `tests/test_manual_steps_headings.py` checks each citation as a `(file, heading)` pair:
  the file exists under `docs/manual-steps/` and holds the heading. The constants in
  `install.sh`, `pi_preflight.py` and `prompt_audit.py` name the file, not the index.
- A new check: **every `docs/manual-steps/*.md` is a row in the index, and every row is a
  file.** A file the index does not name is not required reading for anyone.
- A new check: **every pointer line names a `docs/pi-history/` file that exists.**
- `tests/test_install_allowlist.py` reads `docs/manual-steps/ssh-and-sudo.md`.
  `tests/test_bus_readings.py` reads the ACL file under `deploy/mosquitto/` once D1 has
  moved it there, and the MQTT file until then.
- The skills `using-the-raspberry-pi`, `promoting-to-production`, `upgrading-the-pi` and
  `feature-lifecycle`, `README.md`, `docs/SECURITY.md` and `docs/ARCHITECTURE.md` cite the
  file, not the heading in the index.

### D5 — The order: the leftover record, then D1's moves, then the split

1. **The leftover record** to `docs/pi-history/`, with the ticked boxes ADR 0016 D3 rule 1
   already says to delete. Docs only, and it frees about 40 lines at once.
2. **The rationale and the readings** (D1's first two moves): `deploy/sudoers/README.md`,
   the vendor sudoers reading to `docs/pi-history/ssh-and-sudo.md`, the *GitHub* reasons.
3. **The file contents** to `deploy/<subsystem>/`, with the hash test. It can run alongside
   2.
4. **The split and the gauge** (D2 to D4), in one change, after 1 to 3 so it moves text
   already trimmed, at a time when no open pull request touches the file.

Each is a follow-up issue under #525.

## Consequences

**The required read becomes the index plus one file** — about 100 lines plus at most the
per-file ceiling, against 1,500 for every change today.

**A subsystem grows without taking room from another.** The fight over the last ten lines
of headroom stops, and so does the compression it led to. What still binds is the
per-file ceiling, which is a prompt to move that subsystem's record, rationale or contents
out.

**A section's neighbours are a link away.** A change to the firewall reads
`host-firewall.md`, and the fact that `tty1` logs `michi` in, its fallback console, is in
`boot-target.md`. Each such dependency is already a cross-reference by heading today, and
D2 turns each into a link. The ones nobody wrote down were missed by a reader skimming
1,500 lines too.

**Pasting a file is no longer a step.** D1's third move replaces a pasted heredoc with a
copy and a hash comparison, which removes the failure behind three ⚠️ lines.

**The split is one large change to a file peers edit every day.** It is mechanical and
verbatim, and D5 puts it last and at a quiet moment for that reason. A pull request in
flight against the old file rebases by moving its hunk to the new file.

**`docs/pi-history/` and `docs/manual-steps/` pair by name.** A subsystem is one slug in two
directories: its state and its record.

## Alternatives considered

**Split by "to do" and "already done", as the request suggests.** Rejected: "already done"
is the state and is about 1,400 lines, so the split leaves the problem where it is. It also
moves each open box away from the state and ⚠️ lines it acts on. Taken in part: D3 prints
the open boxes per file, which is the to-do view without a second copy. **Reopened by** the
open work growing past a quarter of the lines, or by most open boxes acting on no section's
state.

**Raise the ceiling.** Rejected: the gauge exists so that hitting it moves text out, and
ADR 0016 D5 forbids raising it quietly. **Reopened by** nothing. D3 sets the per-file
ceiling from a measurement, under the same rule.

**Keep compressing to fit**, as the last four merges did. Rejected: it makes ⚠️ lines and
reproduction steps terser on a host whose recovery path is a physical console, and it is
not what the gauge was for. **Reopened by** nothing.

**D1's moves alone, with one file.** About 250 lines, and 152 lines of new state arrived in
the last five days. It postpones the next pinned gauge by weeks. **Reopened by** the
platform stopping to gain subsystems: if, after D5 step 3, the file grows by less than 50
lines in a month, the split is not needed and step 4 is closed unworked.

**Move the open boxes into GitHub issues.** Rejected: a console step and its ⚠️ lines would
live outside the clone, which `AGENTS.md` and ADR 0004 D2 forbid. Most boxes already cite an
issue, and the box is the step itself. **Reopened by** issues becoming part of the
repository.

**Split in two, the Pi and the accounts** (Google, Microsoft, Telegram, GitHub, the LLM
providers). Rejected: the accounts are about 150 lines, so the Pi file stays at its
ceiling. It is D2 with two files. **Reopened by** nothing that D2 does not already cover.

**One directory per subsystem holding both its state and its record**, such as
`docs/pi/<slug>/state.md` and `history.md`. Rejected: it moves every `docs/pi-history/`
file that accepted ADRs and pointer lines already cite, for a pairing D2 gets from the slug
alone. **Reopened by** the name pairing drifting in practice, if D4's pointer check proves
too weak to hold it.

ADR 0016's rejections of generating the state from the Pi and of moving hand steps into
`install.sh` stand, for the reasons it gives.
