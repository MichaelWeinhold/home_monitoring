# 16. `docs/MANUAL_STEPS.md` holds the host's state and how to reproduce it; the record of each run moves beside it

- **Status:** Accepted
- **Date:** 2026-10-12
- **Issue:** #305
- **Supersedes:** nothing. **ADR 0004 D2 is unchanged**: the Pi stays derivable from the tip
  of `production` plus `docs/MANUAL_STEPS.md`, and this ADR changes only where the evidence
  for each step lives. It **amends ADR 0013 D4**, whose division gave `docs/MANUAL_STEPS.md`
  "what the last run did, with its commands and their output". The commands stay; the output
  moves (D2 below).
- **Amended:** 2026-10-21 under #349. **D5's target of 1,200 lines was not reached: the trim
  measured 1,470**, and the cap of 1,200 on the ceiling is lifted. The note below D5 is the
  arithmetic; #351 sets the ceiling from the measurement.
- **Amended:** 2026-10-22 under #351. **D5's ceiling is `MANUAL_STEPS_CEILING = 1500`**,
  in `scripts/check_instructions.py`: 1,470 lines measured on `main` after the last trim
  merged, rounded up to the next hundred, which leaves 30 lines of headroom.
- **Amended:** 2026-10-27 by ADR 0027, under #525. Rationale for a tracked file, readings of
  vendor state and a file's contents leave the file too; each section becomes a file under
  `docs/manual-steps/`, with this one as the index; D5's single ceiling becomes one per file.
  D2, the record in `docs/pi-history/`, is unchanged.

## Context

#305 asks "create a reasach for the trimming how that coud be made smaller wihtout losing
substanze".

### What the file is, measured on 2026-10-11

`docs/MANUAL_STEPS.md` is **3,754 lines** on `main`, written by 89 commits. Every other
document in `docs/` outside the ADRs comes to 883 lines between them. It was 334 lines at the
end of 2026-09-30 and is eleven times that eleven days later:

| End of | Lines |
|---|---|
| 2026-09-30 | 334 |
| 2026-10-01 | 656 |
| 2026-10-06 | 1,429 |
| 2026-10-07 | 1,741 |
| 2026-10-08 | 1,892 |
| 2026-10-09 | 2,824 |
| 2026-10-10 | 3,375 |
| 2026-10-11 | 3,754 |

Nothing in the file's shape slows that down. Each console change adds a box. Each box gains
its commands, then their output, then the first attempt that failed, then a later correction
of the output. A box is never shortened when it is ticked. The file holds **144 ticked boxes
and 47 open ones**. Fourteen of the open ones are the Google and Microsoft setups, which
have never been started.

### Why size costs anything here

`AGENTS.md`, *Read before changing anything*, tells every agent to read this file before
changing anything it describes. So it is required reading, not a reference that is opened
when wanted. The skills `using-the-raspberry-pi`, `promoting-to-production` and
`upgrading-the-pi` all send their reader into it. At 3,754 lines, reading it whole costs
more context than `AGENTS.md`, `CLAUDE.md`, all four rules and all five skills combined.
In practice it gets skimmed, and a skimmed file stops doing what D2 needs it to do: a
session that misses the ⚠️ about `mosquitto_passwd -c` is the session that truncates the
password file.

### What is in it, by kind

The 36 headings fall into four kinds of text, often all four in one box:

1. **State**: what is true on the host now that a fresh image plus `install.sh` would not
   make true. Examples: `/etc/mosquitto/conf.d/auth.conf` and its two lines, the sudoers
   block, the nftables ruleset, `multi-user.target` as the default.
2. **Reproduction**: the commands that produce that state on a new card, in order, with
   how to check each one and how to undo it.
3. **Lessons that changed a command**: the empty `-b` password, `chown root:root` taking
   the read away from the broker, a stale sudoers draft, wrapped and indented pastes,
   `rpi-eeprom-update`'s exit 1, `sudo -k` before any install that is meant to prove an
   entry. Each is a constraint on a command. The story of how it was learned is not.
4. **Record**: what a run printed, when, on which commit, and what went wrong first. It
   also holds readings that a later ADR rests on, such as the 2026-10-09 audit, the
   2026-10-10 update-policy readings and the polkit matrix.

Kinds 1 to 3 are what D2 needs. Kind 4 is the evidence that kinds 1 to 3 are true, and it
is most of the file. The sudoers section alone is 528 lines. Its block is 95 of them, and
the re-install log takes up around 400.

### What reads the file mechanically

