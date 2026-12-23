# 41. The platform UI is a SvelteKit static app with shadcn-svelte, built in CI and committed beside its source

- **Status:** Proposed
- **Date:** 2026-12-23
- **Issue:** #810

In the context of a platform UI whose look the operator finds dated and whose development
they find clumsy, facing a choice between a prebuilt component stylesheet on today's HTMX
and Jinja and a single-page app with a component library and a build, we decided for a
SvelteKit `adapter-static` app with shadcn-svelte, built in CI and committed with a check
that rebuilds it, with Starlette left serving JSON, SSE and POST, and against Basecoat on
HTMX and Jinja, a Tailwind build under today's templates, today's Pico, a build on the Pi
and a release download, to achieve a component library whose log view stays within ADR
0005 D2's budget and a Pi that still updates by `git pull` alone, accepting a second
language, about 99 npm packages at build time, a committed build and six to seven times
the shipped bytes.

## Context

- **The operator finds the look dated and development clumsy, and accepts slower pages and
  more memory**, #582, running list item 18, quoted in #810.
- **The operator chose two finalists on 2026-12-23**, answering in the session: Basecoat's
  prebuilt CSS and Jinja templates on today's stack (A), and SvelteKit 3 `adapter-static`
  with shadcn-svelte, built in CI (C). The operator also said yes to the Pi measurements
  below.
- **Both finalists rebuilt the status page and `/logs` outside the repository**, with the
  same Starlette server, the same fake journal of 20 000 records and the same CSP
  `default-src 'self'`. Neither prototype is committed, as under ADR 0005.
- **Today's figures** are from #582, Stage 1: 58 MB RSS, 26 KB brotli shipped, `/` 36 ms,
  `/logs` 40 ms and `/monitor` 12 ms warm, and `platform.css` at 1,237 lines.

### The phone: the log view under ADR 0005 D2's harness

Chrome 390×844 at DPR 3, 4× CPU throttling, `/logs` fed 5000 records in batches of 100
against a 2000-row cap, three runs each; ADR 0005 D2's budget is 32 ms p95 per batch.

| Variant | p95 per batch | p50 |
|---|---:|---:|
| A with Basecoat's stylesheet blocked: today's markup, the control | 33–36 ms | |
| **A, Basecoat 1.5.1 in full** | **210–216 ms** | 195 ms |
| A, Basecoat pruned to the components the page uses (16 KB brotli) | 166–173 ms | |
| A, Basecoat with `content-visibility: auto` on each row | 75–79 ms | |
| A, Basecoat without its `html:has()` rules | 193–198 ms | |
| **C, shadcn-svelte** | **37–43 ms** | 33 ms |
| C with `content-visibility: auto` on each row | 35–39 ms | 31 ms |

**Basecoat costs six times today's log view, and nothing on our side brings it within the
budget.** Chrome's selector statistics put the cost in Basecoat's own selectors: it writes
them as `:is(…)` lists in the subject position, such as `:is(.field > select,
select.select) ::selection`, and Chrome files those under the universal bucket, so every
element is tested against about a thousand rules. Dropping the first rows on each batch
invalidates all their siblings. The stylesheet holds 2,567 rules with 1,081 `:is(`, 229
`:has(` and 115 `:where(`. Removing blocks of the stylesheet moved the cost in proportion
to what was removed, so no single component is responsible. Tailwind's utility classes,
which shadcn-svelte uses, land in the class bucket and cost nothing here.

### The Pi: serving, read on 2026-12-23

Each variant ran from `/tmp/ui-spike` with the deployment venv's Python, as `michi`, on
`127.0.0.1:8090`, at 20 fake records a second, timed with `curl` over loopback. The
tunnel adds the same to both, so these are measured on loopback.

| | A | C |
|---|---:|---:|
| RSS idle | 43.7 MB | 46.3 MB |
| RSS after 60 s with 3 tabs (6 SSE streams) | 49.1 MB | 46.7 MB |
| CPU over those 60 s | 1.21 core-s | 0.89 core-s |
| `/`, first and warm median | 1.5 ms, 1.3 ms | 2.4 ms, 1.6 ms |
| `/logs` or `/api/logs`, first and warm median | 13.0 ms, 3.0 ms | 2.3 ms, 2.2 ms |

**The Pi does not tell them apart**, as it did not under ADR 0005 D1. Both prototypes sit
below today's 58 MB since they carry no bus client, which today's UI does.

### The wire: shipped bytes, brotli, first load

| Page | Files | Total | JavaScript | CSS |
|---|---:|---:|---:|---:|
| A `/` | 11 | 51 KB | 23 KB | 27 KB |
| A `/logs` | 12 | 57 KB | 23 KB | 27 KB |
| C `/` | 19 | 165 KB | 104 KB | 13 KB |
| C `/logs` | 20 | 183 KB | 117 KB | 13 KB |

