# 17. Agent instructions stay markdown, a path-scoped rule sets how they are written, and the gauge covers every instruction file

- **Status:** Accepted
- **Date:** 2026-10-22
- **Issue:** #380
- **Supersedes:** nothing. **ADR 0003 D1–D5 and D8 are unchanged**: where a rule lives and
  that it is written in the imperative stay decided. This ADR **extends ADR 0009 D6**, whose
  gauge covers only the always-on files, to the skills and the path-scoped rules.

## Context

#380 asks two things: "is .md the best choice", and whether rules can keep the text "just as
long as it has to be without adding prosa or redundent explaination".

ADR 0003 took markdown as given and compared no alternative. Its length rule and ADR 0009's
gauge count the lines of the two always-on files and nothing else.

### What the instruction set is, measured on 2026-10-22

| File | Lines | Words | Loads |
|---|---|---|---|
| `AGENTS.md` | 196 | 1,499 | every turn |
| `CLAUDE.md` | 71 | 528 | every turn |
| `.claude/rules/*.md` (4) | 302 | 2,334 | on a `paths:` match |
| `.claude/skills/*/SKILL.md` (5) | 946 | 8,030 | description at startup, body on invocation |

The always-on pair is at 267 of its 270-line ceiling. The on-demand files carry five times
as many words, and nothing measures them. A skill's body is not paid once. It "stays in
context across later turns", and Claude Code does not re-read the file, so every line costs
tokens on every turn after the skill is invoked [A2].

**Lines undercount where lines are long.** `upgrading-the-pi` holds 1,722 words in 191 lines,
and 46 of its prose lines run past 90 characters. `feature-lifecycle` holds 2,415 words in 307
lines with one such line. A line ceiling is met by making lines longer, and nothing stops that.

**Rationale is still in the agent files**, which ADR 0003 D7 sends to `README.md` and the ADRs.
Two examples among many: `CLAUDE.md:5–11` opens with the Windows-symlink argument for ADR 0003
D1, and `feature-lifecycle:94–97` argues why a red test comes first after already saying to
write one. Some of it earns its place. `upgrading-the-pi` gives the operator a reason the
session cannot run `apt`, and that reason decides cases the rule does not name. The rest
restates an ADR.

### What the field ships

- **`AGENTS.md` is "just standard Markdown"**, with no required fields and no schema, stewarded
  by the Agentic AI Foundation under the Linux Foundation and read by Codex, Jules, Copilot,
  Cursor, Aider, Zed and others [F1].
- **Claude Code's instruction files are markdown**, with YAML frontmatter only where the client
  defines a field: `paths:` on a rule, `name:` and `description:` on a skill [A1, A2].
- **Cursor's `.mdc` rules are markdown with YAML frontmatter** (`description`, `globs`,
  `alwaysApply`) [F2]. That is the same shape under another file name.
- **No vendor ships a non-markdown format for repository instruction files.** XML tags are
  Anthropic's advice for prompts "when your prompt mixes instructions, context, examples, and
  variable inputs" [A3]. An instruction file contains instructions and nothing else. The client
  supplies the boundary around it.

### What the vendors say about length

- Anthropic, `CLAUDE.md`: "target under 200 lines per CLAUDE.md file. Longer files consume more
  context and reduce adherence." It also says to "group related instructions under markdown
  headers and bullets", and that "the more specific and concise your instructions, the more
  consistently Claude follows them" [A1].
- Anthropic, skills: "Keep `SKILL.md` under 500 lines." "State what to do rather than narrating
  how or why." "Remove redundancy: Don't repeat information from the description." [A2] "Only
  add context Claude doesn't already have. Challenge each piece of information" [A4].
- Anthropic, prompting: "Providing context or motivation behind your instructions … can give
  Claude more information about your goals", and "Claude can generalize from the explanation".
  It also says to soften "CRITICAL: You MUST" to plain directives, because current models
  overtrigger on it [A3].
- OpenAI, Codex: "A short, accurate AGENTS.md is more useful than a long file full of vague
  rules"; add a rule "only after noticing repeated mistakes" [O1].

The vendors agree on concise, imperative and structured. They do not agree on zero rationale:
Anthropic's skills guide says to leave out the why, and its prompting guide says a reason helps
the model generalise. The two reconcile on **a reason only where it decides a case the
instruction does not name**.

### What is measured

- **Length does not measurably change adherence between 25 and 500 lines.** McMillan's
  factorial study ran 1,650 Claude Code sessions (Sonnet 4.6, with Opus 4.6 as a cross-check)
  and found no detectable effect of file size, instruction position, splitting across files, or
  a contradicting second file. The size and conflict nulls carry affirmative Bayes factors
  (BF10 0.05–0.10). The largest effect was **within the session**: about 5.6% lower odds of
  compliance per generated function. The paper's practical advice is hooks and CI checks, not
  restructuring [S1].