These dependencies have to keep working whatever happens to the prose:

| Reader | What it needs from the file |
|---|---|
| `scripts/pi_preflight.py` | the headings *Reaching the Pi from a laptop*, *Raspberry Pi host* and *SSH and sudo on the Pi*, named in every failure |
| `deploy/systemd/install.sh` | *Raspberry Pi host*, *SSH and sudo on the Pi* and *The credential every platform service carries*, named in its refusals |
| `scripts/prompt_audit.py` | *Before every promotion to `production`* |
| `tests/test_install_allowlist.py` | the fenced `Cmnd_Alias BRIEFING_…` block, compared argument for argument with `install.sh` |
| `tests/test_bus_readings.py` | the ACL sketch under *Opening the listener to the LAN*, one `topic write` line per reading topic |

Nothing checks that those headings exist. `tests/test_pi_preflight.py` checks that the
preflight *prints* the names, not that the file still has them. A heading renamed during a
trim would turn every preflight failure into a pointer to nothing, with every test still
green.

Other files cite headings by name as well. In live documents: `docs/SECURITY.md` (twice),
`README.md` (once) and three skills (four citations). In accepted ADRs, three citations
point at sections D4 moves whole: ADR 0012 at *The 2026-10-09 audit readings*, ADR 0010 at
*polkit, measured under #7 on 2026-10-09*, and ADR 0013 at *The 2026-10-10 update-policy
readings*. Every other ADR citation names a section that stays.

## Decision

### D1 — The substance is state, reproduction and the lessons that constrain a command

**`docs/MANUAL_STEPS.md` keeps exactly what is needed to rebuild the Pi's hand-made state
on a new card and to know that the rebuild worked.** For each section that means:

- the **state** the section leaves the host in, as facts that can be checked: paths,
  owners, modes, file contents, versions where a step depends on one;
- the **commands** that produce it, in order, in short lines;
- **one verification** per step, with the output that counts as a pass, quoted only as far
  as the pass needs;
- the **undo**, in one line, where there is one;
- each **lesson that constrains a command**, as one ⚠️ line beside that command, saying
  what to do and what goes wrong otherwise;
- the **open work**: unticked boxes, conditional future steps such as the mosquitto
  ownership migration, and per-promotion steps.

**What D2 does not need is the record**: transcripts, timestamps, commit hashes of the
deploy that happened to run a step, first attempts and their repair, and readings that
justified a decision. Git history keeps all of that, and D2 below gives it a home that can
be found. Derivability is about rebuilding the state, not about re-reading how it was
reached. ADR 0004's own text says so: what an ad-hoc fix breaks is "the property, not the
device", and the property is that the state can be derived.

**One invariant follows: nothing needed to rebuild the Pi may exist only in the record.**
If a moved paragraph turns out to hold the only copy of a file's contents, a mode, or the
order of two steps, that fact goes back into `docs/MANUAL_STEPS.md`. D2's derivability
always rests on the one file it names, and the record is never a third source of state.

### D2 — The record moves to `docs/pi-history/`, one file per section, verbatim

The record leaves `docs/MANUAL_STEPS.md` and goes to **`docs/pi-history/<section>.md`**:

- **One file per `##` section** of `docs/MANUAL_STEPS.md`, named after it — for example
  `ssh-and-sudo.md`, `mqtt-broker.md`, `security-updates.md`. Topic is how the record is
  looked up: every citation into the file names a section, and nobody asks "what happened
  on 2026-10-09" without a subject.
- A reading set that belongs to **no live section** gets a file of its own, named by date
  and subject: `2026-10-09-audit.md`, `2026-10-10-update-policy.md` and
  `2026-10-09-pi-went-silent.md`.
- **Moved verbatim, with its original headings.** Nothing is rewritten on the way. A
  heading cited by an accepted ADR is then found by `git grep` on the heading text, in the
  same words the ADR uses. Accepted ADRs are not edited to point at the new place.
  **Live documents are**: the skills, `docs/SECURITY.md`, `README.md` and the code are
  repointed in the same change that moves what they cite.
- Each section of `docs/MANUAL_STEPS.md` that had text moved ends with one line:
  `→ docs/pi-history/<file>.md for the record.` Each archive file opens with the section it
  came from and the issue that moved it.

**The archive is not required reading.** `AGENTS.md`, *Read before changing anything*,
does not gain it. Whoever needs the record follows a pointer.

