---
paths:
  - "frontend/**"
---

# The platform UI's frontend

## The stack

- **Write a page in Svelte 5 with runes and TypeScript strict**, on SvelteKit
  `adapter-static` with shadcn-svelte and Tailwind 4. → ADR 41, D1.
- **Fetch a page's data from Starlette's JSON and SSE routes, and send an action as a
  POST.** Starlette serves the built files and renders no page. → ADR 41, D1.
- Import from `src/lib` through the `#lib/…` alias, with the `.js` extension.
- Keep `version.name` in `vite.config.ts` a fixed string, so two builds of one commit are
  byte-identical. → ADR 41, *Delivery*.
- **Keep every inline `style` out**, of `app.html` and of a generated component alike; the
  CSP allows none. → ADR 41, D7.
- Follow the OS for dark mode, through `prefers-color-scheme` in `layout.css`, with no
  `.dark` class. Leave out `mode-watcher`, `@internationalized/date` and any web font.
  → ADR 41, D5.
- Add a package only with its `## Dependency:` section; `kit / dependencies` reads
  `package.json`. → kit ADR 0009, D1.

## Code style

`CLAUDE.md`'s raw-code rule under *Tooling* and its `object` payload rule hold for
TypeScript and Svelte as for Python.

- **Write raw code: no comments**, and strip them from what `shadcn-svelte add` writes.
- **Type every value concretely, never `any`**; take a JSON response in as `unknown` and
  narrow it with a type guard where it is fetched.
- Keep `strict` in `tsconfig.json`; `npm run check` fails on a warning as on an error.

## The checks

The `## Tooling` block in `CLAUDE.md` installs, type-checks and builds `frontend/` with
its last three lines, so the pre-push hook, the merge gate and the `check` job run them.
→ ADR 0044, D2.

`frontend/.node-version` holds the Node version CI and the Pi build with, and
`frontend/.node-sha256` the SHA-256 of its `linux-arm64.tar.xz`, which `install.sh`
checks. **Change both in one commit**, the hash taken from that release's
`SHASUMS256.txt` once `gpgv` accepts its `.sig` against nodejs/release-keys'
`gpg-only-active-keys/pubring.kbx`. → ADR 41, D3.

## The guides to read

Read the pinned copy for the task before writing a page. → ADR 42, D1–D3.

| Task | Read under `docs/reference/ui/` | Pin |
|---|---|---|
| components, styling, the CLI | `huntabyte-shadcn-svelte/skills/shadcn-svelte/`: `SKILL.md`, `rules/`, `customization.md`, `cli.md` | `bca34ee` |
| runes, props, effects, snippets | `sveltejs-ai-tools/tools/skills/svelte-core-bestpractices/`: `SKILL.md`, `references/` | `32e081d` |

- **Follow the `building-a-web-page` skill for HTML, CSS, accessibility, colour, type,
  dark mode, layout and tables, and for the review before a pull request.** Write
  sentence case where its review asks for Title Case. → kit ADR 0024.
- Read the Svelte copies over the user-level React `shadcn-ui` skill. → ADR 42, D6.

**Settle a conflict in this order**: this repository's rules and ADRs, then
shadcn-svelte, then Svelte, then the skill's guides in its own order. → ADR 42, D6.

## Where a copy says otherwise

These override the copies:

- Run the CLI as `npx shadcn-svelte` in `frontend/`, at the version
  `package-lock.json` holds, never `@latest`. → ADR 42, D2.
- Read only the pinned copies, never `shadcn-svelte.com/docs/components/<name>.md`.
- Add a stack guide the copies lack by a pull request under ADR 42, D1.
- Leave out Lighthouse and the Chrome DevTools MCP server, which ADR 42 rejected.
