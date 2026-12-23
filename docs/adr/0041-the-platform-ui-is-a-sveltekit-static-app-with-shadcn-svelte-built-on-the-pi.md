# 41. The platform UI is a SvelteKit static app with shadcn-svelte in TypeScript, built on the Pi at install

- **Status:** Proposed
- **Date:** 2026-12-23
- **Issue:** #810

In the context of a platform UI whose look the operator finds dated and whose development
they find clumsy, facing a choice between a prebuilt component stylesheet on today's HTMX
and Jinja and a single-page app with a component library and a build, we decided for a
SvelteKit `adapter-static` app with shadcn-svelte in TypeScript, built on the Pi by
`install.sh` with a pinned Node runtime and type-checked in CI, with Starlette left
serving JSON, SSE and POST, and against Basecoat on HTMX and Jinja, a Tailwind build under
today's templates, today's Pico, a committed build and a release download, to achieve a
component library whose log view stays within ADR 0005 D2's budget and a Pi that updates
by `git pull` and `install.sh` with nothing generated in git, accepting a second language,
about 99 npm packages, Node on the Pi, the npm registry on the install path and six to
seven times the shipped bytes.

## Context

- **The operator finds the look dated and development clumsy, and accepts slower pages and
  more memory**, #582, running list item 18, quoted in #810.
- **The operator chose two finalists on 2026-12-23**, answering in the session: Basecoat's
  prebuilt CSS and Jinja templates on today's stack (A), and SvelteKit 3 `adapter-static`
  with shadcn-svelte, built in CI (C). The operator also said yes to the Pi measurements
  below.
- **The operator accepted C on 2026-12-23, with Svelte and TypeScript, and chose the build
  on the Pi**, in the session: "i accept case C and that it uses svelt and typescritp", "i
  wanna have the build on the pi".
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

**The Pi does not tell them apart**, as it did not when #8 measured today's stack. Both
prototypes sit below today's 58 MB since they carry no bus client, which today's UI does.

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

**C keeps `default-src 'self'` with one hash per page.** SvelteKit prerenders each route
as its own HTML file, `index.html`, `logs.html` and so on, each with its own inline boot
script. `home_platform.ui.frontend` reads every built page when the app starts and allows
each boot script by its SHA-256 in `script-src`, as #838 made it. Three generated
components set inline `style`, which the prototype moved into the stylesheet. SvelteKit's
own route announcer still sets one, which the browser blocks and reports in the console; a
stylesheet rule gives it the same hiding. A needed Basecoat's `data:` icons copied to
files, since `img-src` falls back to `'self'`.

## Decision

### D1 — The platform UI's pages are a SvelteKit `adapter-static` app with shadcn-svelte

The pages are Svelte with TypeScript in strict mode. Starlette serves the built files,
JSON, SSE and POST, and renders no page. It is the one finalist that meets ADR 0005 D2's
budget while giving the operator a component library, and the operator accepted the bytes
and memory that buys.

### D2 — `install.sh` builds the frontend on the Pi from the committed source and lockfile

`git pull` and `install.sh` stay the whole update under ADR 0001 D1, and nothing generated
is committed. The build runs as the operator's login with `npm ci --ignore-scripts` and
`vite build`, into a fresh directory that replaces the served one only once it succeeds,
so a failed build fails the install and leaves the running UI as it was. The operator
chose it on 2026-12-23. It replaces #8's decision that the Pi does not build; the Pi
builds in about 31 s at 600 MB peak.

### D3 — The Pi's Node runtime is pinned by version and SHA-256 in the repository

`install.sh` fetches that tarball from nodejs.org, checks it against the committed hash
and unpacks it into a directory outside git, as `uv` manages the Pi's Python. No `apt`, no
NodeSource and no `sudo` take part. A new Node version is a commit, so the Pi stays
derivable from the tip of `production`.

### D5 — Every npm package is a dependency under kit ADR 0009

`package.json` joins `[tool.agent-kit] manifests`, and each direct package answers the six
questions in the pull request that adds it. Packages no page needs are left out:
`mode-watcher`, `@internationalized/date` and the Inter font.