**The preflight keeps working because the headings it names do not move.** *Reaching the
Pi from a laptop*, *Raspberry Pi host*, *SSH and sudo on the Pi*, *The credential every
platform service carries* and *Before every promotion to `production`* all describe live
state or recurring work. They stay in `docs/MANUAL_STEPS.md` and keep their exact wording.
D5 makes that a check, not a promise.

From now on, the record of a new run goes into the matching `docs/pi-history/` file in the
same change as the state it produced. So ADR 0013 D4's "with their output" now means "with
their output in `docs/pi-history/security-updates.md`", and
`.claude/skills/upgrading-the-pi/SKILL.md`, *8. Write the run down*, says so. ADR 0004
D2's Ask condition, "writes what it did into `docs/MANUAL_STEPS.md` in the same change", is met by the command
and the state change. The output goes to the archive. **The condition itself is unchanged.**

### D3 — A section has a fixed shape

```markdown
## <Heading — stable, because something may cite it>

Decided in ADR NNNN Dn, applied on <date> under #<n>. <What it is for, in one or two sentences.>

**State.** <What is true on the host, as facts someone can check.>

    <the files' contents, where the state is a file>

**Reproduce.** <Who runs it, and why it is theirs: operator at the keyboard / agent on a yes.>

    <commands, in order, short lines>

⚠️ <one line per lesson that constrains a command above>

**Verify.** `<command>` → `<the output that is the pass>`.
**Undo.** `<command>`.

- [ ] <open work only>

→ `docs/pi-history/<file>.md` for the record.
```

Three rules come with the shape:

1. **A ticked box is not kept.** When a step is done, its box is deleted, the **State**
   paragraph says what is now true, and the run's output goes to the archive. `[x]` stays
   valid only where a checklist repeats per machine or per promotion, as in *Reaching the
   Pi from a laptop* and *Before every promotion to `production`*.
2. **A lesson is one line in `docs/MANUAL_STEPS.md`.** If it needs a story to be believed,
   the story goes in the archive and the line points to it.
3. **A multi-step test that is meant to be repeated goes in a skill**, as `AGENTS.md`,
   *Where a new rule goes*, already requires. The end-to-end sleep test under *What is known
   about halt and RTC wake* is about 120 lines of procedure with a four-outcome oracle,
   repeated "after any change to the enactor, the timer, or the host's boot path". It
   becomes a section of `.claude/skills/using-the-raspberry-pi/SKILL.md`, or a skill of its
   own if it does not fit there. Its run on 2026-10-09 goes to the archive.

### D4 — Which sections are pure history

Moved **whole** to the archive, leaving at most a one-line state statement:

| Section | Lines | What stays in `docs/MANUAL_STEPS.md` |
|---|---|---|
| *Hand-applied on 2026-09-30, and undone on 2026-10-01* | 20 | nothing; all three changes are undone or now done by `install.sh` |
| *Retired from the Pi* | 53 | one line: no `RasperyPi` unit, checkout or backup remains. The unrevoked Buf token becomes an open box under *GitHub*, since it is an account matter and not the Pi's |
| *Cockpit* | 105 | one line: not installed, `/etc/cockpit` absent, and `sudo apt install cockpit` restores it |
| *The 2026-10-09 audit readings* | 139 | the **expected listening set** table, because ADR 0012 D10 says to compare it at every promotion. It moves to *The host firewall* as state, with the rows updated to the 2026-10-10 reading |
| *The 2026-10-10 update-policy readings* | 99 | nothing; ADR 0013 cites the readings, and none of them is state |
| *When the Pi went silent, 2026-10-09* | 90 | one ⚠️ line in *Before every promotion*: on this host a failed `install.sh` may be the Wi-Fi link or Telegram, so re-run it before rolling back |
| *The link this host is on, measured 2026-10-09* | 33 | three lines: Wi-Fi only, Ethernet not permitted, a thin 5 GHz margin |
| *polkit, measured under #7 on 2026-10-09* | 118 | nothing; the rule is installed by `install.sh`, and its proof is the `pkcheck` matrix under section 1 |
| *The update check's first runs* | 89 | nothing; `platform-updates` is installed by `install.sh` |
| *Automatic deployment to the Pi* | 15 | nothing; ADR 0001 D1 records the decision, and the section says there is nothing to do |
| the sudoers **re-install log** under *1. The sudoers allowlist* | ≈400 | the block, the nine deliberate properties shortened to one line each, and the one re-install procedure (generate the draft from the block, `visudo -c -f`, `install`, `visudo -c`, `sudo -k`, `sudo -n -l`) |