- **Context files raise cost and do not raise success.** Gloaguen et al. measured inference
  cost up over 20% with no general gain in resolve rate. Instructions in the files are followed,
  but "repository overviews … are not helpful" [S2]. Khatri found no measurable correctness
  effect on Claude Code or Codex, bounded at 10–15 points [S3].
- **Specific operational content is what helps.** Probe-and-refine guidance (which test, which
  module, which fixes broke things before) raised resolve rate from 28.3% to 33.0%. It did that
  by getting the agent to the right file, not by writing a better patch. Content and length were
  confounded [S4].
- **Efficiency gains are real and small.** A curated `AGENTS.md` cut median runtime by 28.6%
  and output tokens by 16.6% [S5]. ADR 0003 already cites this.
- **Format sensitivity shrinks with model size.** Plain text, markdown, JSON and YAML moved
  GPT-3.5 by up to 40% on one task, and GPT-4 was markedly more robust [S6]. No study measures
  format on a static repository instruction file.

**What this licenses.** Brevity buys tokens on every turn and fewer places for two statements to
drift. It does not buy obedience. Within the sizes this repository has, the measured answer to
adherence is the one ADR 0003 D5 already gave: a mechanism, not a better sentence.

## Decision

### D1 — Markdown stays the format, with frontmatter only where a client defines it

Every instruction file stays markdown. YAML frontmatter appears only for a field a client reads:
`paths:` on a rule, `name:` and `description:` on a skill. Structure is headings, bullets,
tables and fenced commands. Do not wrap sections in XML tags, and do not move rules into JSON,
YAML or TOML.

The answer to #380's first question is **"no change"**. Markdown is what `AGENTS.md` specifies
and what every client here reads natively. The evidence for XML concerns prompts that mix
instructions with inputs, and that is not what these files are.

### D2 — A path-scoped rule says how instruction text is written

A new `.claude/rules/instruction-files.md`, with `paths:` covering `AGENTS.md`, `CLAUDE.md`,
`.claude/rules/**` and `.claude/skills/**`, holds the writing rule. It loads exactly when one of
those files is opened and costs no always-on line. Its content:

1. One directive per sentence: what to do, not why.
2. **A reason is at most one clause, and only where it decides a case the directive does not
   name.** Any longer argument goes to `README.md` or an ADR, as a `→` pointer.
3. No history: no incident narrative, no dated reading, no "originally". Cite the issue or ADR
   by number.
4. No overview of what the code or a sibling file already says [S2]. No restatement of the
   skill's own `description`, or of anything the client loads already [A2].
5. Plain imperatives, bold where a rule must not be missed. Never "CRITICAL" or "MUST" in
   capitals [A3].
6. Prose lines wrap at 90 characters, so a line count measures what it claims to (D3).

`AGENTS.md`, *Where a new rule goes*, gains one line pointing at it. Other agents read the rule
file directly, as `AGENTS.md` already tells them to for `.claude/rules/`.

### D3 — The gauge covers every instruction file, and counts honestly

`scripts/check_instructions.py` extends ADR 0009 D6's gauge:

1. **Every skill and every rule is printed with its headroom**, as the always-on files already
   are.
2. **Per-file ceilings use the vendor numbers**: 500 lines for a `SKILL.md` body [A2], and 200
   for a rule, the `CLAUDE.md` target [A1], because an unscoped rule loads like one.
3. **A combined on-demand ceiling** over all skills and rules is set by the trims in D4, not
   here, from the measured total rounded up to the next fifty. ADR 0009 D6 gives the reason: a
   ceiling set before the trim is either slack or red on arrival.
4. **A prose line over 90 characters fails the check**, outside fenced code and tables. It is
   the one assertion here that turns D2 into a mechanism, and it closes the gap where a line
   ceiling is met by longer lines.

### D4 — The findings are applied to the files, in follow-ups under #380

The ADR's own pull request rewrites nothing. Each change is filed with `--parent 380`, and they
land in this order:

1. **The writing rule** (#391). Add `.claude/rules/instruction-files.md` (D2) and the pointer line in
   `AGENTS.md`, making room inside the 270-line ceiling rather than raising it.
2. **The always-on trim** (#392). Apply D2 to `AGENTS.md` and `CLAUDE.md`. Move rationale such as
   `CLAUDE.md`'s symlink argument to ADR 0003 or `README.md`, and leave a pointer.
3. **The skills trim** (#393). Apply D2 to the five `SKILL.md` files and rewrap to 90 columns.
   `upgrading-the-pi` holds 46 of the 50 overlong prose lines.
4. **The rules trim** (#394). Apply D2 to the four path-scoped rules.
5. **The gauge** (#395). D3 lands last, once 2–4 have measured what the combined ceiling should be.

#380 closes when the last of these closes.

## Consequences

**Adherence is still not claimed.** McMillan's null covers 25–500 lines, and every file here is
inside that range. What D2–D4 promise is fewer tokens per turn once a skill is loaded, one
statement of each argument instead of two, and a gauge that sees the files where most of the
words are.

**A reason survives where it does work.** The rule is "a clause that decides a case", not "no
reasons". The `wpasupplicant` line in `upgrading-the-pi` stays, and the paragraph that repeats
an ADR's argument goes.

**The 90-column check reformats before it constrains.** Follow-up 3 rewraps `upgrading-the-pi`.
Rewrapping changes the line count but not the word count, so the trims report both.

## Alternatives considered

**XML-tagged sections** (`<rules>`, `<procedure>`). Rejected: Anthropic's XML advice is for
prompts that mix instructions with variable inputs [A3]. The `AGENTS.md` specification is plain
markdown [F1], and no study measures XML on a static instruction file. **Reopened by** a vendor
recommending XML for repository instruction files specifically, or a measured adherence
difference for them.

**Rules as structured data** (YAML, JSON or TOML, one record per rule). It is machine-checkable,
and no client reads it natively, so each would see the syntax as noise [S6]. What must hold is
already a hook or a check (ADR 0003 D5). **Reopened by** a client used here that consumes a
structured rule schema natively.

**Per-client files** (`.cursor/rules/*.mdc`, Copilot's `.instructions.md`). Rejected: they are
markdown with different frontmatter [F2], and `AGENTS.md` is the cross-tool file [F1]. A second
copy of every rule is what ADR 0003 D7 removes. **Reopened by** a client used here that cannot
read `AGENTS.md`.

**`uv`'s all-caps vocabulary** (`ALWAYS`, `NEVER`, `PREFER`, `AVOID`). Rejected: Anthropic
reports that current models overtrigger on emphatic capitals and advises plain directives [A3].
Bold imperatives already mark the rules here. **Reopened by** a rule here that is observably
missed while written as a plain imperative.

**No rationale at all.** Rejected: Anthropic's prompting guide says a reason lets the model
generalise [A3], and some reasons here decide cases the rule leaves open. **Reopened by** a
measured adherence comparison, of which none exists.

**HTML comments for maintainer notes**, which Claude Code strips before injection [A1].
Rejected: only Claude Code strips them, so every other agent pays for them, and
`README.md` and the ADRs already hold what a maintainer needs. **Reopened by** the `AGENTS.md`
specification adopting comment stripping.

**Count tokens, not lines.** Rejected for now: a tokenizer is model-specific and a new
dependency, and words or bytes track it closely enough to gauge. The vendor targets are in lines
[A1, A2], and D2's 90-column wrap makes lines honest. **Reopened by** a vendor stating its target
in tokens.

**An evaluation harness**, which Anthropic recommends for skills [A4]. Rejected: running agents
against tasks means paid model calls, and `AGENTS.md` forbids a test that calls a paid provider.
**Reopened by** a deliberate budget decision for agent evaluations, separate from the test
suite.

## Sources

- [A1] Anthropic, *How Claude remembers your project* — https://code.claude.com/docs/en/memory
- [A2] Anthropic, *Skills* — https://code.claude.com/docs/en/skills
- [A3] Anthropic, *Prompting best practices* —
  https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices
- [A4] Anthropic, *Skill authoring best practices* —
  https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices
- [O1] OpenAI, *Codex best practices* — https://developers.openai.com/codex/learn/best-practices
- [F1] *AGENTS.md* — https://agents.md/
- [F2] Cursor rules, `.mdc` format — https://forum.cursor.com/t/a-deep-dive-into-cursor-rules-0-45/60721
- [S1] McMillan, *Instruction Adherence in Coding Agent Configuration Files: A Factorial Study of
  Four File-Structure Variables*, 2026 — https://arxiv.org/abs/2605.10039
- [S2] Gloaguen et al., *Evaluating AGENTS.md: Are Repository-Level Context Files Helpful for
  Coding Agents?*, 2026 — https://arxiv.org/abs/2602.11988
- [S3] Khatri, *Do Context Files Help Coding Agents? A Two-Agent Ablation Study on Real
  Repositories*, 2026 — https://arxiv.org/abs/2607.27250
- [S4] Shepard and Albrecht, *Probe-and-Refine Tuning of Repository Guidance for Coding Agents*,
  2026 — https://arxiv.org/abs/2606.20512
- [S5] Lulla et al., *On the Impact of AGENTS.md Files on the Efficiency of AI Coding Agents*,
  2026 — https://arxiv.org/abs/2601.20404
- [S6] He et al., *Does Prompt Formatting Have Any Impact on LLM Performance?*, 2024 —
  https://arxiv.org/abs/2411.10541
