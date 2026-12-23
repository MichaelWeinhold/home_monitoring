# 42. A UI session reads pinned copies of four outside guides, named by the platform-ui rule

- **Status:** Accepted
- **Date:** 2026-12-23
- **Issue:** #833

In the context of agents about to build the platform UI that ADR 41 chose, facing models
that learned mostly from older and average web code and outside skills that deliver
themselves through `npx …@latest`, we decided for byte-identical copies of four sources,
each pinned to a full commit SHA under `docs/reference/ui/` and named by
`.claude/rules/platform-ui.md`, and against installing those skills, plugins and MCP
servers as they ship, against Anthropic's `frontend-design`, `web-quality-skills` and
community Tailwind skills, and against the model alone, to achieve current guidance that
a session reads offline and a reviewer can diff, accepting about 200 KB of copied
Markdown that goes stale until a pull request moves its pin, and guides that disagree
with each other in places.

## Context

- **The operator's reason is that a model trains mostly on mediocre and older web code**,
  #833, *Original request*, 2026-12-23.
- **Every candidate that ships as a plugin or skill runs unpinned npm code**, read in each
  repository on 2026-12-23. `modern-web-guidance`'s skill calls itself "MANDATORY: Execute
  FIRST for all HTML/CSS and clientside JS tasks" and runs
  `npx -y modern-web-guidance@latest search`, a CLI that is only on npm, not in the
  repository. Svelte's Claude plugin starts `npx -y @sveltejs/mcp` from `.mcp.json`.
  shadcn-svelte's skill grants itself `Bash(npx shadcn-svelte@latest *)` in
  `allowed-tools`.
- **ADR 0031 D3 holds an outside revision by a full commit SHA**, never a branch or a tag,
  and the issue's assumption is that a skill is pinned and read in full before it comes
  in.
- **A copied skill under `.claude/skills/` fails `scripts/check_instructions.py`**, read
  on `origin/main` at `915f3f9`. The repository's own skills and scoped rules are 610
  lines of a 1,000-line ceiling. The shadcn-svelte and Svelte skills add 427 more, and
  their prose is not wrapped at 90.
- **`modern-web-guidance`'s guides are about 300,000 words in 17 categories**, from the
  repository at `f86bda7`. They cover plain HTML, CSS and JavaScript at Baseline Widely
  available, and point at each other with `npx … retrieve "<id>"`. Too much to read in
  full, so only a subset can meet the issue's assumption.
- **The operator's user-level skills include a React `shadcn-ui` skill**, read in
  `~/.claude/skills/` on 2026-12-23. A session working on the Svelte UI can load it by
  its description.

### The candidates, read on 2026-12-23

| Source | Pin | Last change | Licence | Reaches a session as |
|---|---|---|---|---|
| `GoogleChrome/modern-web-guidance` | `f86bda736bdb4cf7391e097b74adb0c2c8b700d0` | 2026-12-14, npm 1.0.5, weekly since 2026-11-10 | Apache-2.0 | plugin and skill, guides through `npx …@latest` |
| `GoogleChrome/modern-web-guidance-src` | `c51a67c728c91a5ae30a541af1c99cfc36ed8673` | 2026-12-22 | Apache-2.0 | none: the guides' authoring and eval source |
| `sveltejs/ai-tools`, `svelte-core-bestpractices` | `32e081d9b0e5f444bbdfda1cdad6a67a57275692` | 2026-12-14 | MIT | static skill, 7.6 KB plus 30 KB of references |
| `sveltejs/ai-tools`, Claude plugin | as above | as above | MIT | plugin: MCP server, LSP, an agent with `acceptEdits` |
| `huntabyte/shadcn-svelte`, `skills/shadcn-svelte` | `bca34ee5996de4a66df8be376961b09a1d95cdb2` | 2026-12-16 | MIT | skill with `allowed-tools` for the CLI at `@latest` |
| `vercel-labs/web-interface-guidelines`, `command.md` | `434b7f91364665f2f733b310ec54809bf8f37937` | 2026-10-05 | MIT | one review checklist, 8 KB |
| `anthropics/skills`, `frontend-design` | `719bc4d770751e89b8937629f83a2f87bcdef070` | 2026-12-22 | Apache-2.0 | static skill on distinctive visual design |
| `addyosmani/web-quality-skills` | `afa8da942115f2961fdbfa80807ea0b232ff6c00` | 2026-08-24 | MIT | six skills on Lighthouse audits, SEO included |
| Tailwind CSS | none | — | — | no official skill; community ones only |

The copy of `command.md` in `vercel-labs/agent-skills` at `18e8440` is byte-identical to
the pin above, SHA-256 `d246b026…0e234`.

### The trial: the status page of ADR 41's prototype C

The prototype is not in the repository; it was copied from the earlier session's
scratchpad, and only `src/routes/+page.svelte`, `src/app.html` and `layout.css` changed.
The diff is in this ADR's pull request. Three files, 79 lines added and 35 removed.