These eleven come to about 1,160 lines. The rest of the trim comes from applying D3 to the
sections that keep live state. The largest are *MQTT broker* (326), *What is known about
halt and RTC wake* (261, of which D3 rule 3 moves the procedure), *Security updates* with
its widening (291), *The host firewall* (210), the tunnel (180) and *The Pi's GitHub
credential* (155). In each of them, the transcripts, timestamps and first attempts go to
the archive. The state blocks, commands and ⚠️ lines stay.

**Kept as they are**: *Google*, *Microsoft*, *Telegram*, *Telegram — platform alerts*,
*LLM providers* and *Reaching the Pi from a laptop*. They are already checklists of state
and open steps. *Before every promotion to `production`* is kept and gains the one line
above.

### D5 — The target is 1,200 lines, and a gauge keeps it there

**Target: `docs/MANUAL_STEPS.md` at or under 1,200 lines once the trim has landed.** This is
estimated rather than measured. Section by section, D1 and D3 leave about 1,050 lines. About
270 of those are open work: the widening, the EEPROM and the LAN listener. That part shrinks
to a few state lines each as the work closes, so the file should go *down* as the Pi
settles, not up.

**The ceiling is set by the follow-up that trims, not here**, the same order ADR 0009 D6
followed and for the same reason. A ceiling set before the trim either leaves room for the
regrowth it exists to catch or fails on arrival. It is the line count measured after the
trim, rounded up to the next hundred, and it may not be above 1,200. If the trim cannot reach
1,200, the follow-up says why in its PR and amends this decision. It does not raise the
number quietly.

**What keeps it small afterwards** is two mechanisms and one rule:

1. **A gauge in `scripts/check_instructions.py`.** That script already measures the
   always-on files under ADR 0009 D6, and this file is required reading in the same sense.
   It prints `docs/MANUAL_STEPS.md N/CEILING (M lines of headroom)` on every run and fails
   above the ceiling, naming `docs/pi-history/` as where the excess belongs. The ceiling is
   meant to be felt: a change that hits it moves the record out. It does not raise the
   number.
2. **A check that the cited headings exist.** It builds the heading set of
   `docs/MANUAL_STEPS.md` and asserts that it holds every section name that
   `scripts/pi_preflight.py`, `deploy/systemd/install.sh` and `scripts/prompt_audit.py`
   print. It runs as a test, beside the two that already read the file. **It lands before
   anything moves**, so the trim itself is checked by it.
3. **The rule for new entries** is D2's last paragraph and D3's three rules, stated in
   `docs/MANUAL_STEPS.md`'s own preamble and in the skills that send a reader there. It is a
   sentence, so the gauge is what notices when the sentence is ignored.

**Amended under #349: the trim measured 1,470 lines, not 1,200.** D4's moves and D3's reshape
took the file from 3,754 to 1,470, across issues 348 to 350 and fourteen pull requests. The
estimate of about 1,050 missed three things, and none of them is record:

- **State that is a file's contents.** D1 keeps a file's contents where the state is a file, and
  those blocks cannot be shortened: the sudoers block, the nftables ruleset and its drop-in,
  `auth.conf`, the apt policy, the ACL sketch `tests/test_bus_readings.py` reads, and the
  `pkcheck` matrix. With their reproduce and verify commands they come to about 300 lines.
  *SSH and sudo on the Pi* alone is 301, of which the block is 102.