### D6 — CI installs, type-checks and builds the frontend on every pull request

`npm ci`, `svelte-check` under TypeScript strict and `vite build` run as a `checks` job,
and CI commits nothing. A build the Pi would fail on is caught before a promotion, so D2's
install never discovers a type error.

### D7 — The CSP is `default-src 'self'` plus each built page's boot script by its hash

The app computes one SHA-256 per built page's boot script when it starts, so the policy
follows every build and every page added to it. No `'unsafe-inline'` is added for scripts
or styles, and the generated components are edited to carry no inline `style`.

## Rejected alternatives

| Option | Why not | Reopens if |
|---|---|---|
| A: Basecoat's prebuilt CSS on HTMX and Jinja | its selectors put the log view at 210 ms p95 a batch against a 32 ms budget, and pruning or `content-visibility` brings it to 75 ms at best | a Basecoat release measures within 10% of the control on this harness |
| HTMX and Jinja with a Tailwind build and our own components | not prototyped; it fixes the look, leaves every component ours to write and still adds a build | npm packages are refused under D5 |
| Today's stack: HTMX, Jinja and Pico | the operator calls the look dated and development clumsy | the operator withdraws the request |
| React with shadcn/ui | not prototyped; the same build and supply chain as D1, with a larger runtime | shadcn-svelte or `bits-ui` stops being maintained |
| A build in CI, committed beside its source and checked by a rebuild | proposed first; the operator chose the build on the Pi, which keeps generated files out of git | the Pi's build stops fitting its memory, or the registry's reachability fails installs |
| A release asset from CI, fetched by `install.sh` by its SHA-256 | an artifact store to keep beside `git pull`, for a build the Pi can run itself | as the row above |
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
- **Good:** serving changes nothing on the Pi: RSS, CPU and page times are within noise of
  A's.
- **Good:** nothing generated is in git, and a rollback of the commit rebuilds the old UI.
- **Bad:** a second language, Svelte with TypeScript, in a Python repository.
- **Bad:** about 99 npm packages at build time, three of the shipped ones from a single
  maintainer.
- **Bad:** 165–183 KB brotli on a first load, against 26 KB today.
- **Bad:** every template is rewritten, and the UI's routes split into pages and a JSON
  API.
- **Bad:** Node on the Pi, about 200 MB unpacked plus 311 MB of `node_modules`, and an
  install about 31 s longer at 600 MB peak.
- **Bad:** an install needs nodejs.org and registry.npmjs.org reachable whenever the Node
  pin or the lockfile changes.
- **Bad:** 2,460 lines of generated components to own.
- **Bad:** the browser reports one blocked inline style, SvelteKit's route announcer, on
  every load.

## Confirmation

- D1: `.claude/rules/platform-ui.md`, with `paths:` on the frontend's directory, states
  the stack, TypeScript strict and the API split.
- D2: `install.sh` runs the build; `docs/manual-steps/platform-ui.md` states where it
  lands and how a failed one is left.
- D3: the pinned version and hash are committed, and `install.sh` refuses a tarball whose
  hash differs.
- D5: `kit / dependencies` reads `package.json` and requires each section.
- D6: a `checks` job runs `npm ci`, `svelte-check` and `vite build`.
- D7: a test asserts the CSP header carries `default-src 'self'`, one `sha256-` source per
  built page matching its boot script, and no `'unsafe-inline'`.

## Follow-ups

1. Change ADR 0005 by `writing-an-adr`: delete D1 and D9, the Tailwind consequence and the
   SvelteKit alternative, and point their citations at this ADR (D1, D2).
2. Add the frontend scaffold in TypeScript strict, `package.json` in `manifests` with a
   dependency section per package, the CI job and the rules file (D1, D5, D6).
3. Pin Node and build the frontend in `install.sh`, with its manual steps (D2, D3).
4. Serve the JSON and SSE API beside today's pages, with the CSP hash and ADR 0005 D7's
   identity on every POST (D1, D7).
5. Rebuild the status page and `/logs` in the frontend, keeping ADR 0005 D2–D4 (D1).
6. Rebuild `/monitor`, the boot history and the config pages, then remove Jinja, HTMX and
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