| What changed | Which guide asked for it |
|---|---|
| `$state.raw` for the status, which the stream replaces whole | Svelte |
| `text-amber-600` became a `--warning` token in `@theme inline` | shadcn-svelte |
| `space-x-1` became `flex gap-1` | shadcn-svelte |
| Skeletons while no status has arrived, instead of three tiles reading 0 | shadcn-svelte, Vercel |
| `tabular-nums` on counts, uptimes and times | Vercel |
| A hardcoded "just now" became `<time>` with `Intl.RelativeTimeFormat` | Vercel |
| A failed unit action shows `toast.error`, not success | Vercel |
| Card titles hold an `<h2>`, since `Card.Title` renders a `<div>` | modern-web-guidance |
| A page `<title>`, which no page had | modern-web-guidance |
| `scope="col"`, the table named by its heading, each verb button named with its unit | modern-web-guidance |
| The services list became a `<ul>`; the tiles stack under a container query | modern-web-guidance |
| `<meta name="color-scheme">`, and `color-scheme` on `:root` and `.dark` | modern-web-guidance |

- **`svelte-check` went from 7 errors to 1** and `vite build` passed before and after.
  Six of the errors were the page's `#lib/api` import without `.js`, which `svelte-check`
  found rather than a guide. The one left is the same import in `/logs`, not part of the
  trial.
- **The guides found what the prototype left undone.** Stop and restart act without a
  confirmation; shadcn-svelte and Vercel both ask for an `AlertDialog`. The table's
  scroll container is not a focusable, named region; changing that needs the generated
  `Table` component.
- **The guides disagree, and the trial showed where.** shadcn-svelte prescribes
  `mode-watcher`, which ADR 41 D5 leaves out. `modern-web-guidance` prescribes native
  `<dialog>` and popover where `bits-ui` already draws them. Vercel asks for Title Case.
- **The generated `sidebar-menu-button.svelte` uses `{@const}`**, which Svelte 5.57 warns
  is deprecated in runes mode, so shadcn-svelte 1.8.2's output trails the Svelte guide.

## Decision

### D1 — An outside UI guide is a byte-identical copy under `docs/reference/ui/`, pinned to a full commit SHA

Each source gets `docs/reference/ui/<owner>-<repository>/` holding the copied files at
their own paths and the source's licence. `docs/reference/ui/sources.toml` names each
file's repository, commit and SHA-256, and a test holds every copy to its hash. A pin
moves in a pull request that shows the copies' diff, which is read in full. The copies
stay out of `.claude/skills/`, so the client loads none of their `allowed-tools` and the
instruction ceiling holds.

### D2 — shadcn-svelte's own skill at `bca34ee` is the guide for components and styling

The copy is `SKILL.md`, `rules/` with its four files, `customization.md` and `cli.md`.
The CLI runs at the version `package-lock.json` holds, never at `@latest`. ADR 41 wins
where they differ: no `mode-watcher`, and no inline `style`. It is the library's own
guide, three weeks old, and it caught three of the trial's twelve changes.

### D3 — Svelte's `svelte-core-bestpractices` at `32e081d` is the guide for runes and components

The copy is `SKILL.md` and its nine `references/` files. No Svelte plugin, MCP server,
LSP or file-editing agent comes in; `svelte-check` under ADR 41 D6 holds what the MCP
server's autofixer would. It is written by the Svelte team for Svelte 5 and the copy is
38 KB.

### D4 — Eight `modern-web-guidance` guides at `f86bda7` are the guide for HTML, CSS and accessibility

The copy is `accessibility/accessibility.md`, `accessibility/respect-os-text-scale.md`,
`visual-design/color.md`, `visual-design/typography.md`, `visual-design/dark-mode.md`,
`visual-design/browser-ui-theming.md`, `css/responsive-design.md` and
`ui-atoms/responsive-table.md`, 96 KB. A guide the copy lacks is added by a pull request,
never fetched with `npx`. Where a guide prescribes a native element and a shadcn-svelte
component exists, the component is used and checked against the guide's requirements.
It is the browsers' and MDN's guidance, and it caught five of the trial's twelve changes.

### D5 — Vercel's `command.md` at `434b7f9` is the review run over a page before its pull request

The review reports `file:line` findings and fixes them before the push. Sentence case
replaces its Title Case, and its React-only items are skipped. It is one short checklist
and caught what the others missed: number alignment, `Intl` dates, the failure path.

### D6 — `.claude/rules/platform-ui.md` names which copy to read for what, and which wins

The rule is scoped to the frontend's directory, so it loads when a page is read. It
names D2–D4's copies by task, D5's review before a pull request, and this order on a
conflict: this repository's rules and ADRs, then shadcn-svelte, then Svelte, then
`modern-web-guidance`, then Vercel. It names the Svelte copy over the React `shadcn-ui`
skill. A rule file is the place an agent rule goes, and ADR 41 D1 already puts the stack
there.