About 48 KB of C's figure is the Inter variable font, which D5 drops.

### The code

| | A | C |
|---|---|---|
| Own code for both pages | 12 files, 275 lines, and 55 server lines | 5 files, 289 lines, 134 lines of CSS, and 44 server lines |
| Library code in the tree | Basecoat's CSS and JS, vendored | 100 generated component files, 2,460 lines |
| A new page | a route, a template, Basecoat classes on the markup | a `+page.svelte`, a JSON route, `shadcn-svelte add` for a new component |
| Type-checked templates | no | `svelte-check`, TypeScript strict |

### Delivery: C's build, read on 2026-12-23

| Where | Step | Wall | Peak RSS of the largest process |
|---|---|---:|---:|
| Laptop, M-series | `npm ci`, warm cache | 3.7 s | 330 MB |
| Laptop | `vite build` | 3.4–4.0 s | 616–678 MB |
| Pi 5, Node 26.15.1 LTS | `npm ci --ignore-scripts`, cold cache | 21.1 s | 232 MB |
| Pi 5 | `vite build`, twice | 9.6–9.9 s | 600–609 MB |

`node_modules` is 147 MB on the laptop and 311 MB on the Pi; the build is 1.1 MB in 33
files. **Two builds from the same source are byte-identical once SvelteKit's
`version.name` is pinned**; left to its default, `Date.now()`, `index.html` and
`_app/version.json` differ. That held on the laptop; a macOS build against a Linux one is
not measured.

### The supply chain, read from the npm registry on 2026-12-23

The prototype's lockfile installs 99 packages from 19 direct ones, every one MIT, ISC,
Apache-2.0 or, for the font, OFL-1.1. All run at build time only, and what reaches the
browser is bundled from `svelte`, `@sveltejs/kit`, `bits-ui`, `svelte-sonner`,
`@lucide/svelte`, `cn` and `tailwind-variants`.

| Package | Publisher | Note |
|---|---|---|
| `svelte`, `@sveltejs/kit`, `adapter-static`, `vite-plugin-svelte` | the Svelte team | released this month |
| `vite`, `tailwindcss`, `@tailwindcss/vite`, `typescript` | Vite, Tailwind Labs, Microsoft | released this month |
| `bits-ui`, `shadcn-svelte` | one maintainer, huntabyte | the component layer; released this month |
| `svelte-sonner` | one maintainer | the toast; released November 2026 |
| `cn` | shadcn | an npm name from 2013, now shadcn's, replacing `clsx` and `tailwind-merge` |
| `mode-watcher`, `@internationalized/date`, `@fontsource-variable/inter` | | added by the generator; no page needs them |

### The CSP

**C keeps `default-src 'self'` with one hash.** SvelteKit writes its boot script inline
into `index.html`; the prototype's server reads that file at startup and allows the script
by its SHA-256 in `script-src`. Three generated components set inline `style`, which the
prototype moved into the stylesheet. SvelteKit's own route announcer still sets one, which
the browser blocks and reports in the console; a stylesheet rule gives it the same hiding.
A needed Basecoat's `data:` icons copied to files, since `img-src` falls back to `'self'`.

## Decision

### D1 — The platform UI's pages are a SvelteKit `adapter-static` app with shadcn-svelte

Starlette serves the built files, JSON, SSE and POST, and renders no page. It is the one
finalist that meets ADR 0005 D2's budget while giving the operator a component library,
and the operator accepted the bytes and memory that buys.

### D2 — The frontend's build output is committed beside its source

`git pull` stays the whole update under ADR 0001 D1. A promotion carries the build that
the pull request reviewed, and a rollback is a revert of that commit. SvelteKit's
`version.name` is pinned to a constant, so that a build depends on its source and lockfile
only.

### D3 — CI rebuilds the frontend and fails when it differs from the committed build

The Pi never runs Node or npm. A committed build that its source does not reproduce would
ship code nobody reviewed, so the check is what makes D2 safe. This replaces ADR 0005 D9,
whose measurement still holds: the Pi can build, at 10 s and 600 MB, and does not.

### D4 — The CSP stays `default-src 'self'` and allows SvelteKit's boot script by its hash

The app computes the hash from the built `index.html` when it starts, so it follows every
build. No `'unsafe-inline'` is added for scripts or styles, and the generated components
are edited to carry no inline `style`.

### D5 — Every npm package is a dependency under kit ADR 0009

`package.json` joins `[tool.agent-kit] manifests`, and each direct package answers the six
questions in the pull request that adds it. Packages no page needs are left out:
`mode-watcher`, `@internationalized/date` and the Inter font.

## Rejected alternatives