- **Open work arrived during the trim.** *The sentinel's sudoers entries and its first alert*
  (46 lines, from #311) was added while the trim ran. The file carries 51 open boxes; the
  widening, the EEPROM catch-up, the LAN listener and the sentinel are about 190 lines that
  shrink to a few state lines each as they close.
- **Sections kept as they are** under D4 — *Google*, *Microsoft*, the two *Telegram*
  sections, *LLM providers* and *Reaching the Pi from a laptop* — are 133 lines, as estimated.

Cutting further would mean dropping a file's contents or an open step's commands, which D1's
invariant forbids. So the 1,200 cap on the ceiling is lifted, and the rule that sets the
ceiling is unchanged: **the line count measured once the trim has landed, rounded up to the
next hundred**, which today is 1,500. #351 records the number it measures. The file should go
down from here as the open work closes, and a change that hits the ceiling moves record out
rather than raising it.

> **Set on 2026-10-22 under #351: `MANUAL_STEPS_CEILING = 1500`.** Measured on `main` at
> 642f5c8, the merge of the last trim: **1,470** lines, so the next hundred is 1,500 and the
> file keeps 30 lines of headroom. The gauge prints the count on every run of
> `check_instructions.py`, and above the ceiling it fails and names `docs/pi-history/`.

## Consequences

**The required read gets about three times cheaper, and stays cheap.** A session that reads
`docs/MANUAL_STEPS.md` reads the Pi's hand-made state, its open work and its traps, and
none of its history.

**The record becomes a pointer away instead of inline.** Answering "why is
`libwlroots-0.18` still installed" or "what did the first `mosquitto_passwd` do" takes one
more file open. That is the cost, and it is accepted. Each pointer is written in the same
change that moves the text, and the archive keeps the headings, so `git grep` finds a cited
section in one step.

**Three ADR citations go on naming `docs/MANUAL_STEPS.md` for sections that are no longer
there**: in ADRs 0010, 0012 and 0013. For those, "in `docs/MANUAL_STEPS.md`, *X*" means
"in `docs/pi-history/`, under the same heading". This is deliberate: an ADR is a dated record, and editing its citations
to keep them current would make it a living document, which no ADR here is.

**ADR 0013 D4 is amended in one clause.** The skill still carries the steps.
`docs/MANUAL_STEPS.md` carries the state the last run left. The run's output goes to
`docs/pi-history/security-updates.md`.

**The trim is one pass over a file that peers edit every day.** Running it in one long
change would conflict with every Pi-touching PR in flight. The follow-ups split it the way
D4 does: whole-section moves first, because they touch few lines that anyone else is
editing, and then one section per change.

**Moving hand steps into `install.sh` is still the better shrink, where it is allowed.**
ADR 0004 D2's #95 amendment says a scripted step serves derivability better than a
documented one. This ADR does not widen the allowlist to make more steps scriptable. The
firewall, `sshd`, mosquitto and apt policies stay the operator's for the reasons ADR 0012
gives.

## Alternatives considered

**Leave the file as it is.** Rejected: it grew by about 310 lines a day, it is required
reading, and at this size it is skimmed, not read. **Reopened by** nothing short of the
read requirement being removed from `AGENTS.md`, which would be a different problem.

**Delete the record, relying on git history alone.** Squash merges keep every removed line
in some commit. But finding it means knowing the exact string to pass to `git log -S`, and
the person who needs a reading usually knows the subject, not the words. The ADRs that cite
the readings would point at nothing. The issue also assumed that nothing leaves the record.
**Reopened by** the archive going unused: if no change in six months follows a
`docs/pi-history/` pointer or cites a file there, the archive is cost without use, and git
history is enough.

**Put the record in each ADR's *Consequences*.** Rejected: an ADR holds a decision and its
reasons, and the polkit matrix or a 400-line sudoers log would bury both. Much of the record
also belongs to no ADR at all: GitHub keys, the tunnel install, the backup deletion.
**Reopened by** an ADR being amended *on* a reading. Then that reading belongs in the
amendment, as ADR 0009's #227 note already does with its arithmetic.

**Put the record in the PR description of the change that made the step.** Rejected: a PR
body is not in the clone. `AGENTS.md` says to depend on nothing outside this repository,
and ADR 0004 D2's sources are the tip of `production` plus one file. The PR body was never
one of them. **Reopened by** PR bodies becoming part of the repository, which on GitHub they
are not.

**One archive file, `docs/MANUAL_STEPS_HISTORY.md`.** Rejected: it recreates the 3,754-line
file under another name. A single file also grows without limit, and every lookup has to
search all of it. **Reopened by** the archive turning out small. If the whole of
`docs/pi-history/` stays under 1,000 lines a month after the trim, one file is simpler.

**One archive file per date.** Rejected as the default, kept for reading sets that belong
to no section (D2). Lookups are by subject, and a per-date archive splits one section's
history across as many files as it had sittings. **Reopened by** the record being read by
date more often than by topic, which nothing so far suggests.

**Generate the state from the Pi**, by a script that dumps `/etc/sudoers.d`, `conf.d`, the
nftables ruleset and the default target. Rejected for now: a dump says what *is*, not how to
reproduce it on a new card, and it cannot hold the ⚠️ lines. It is a good *verification* of
the **State** paragraphs, though. **Reopened by** a second host, or a rebuild of this one, at
which point comparing the dump with the file is the cheapest way to prove D1's invariant.

**Move the hand steps into `install.sh` until the file is short by construction.**
Rejected as a means to this end: the firewall, `sshd` and the apt policy are the operator's
under ADR 0012 because widening the sudoers allowlist to cover them is a security decision,
and file size is not a reason to make one. **Reopened by** each step's own ADR, one at a
time, never by this one.