## Rejected alternatives

| Option | Why not | Reopens if |
|---|---|---|
| `modern-web-guidance` as its skill or plugin ships | it runs `npx -y modern-web-guidance@latest`, unpinned and unread, on every HTML or CSS task | it ships an offline mode pinned by version, or its guides become an npm package under kit ADR 0009 |
| `modern-web-guidance-src` | the authoring and eval source of the same guides; nothing in it reaches a session | never |
| The whole `modern-web-guidance` corpus copied | about 300,000 words, far beyond what can be read in full, and mostly not about this UI | a page needs a category the eight guides lack, which is then added alone |
| Svelte's Claude plugin with `@sveltejs/mcp` | an unpinned `npx` server of 40 MB and an agent that edits without asking | `svelte-check` misses errors the autofixer catches; the server then comes in pinned under kit ADR 0009 |
| The copied skills under `.claude/skills/` | they fail the 90-column check, push the on-demand total to 1,037 of 1,000, and bring `allowed-tools` | the instruction check exempts vendored skills by a list in the repository |
| Anthropic's `frontend-design` | it aims at distinctive, presentation-first pages, against an operator's dashboard on shadcn tokens | a page is meant to be shown rather than used |
| `addyosmani/web-quality-skills` | four months without a change, overlapping D4, and SEO, which a tailnet UI does not need | it resumes and `modern-web-guidance` stops |
| A community Tailwind 4 skill | none is from Tailwind Labs, and shadcn-svelte's styling rules cover the classes this UI uses | Tailwind Labs publishes one |
| Vercel's `react-best-practices` | React only | never |
| `svelte.dev/llms-small.txt` and `bits-ui.com/llms.txt` copied | whole documentation sets, where D3 holds the practices a session gets wrong | a session misuses a Svelte or Bits UI API that D2 and D3 do not cover |
| Chrome DevTools MCP or Lighthouse as a tool | a browser and a server to install for a page or two | a page needs an automated accessibility or performance audit |
| Skills installed per user from a marketplace | unpinned, invisible to the repository and different in each session | never |
| The model alone | the operator's stated reason for this issue | never |

## Consequences

- **Good:** a session reads current guidance from the Svelte, shadcn-svelte, browser and
  MDN teams without running a line of outside code.
- **Good:** every copy is diffable and held by its hash, so an outside change reaches a
  session only through a pull request that shows it.
- **Good:** the trial found a missing page title, fake headings, ambiguous button names,
  a misleading zero while loading and a success toast on failure.
- **Bad:** about 200 KB of Markdown to own, and it goes stale until someone moves a pin;
  nothing bumps it as Dependabot bumps a package.
- **Bad:** the guides disagree in places, and D6's order has to settle each case.
- **Bad:** a session reads more before a page: D6's rule names up to three copies for one
  task.
- **Bad:** the copies carry instructions to run `npx …@latest`, which only D6's rule
  overrides.

## Confirmation

- D1: a test holds each file under `docs/reference/ui/` to its SHA-256 in
  `sources.toml`, and fails on a file there that the manifest does not name.
- D2–D5: `.claude/rules/platform-ui.md` names each copy, its pin and what it is read for.
- D6: `.claude/rules/platform-ui.md` states the conflict order and the review before a
  pull request.

## Follow-ups

1. Copy D2–D5's files at their pins with their licences, `sources.toml` and the test
   that holds them (D1–D5).
2. Add the reading order, the conflict order and the review to
   `.claude/rules/platform-ui.md`, which #835 creates (D6).

## Sources

Read on 2026-12-23.

- Google Chrome,
  [modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance),
  `f86bda7`, 2026-12-14.
- Google Chrome,
  [modern-web-guidance-src](https://github.com/GoogleChrome/modern-web-guidance-src),
  `c51a67c`, 2026-12-22.
- Svelte team, [ai-tools](https://github.com/sveltejs/ai-tools), `32e081d`, 2026-12-14.
- Hunter Johnston, [shadcn-svelte](https://github.com/huntabyte/shadcn-svelte),
  `skills/shadcn-svelte`, `bca34ee`, 2026-12-16.
- Vercel Labs,
  [web-interface-guidelines](https://github.com/vercel-labs/web-interface-guidelines),
  `434b7f9`, 2026-10-05.
- Vercel Labs, [agent-skills](https://github.com/vercel-labs/agent-skills), `18e8440`,
  2026-12-11.
- Anthropic, [skills](https://github.com/anthropics/skills), `frontend-design`,
  `719bc4d`, 2026-12-22.
- Addy Osmani,
  [web-quality-skills](https://github.com/addyosmani/web-quality-skills), `afa8da9`,
  2026-08-24.
- Svelte team, [Docs for LLMs](https://svelte.dev/docs/llms), 2026-12-23.
- npm registry, `modern-web-guidance` 1.0.5 and `@sveltejs/mcp` 0.1.31, 2026-12-23.
