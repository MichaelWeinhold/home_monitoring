# GitHub

**State.** `main` and `production` are protected by **repository rulesets**, configured
through the API and readable back with `gh api repos/:owner/:repo/rulesets` (ids `21996072`
and `21996108`). Nobody bypasses either, the owner included.

| Rule | `main` | `production` |
|---|---|---|
| Direct push blocked (PR required) | yes | yes |
| Required status `local / merge-gate`, from any source | yes | no |
| Required checks: every name in `required-checks` in `pyproject.toml` | no | yes |
| Branch must be up to date before merge | yes | yes |
| Force-push blocked | yes | yes |
| Branch deletion blocked | yes | yes |
| Conversations must be resolved | yes | yes |
| Stale approvals dismissed on new push | yes | yes |
| Linear history required | yes | **no** |
| Merge methods offered | squash, rebase | merge commit only |
| Required approvals | 0 | 0 |
| `require_extra_approval_for_unattributed_changes` | `false` | `false` |

- `main` requires the status `scripts/merge_gate.py` posts on the head it ran on, with no
  `integration_id`, since a user's token posts it from no app. → ADR 0044, D1; kit ADR
  0021, D3.
- `production`'s six required checks are reported by the GitHub Actions app
  (`integration_id` 15368); `closing-references` is the job id in `pr-closes.yml` (#304),
  `dependencies` the job id in `pr-dependencies.yml` (kit ADR 0009, D1, #609), and
  `checks / host-files` is a job of its own in `checks.yml` rather than a step in `check`
  (ADR 0018 D5; #551, #924), which parses the sudoers allowlist too (ADR 0044, D3; #1001).
- Two account SSH keys remain, `macbook pro ssh` (this laptop's `~/.ssh/id_ed25519`) and
  `Linux_Arch_SSh` (the operator's). The key from a wiped work machine was deleted. → #137.
- Commits here carry the account's noreply address,
  `104927463+MichaelWeinhold@users.noreply.github.com`, set in this repository's
  `.git/config`, which every worktree shares, and in `~/.gitconfig` for every other
  repository on this laptop. Older commits keep theirs. → ADR 0045, D1 and D2; #975.
- *Settings → Emails* has *Keep my email addresses private* and *Block command line pushes
  that expose my email* on. A push of a commit authored by the private address is refused
  with `GH007`, checked on 2026-12-27. → #975.
- Eight early commits on `main` read back as `"author": null` and stay: repairing them would
  rewrite published history both rulesets protect.
- **Secret scanning, push protection, Dependabot alerts and private vulnerability
  reporting are on**, free since the repository went public on 2026-12-29. The `secrets`
  job in `checks.yml` stays: it asks `.gitignore` which tracked files should not be there,
  a committed file secret scanning does not look for. → ADR 0045, D6 and D7; #16; #1024.

⚠️ Approvals `0` and the unattributed-changes rule off hold only while one person has push
access. → `docs/README.md`, *The branch rulesets*; #137.

**Reproduce the commit address** in a fresh clone:

```bash
git config --local user.email 104927463+MichaelWeinhold@users.noreply.github.com
git config --show-origin --show-scope user.email
```

The readback is `local`, `.git/config` and the noreply address.

**Reproduce a ruleset.** ⚠️ A ruleset PUT replaces the whole ruleset, so read it first, change one rule
in the body, and diff the readback against the state before:

```bash
gh api repos/:owner/:repo/rulesets/<id> > ruleset.json
gh api repos/:owner/:repo/rulesets/<id> --method PUT --input ruleset.json
```

**Verify.**

```bash
gh api repos/:owner/:repo/rulesets/<id> \
  --jq '.rules[] | select(.type=="required_status_checks")
        | .parameters.required_status_checks[].context'
```

`local / merge-gate` alone on `21996072`. On `21996108`, `checks / check`,
`checks / secrets`, `checks / host-files`,
`kit / closing-references`, `kit / dependencies`, `kit / bug-test`: the names in
`required-checks`.
⚠️ A ruleset edit is the only thing that makes a check **block** a merge; a workflow on its own
is a visible red.

- [ ] Confirm in *Settings → Emails* that neither retired work address is still on the account
      in any role, and in *Settings → SSH and GPG keys* that no GPG key carries one. Taken as
      stated so far: the token in use lacked the `user` and `admin:gpg_key` scopes. → #137.
- [ ] Search the login keychain for entries under either retired address —
      `security find-internet-password -a <address>` and its `find-generic-password`
      equivalent — and delete what is found. The sandbox refused both, so this is unknown
      rather than clean. → #137.
- [ ] Decide whether `production` should refuse merges from anywhere but `main`. No ruleset
      expresses it; enforcing it means a job in `pr.yml` that fails when the base is
      `production` and the head is not `main`. Convention only, until then.
- [ ] Revoke the Buf Schema Registry token, `BSR_TOKEN`, at buf.build. Only the retired
      `RasperyPi` stack used it, and deleting `deploy.env` from the Pi on 2026-10-09 ended
      the copy, not the token. The operator's call. → #286.
