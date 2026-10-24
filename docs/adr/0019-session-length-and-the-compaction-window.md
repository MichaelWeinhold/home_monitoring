# 19. Development sessions compact at 200K and end with their issue, and a script measures where the tokens go

- **Status:** Proposed
- **Date:** 2026-10-24
- **Issue:** #397
- **Supersedes:** nothing. **ADR 0017 is unchanged**: instruction files stay markdown, are
  written to its rule, and are gauged by its check. This ADR is about the sessions that read
  them.

## Context

#397 asks "look how good i am using my tokens find improvements where i coud save tokens what
the SOTA ang goold standart and what the big companies are doing". The scope is the Claude Code
sessions that develop this repository. The briefing agent's own LLM calls are out of scope.

### What the sessions spent, measured on 2026-10-24

`scripts/token_usage.py` reads the session transcripts Claude Code keeps under
`~/.claude/projects/` for this checkout and its worktrees. They cover 2026-09-30 to 2026-10-24,
on 12 active days. Claude Code deletes transcripts older than 30 days.

| Measure | Value |
|---|---|
| Sessions | 97 |
| Model calls | 8,869 |
| Input read from cache | 1,324 M tokens (97.9 % of input) |
| Input written to cache | 28.7 M tokens |
| Output | 6.3 M tokens |
| Context per call | median 133 K, p90 283 K, max 551 K |
| Calls with more than 200 K of context | 23.8 % of calls, **44.1 % of input** |
| Ten largest sessions | **59.8 % of input**. Median session 30 calls, largest 845 |
| Models | `claude-opus-5` 5,734 calls, `claude-opus-5-5` 3,051 |

At list API prices this is **about $958, or $80 per active day**. Cache reads are 57 %, cache
writes 27 % and output 15 %. Anthropic puts the enterprise average at "$13 per developer per
active day", "below $30 per active day for 90% of users" [A1]. A subscription is not billed per
token. **Assumption:** list-price weights approximate how the plan's limits weigh the same
tokens.

**Caching already works**, so the cost is context carried per call times calls per session.
The script splits that context by what carried it into later calls:

| Source | Share of input |
|---|---|
| Base context, the first call of a session: system prompt, tools, skill and MCP listings, `AGENTS.md`, `CLAUDE.md`, memory (median 42 K) | 27.5 % |
| Shell output (`sed`, `cat`, `grep`, `gh`, test runs) | 13.6 % |
| Attachments: reminders, skill listings, invoked skills, file-change notices | 12.3 % |
| The agent's own tool inputs, mostly `Bash` commands (4.7 %) and `Write` bodies (2.6 %) | 8.6 % |
| Prompts and injected skill bodies | 4.0 % |
| `Read` results | 2.5 % |
| Unattributed: compaction summaries, retained thinking, the 4-characters-a-token estimate | 29.6 % |

The repository's own always-on instructions are about 3 K of the 42 K base, so about 2 % of
input. **No single source dominates. Every row grows with how long a session runs.**

Three habits explain the length:

- **Sessions span many issues.** The largest sessions carry 10 to 36 branch names. Peers
  switching the shared checkout inflate that count.
- **Nothing compacts before 967 K.** Opus 5 and 5.5 run a native 1M window, and Claude Code
  compacts those "at about 967K tokens by default" [A2]. 46 compactions happened in 97
  sessions, most of them run by hand.
- **Idle sessions are resumed.** 70 cache rebuilds after an idle hour wrote 9.9 M tokens, about
  9 % of the cost.

Two levers were simulated on the recorded calls:

| Lever | Input left |
|---|---|
| A fresh session every 100 calls | 64 % |
| A fresh session every 200 calls | 81 % |
| Compaction at 300 K, keeping the base plus 40 K | 65 % |
| Compaction at 200 K, keeping the base plus 40 K | 49 % |

Both simulations are upper bounds. They leave out the summarising request each compaction
sends, and any rework from detail the summary drops.

