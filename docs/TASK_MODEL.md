# Task model

How tasks are organised is still to be decided. This file is where that decision
goes, and this is the shape the code is holding open for it.

## Interim model

None of it is in the code today. The `TaskStore` port, the `Task` model and the `tasks`
table are the design in `docs/ARCHITECTURE.md`, and `SqliteTaskStore` is P2 in
`docs/ROADMAP.md`; git keeps the P0 port and table, deleted while the MVP is all that
runs (#965). The fields are deliberately generic — enough to be
useful, loose enough not to constrain the real system.

| Field | Type | Notes |
|---|---|---|
| `id` | str | ULID |
| `title` | str | Short, imperative |
| `notes` | str | Free text; extraction puts context here |
| `due_at` | datetime? | Drives the deadline section of the briefing |
| `priority` | int | 0–100 |
| `project` | str? | Your grouping concept, whatever it turns out to be |
| `tags` | list[str] | |
| `status` | enum | `open` / `done` / `snoozed` / `dropped` |
| `source_ref` | str? | → `Signal.id`, powers `/why` |
| `created_at`, `updated_at` | datetime | |

## What to fill in

When you're ready, answer these and the adapter follows:

1. **Where do tasks live?** Local SQLite, Todoist, Notion, Obsidian, Jira, Google
   Tasks, or something you built. This decides which adapter gets written.
2. **What is your grouping unit?** `project` is a placeholder. If you think in
   areas, contexts, GTD-style next-actions, or per-client buckets, say so — it
   changes the field, not the architecture.
3. **How do priorities work?** A 0–100 int, an Eisenhower quadrant, or derived
   entirely from `due_at`?
4. **What makes a task worth creating?** Right now: any actionable mail. If your
   system has an inbox/triage step of its own, extraction should target that
   instead of creating tasks directly.
5. **Recurring tasks?** Not modelled. If your system has them, the store needs a
   recurrence field and the reconciliation step needs to not duplicate them.

## Why the port matters

The pipeline calls `TaskStore.create()` and never knows what is behind it. Moving
from SQLite to Todoist is one new adapter class plus `backend = "todoist"` in
`config.toml`. The extraction prompt and the reconciliation logic are untouched.

If your system turns out to need a richer `Task` than the table above, the change
is: extend the dataclass, extend the extraction JSON schema, extend the adapters.
Still no pipeline change.
