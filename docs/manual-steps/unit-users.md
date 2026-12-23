# One user and one state directory per unit

- [x] **Moved on 2026-10-29, in the promotion of `fe85555`.** Nine unit users exist,
      `journal-archive` among them since #888. Each writes at most its own state directory,
      or the journal archive for `journal-archive`, and polkit's grant is `platform-ui`'s.
      → #498 for how; #601, the promotion of `fe85555` on 2026-10-29, for the run.