| Option | Why not | Reopens if |
|---|---|---|
| A: Basecoat's prebuilt CSS on HTMX and Jinja | its selectors put the log view at 210 ms p95 a batch against a 32 ms budget, and pruning or `content-visibility` brings it to 75 ms at best | a Basecoat release measures within 10% of the control on this harness |
| HTMX and Jinja with a Tailwind build and our own components | not prototyped; it fixes the look, leaves every component ours to write and still adds a build | D3's check cannot be made to hold, or npm packages are refused under D5 |
| Today's stack: HTMX, Jinja and Pico | the operator calls the look dated and development clumsy | the operator withdraws the request |
| React with shadcn/ui | not prototyped; the same build and supply chain as D1, with a larger runtime | shadcn-svelte or `bits-ui` stops being maintained |
| A release asset from CI, fetched by `install.sh` by its SHA-256 | a second download beside `git pull` on the install path | a macOS build and the CI build differ byte for byte, so D3 cannot pass from a laptop |
| A build on the Pi at install | Node on the Pi, and the npm registry on every release's critical path | never |
| NiceGUI | each client's state on the server over a websocket, against ADR 0005 D4's cursor resume | never |
| FastHTML with MonsterUI | MonsterUI loads Tailwind from a CDN, which the CSP refuses | it ships a prebuilt stylesheet |
| Reflex | compiles to a Node frontend anyway, behind a Python layer | never |
| daisyUI | CSS classes only, so it needs a Tailwind build and leaves every interactive component to us | a component library is no longer wanted |
| Franken UI | no release since 2026-01-18, eleven months when read | it is released again |
| Web Awesome | a heavy bundle of web components, and icons from a CDN by default | never |

## Consequences

- **Good:** the operator gets a component library: sidebar, table, select, popover,
  switch, toast, light and dark, and pages that look as current as the libraries do.
- **Good:** the pages are type-checked, by `svelte-check` under TypeScript strict, which
  Jinja templates never were.
- **Good:** the log view keeps ADR 0005 D2's cap and budget, and D2–D4 of that ADR carry
  over unchanged: the server projects, SSE resumes by the cursor.
- **Good:** the Pi changes nothing: RSS, CPU and page times are within noise of A's, and
  it runs no Node.
- **Bad:** a second language, Svelte with TypeScript, in a Python repository.
- **Bad:** about 99 npm packages at build time, three of the shipped ones from a single
  maintainer.
- **Bad:** 165–183 KB brotli on a first load, against 26 KB today.
- **Bad:** every template is rewritten, and the UI's routes split into pages and a JSON
  API.
- **Bad:** about 1 MB of build output in git, rewritten on each frontend change, and 2,460
  lines of generated components to own.
- **Bad:** the browser reports one blocked inline style, SvelteKit's route announcer, on
  every load.

## Confirmation

- D1: `.claude/rules/platform-ui.md`, with `paths:` on the frontend's directory, states
  the stack and the API split.
- D2: the frontend's config pins `version.name`; the rules file states it.
- D3: a `checks` job rebuilds the frontend and runs `git diff --exit-code` on the build.
- D4: a test asserts the CSP header carries `default-src 'self'`, one `sha256-` source
  matching the built boot script, and no `'unsafe-inline'`.
- D5: `kit / dependencies` reads `package.json` and requires each section.

## Follow-ups

1. Change ADR 0005 by `writing-an-adr`: delete D1 and D9, the Tailwind consequence and the
   SvelteKit alternative, and point their citations at this ADR (D1, D3).
2. Add the frontend scaffold, the pinned build, the CI rebuild check, `package.json` in
   `manifests` with a dependency section per package, and the rules file (D2, D3, D5).
3. Serve the JSON and SSE API beside today's pages, with the CSP hash and ADR 0005 D7's
   identity on every POST (D1, D4).
4. Rebuild the status page and `/logs` in the frontend, keeping ADR 0005 D2–D4 (D1).
5. Rebuild `/monitor`, the boot history and the config pages, then remove Jinja, HTMX and
   Pico (D1).

## Sources

Read on 2026-12-23.

- Ronan Berder, [Basecoat](https://basecoatui.com/), basecoat-css 1.5.1, 2026-12-23.
- Hunter Johnston, [shadcn-svelte](https://shadcn-svelte.com/), 1.8.2, 2026-11-25.
- Svelte team, [adapter-static](https://svelte.dev/docs/kit/adapter-static), 4.0.2,
  2026-12-22.
- Svelte team, [Configuration:
  `version`](https://svelte.dev/docs/kit/configuration#version), SvelteKit 3.7.0,
  2026-12-22.
- Chrome DevTools, [Selector
  stats](https://developer.chrome.com/docs/devtools/performance/selector-stats), read with
  Chrome's `blink.debug` trace category.
- Node.js, [v26.15.1 release, SHASUMS256](https://nodejs.org/dist/v26.15.1/), 2026-12-17.
- npm registry, `npm view` for each direct package of the prototype, as in the table
  above.