Three smaller levers were measured and are not worth a rule:

- Bash output past 10,000 characters is 1.1 % of input, and past 30,000 characters it is
  nothing. Claude Code already moves larger output to a file [A6].
- `docs/MANUAL_STEPS.md` reads are about 1 %.
- The switch from Opus 5 to Opus 5.5 already cut cache reads from $0.50 to $0.20 per million
  [A5].

### What the vendors ship

- **Anthropic:**
  - "Clear between tasks: Use `/clear` to start fresh when switching to unrelated work. Stale
    context wastes tokens on every subsequent message" [A1].
  - Unexpectedly high spend "usually traces back to long sessions that were never cleared or to
    Opus left as the default model" [A1].
  - The auto-compact window is a setting, `autoCompactWindow`, from 100 K to 1M, valid in a
    project file [A2, A3].
  - The other levers listed:
    - a smaller model for simple subagents;
    - hooks that filter test output;
    - deferring MCP tools;
    - keeping `CLAUDE.md` under 200 lines [A1].
  - Context engineering: "as the number of tokens in the context window increases, the model's
    ability to accurately recall information from that context decreases". Its remedies are
    compaction, clearing old tool results and sub-agents that return "1,000-2,000 tokens" [A4].
- **OpenAI Codex** exposes `model_auto_compact_token_limit` and a per-output
  `tool_output_token_limit` [O1]. A practitioner account reports Codex capping a 1M window at
  272 K effective [O2]. That figure comes from a secondary source.
- **Cursor** writes long tool outputs to files and loads MCP tools selectively. That cut total
  tokens by 46.9 % in runs that called an MCP tool [C1].

### What is measured

- **Input, not output, dominates agentic cost, even with caching.** "Accuracy often peaks at
  intermediate cost". Runs on one task vary up to 30× [S1].
- **Dropping old observations halves cost at an equal solve rate.** Observation masking matched
  or beat LLM summarisation with SWE-agent on SWE-bench Verified [S2].
- **Performance degrades as input grows, even on simple tasks**, across 18 models [S3].
- **A bare user story costs 29.7 % more tokens than a full specification** [S4]. The grooming
  skill already writes the full one.

## Decision

### D1 — `scripts/token_usage.py` is the measure, run on demand

The script reads local transcripts, so it stays out of the five checks, like
`check_issue_umbrellas.py` (ADR 0007, D9). Run it with `--since <date>` to compare a period
against this ADR's baseline. Its figures for tool output are estimates, at four characters a
token and 1,600 tokens an image. It reports the rest it cannot attribute as a row of its own.

### D2 — The project settings compact at 200 K

`.claude/settings.json` sets `"autoCompactWindow": 200000`. That is the lowest lever that
simulates near half, and it is the boundary Claude Code itself keeps for models without
extended context [A2]. It holds whatever a session decides, because it is a setting and not a
sentence (ADR 0003, D5). `scripts/check_instructions.py` asserts it beside the attribution keys.

### D3 — A session ends with its issue

`feature-lifecycle` step 7 gains one line. Once the merge is reported, the session asks the
operator for `/clear` before it starts another issue, so each issue begins at the base
context. This is what Anthropic's guidance names first [A1]. D2 catches the session that
continues anyway.

### D4 — Model and effort stay the operator's choice

No model or effort is pinned in the project settings. The baseline going forward is Opus 5.5
at its default `medium` effort [A2]. The measured price drop from Opus 5 has already happened.

## Follow-ups

Filed under #397:

1. The compaction window and its assertion (D2) (#424).
2. The `/clear` line in `feature-lifecycle` step 7 (D3) (#425).

#397 closes when both close.

## Consequences

**A compaction now happens inside a long issue.** It keeps the base, re-reads up to five recent
files and the invoked skills [A7], and summarises the rest. Detail the summary drops costs a
re-read. `/compact <focus>` at a natural break keeps what matters.

**The saving is unproven until re-measured.** D1 makes that a single command. Compare the
median context per call and the share of input above 200 K.

**The unattributed 29.6 % is not explained.** The script measures what it can, and names the
rest instead of folding it into another row.

## Alternatives considered

**Lower `bashOutputMaxChars`.** Rejected: all Bash output past 10,000 characters is 1.1 % of
input. **Reopened by** a measured period where it exceeds 5 %.

**A rule to read sections, not whole files.** Rejected: `Read` is 2.5 % of input and
`MANUAL_STEPS.md` about 1 %. ADR 0006 D10 already requires reads by revision. **Reopened by**
a single file's reads exceeding 2 % of input.

**Delegate verbose work to subagents** [A1, A4]. Rejected:
- each subagent pays the 42 K base again, at a five-minute cache lifetime [A8];
- no verbose operation here is large enough to repay that;
- this client spawns none unless the operator asks.

**Reopened by** a single operation type above 5 % of input.

**Sonnet 5.5 as the default model**, which halves every rate [A5]. Rejected as a repository
default: this repository holds the mailbox send gate, and model choice is the operator's.
**Reopened by** a plan limit that binds, or a measured comparison on this repository's issues.

**Trim the base context.** The repository's share is about 2 % of input, and ADR 0017 already
governs it. User-level MCP servers and skills are the operator's, shown by `/context` and
switched off in `/mcp`. **Reopened by** `/usage` attributing 10 % or more to one of them [A1].

**A tighter window, 150 K.** Rejected: it leaves little room above the 42 K base plus a skill
and a few reads, so it would compact mid-step. **Reopened by** a re-measurement under D2 that
still shows over 30 % of input above 150 K.

## Sources

- [A1] Anthropic, *Manage costs effectively* — https://code.claude.com/docs/en/costs
- [A2] Anthropic, *Model configuration* — https://code.claude.com/docs/en/model-config
- [A3] Anthropic, *Settings reference* — https://code.claude.com/docs/en/settings-reference
- [A4] Anthropic, *Effective context engineering for AI agents* —
  https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
- [A5] Anthropic, *Pricing* — https://platform.claude.com/docs/en/about-claude/pricing
- [A6] Anthropic, *Tools reference*, output limits —
  https://code.claude.com/docs/en/tools-reference
- [A7] Anthropic, *Explore the context window* —
  https://code.claude.com/docs/en/context-window
- [A8] Anthropic, *How Claude Code uses prompt caching* —
  https://code.claude.com/docs/en/prompt-caching
- [O1] OpenAI, *Codex configuration reference* —
  https://learn.chatgpt.com/docs/config-file/config-reference
- [O2] Vaughan, *The Context Window Gap: Why Codex CLI Caps GPT-5.6's Million-Token Window at
  272K*, 2026 —
  https://codex.danielvaughan.com/2026/07/20/context-window-gap-codex-cli-gpt56-advertised-vs-effective-budget-compaction-strategy/
- [C1] Cursor, *Dynamic context discovery*, 2026 —
  https://cursor.com/blog/dynamic-context-discovery
- [S1] Bai et al., *How Do AI Agents Spend Your Money? Analyzing and Predicting Token
  Consumption in Agentic Coding Tasks*, 2026 — https://arxiv.org/abs/2604.22750
- [S2] Lindenbauer et al., *The Complexity Trap: Simple Observation Masking Is as Efficient as
  LLM Summarization for Agent Context Management*, 2025 — https://arxiv.org/abs/2508.21433
- [S3] Chroma, *Context Rot: How Increasing Input Tokens Impacts LLM Performance*, 2025 —
  https://research.trychroma.com/context-rot
- [S4] Smékal, *Can your AI agent be cheaper? Investigating the effects of task specifications
  on token spend in agentic coding tasks*, 2026 — https://arxiv.org/abs/2608.25399
