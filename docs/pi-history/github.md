# GitHub — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *GitHub*, under #349. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## GitHub

- [x] Branch protection on `main` and `production`. Both are **repository
      rulesets**, not the older per-branch protection screen, and both are
      configured through the API rather than by hand — so the settings are
      readable back with `gh api repos/:owner/:repo/rulesets`. What they enforce:

      | Rule | `main` | `production` |
      |---|---|---|
      | Direct push blocked (PR required) | yes | yes |
      | Required checks: `checks / check`, `checks / secrets`, `closing-references` | yes | yes |
      | Branch must be up to date before merge | yes | yes |
      | Force-push blocked | yes | yes |
      | Branch deletion blocked | yes | yes |
      | Conversations must be resolved | yes | yes |
      | Stale approvals dismissed on new push | yes | yes |
      | Linear history required | yes | **no** |
      | Merge methods offered | squash, rebase | merge commit only |

      `production` deliberately differs. Linear history is off and the merge
      commit is the only method, because promotion merges `main` in as-is:
      squashing would rewrite the commits and make the two branches diverge
      forever, and a rebase would do the same. On `main` the opposite is true —
      feature branches are squashed, so linear history holds.

      Nobody bypasses either ruleset, including the repo owner. Required
      approvals are **0** on both: GitHub does not let you approve your own PR,
      so on a one-person repo any higher number is not a review gate, it is a
      lock with no key. There is no human review gate: a PR is merged as soon as
      its pipeline is green, so the ruleset and the required checks are what
      actually guard `main`. See the merge policy in `AGENTS.md`.

- [x] `closing-references` added to the required checks on `main` and
      `production` on 2026-10-11 under #304. `.github/workflows/pr-closes.yml`
      landed on 2026-10-08 (kit ADR 0005, D2) and runs on every PR into either
      branch, but **a ruleset edit is the only thing that makes a check block a
      merge** — until this edit the gate was a visible red and not a block. It
      is now a block: a PR that closes a second issue, or that closes its own
      research issue, cannot be merged.

      The name is `closing-references` — the job id in `pr-closes.yml`, with no
      reusable workflow in front of it — reported by the GitHub Actions app
      (`integration_id` 15368), the same as the other two. It passes on a
      promotion PR (#278, #312), so requiring it on `production` blocks nothing
      legitimate. A PUT replaces the whole ruleset, so the body carried every
      existing rule unchanged; the readback differed from the state read
      beforehand by the one added check, on both rulesets:

      ```bash
      gh api repos/:owner/:repo/rulesets/21996072 --method PUT --input main.json
      gh api repos/:owner/:repo/rulesets/21996108 --method PUT --input prod.json
      gh api repos/:owner/:repo/rulesets/<id> \
        --jq '.rules[] | select(.type=="required_status_checks")
              | .parameters.required_status_checks[].context'
      # checks / check
      # checks / secrets
      # closing-references
      ```

- [x] ⚠️ Account SSH key `Pronux_HP` deleted on 2026-10-06. It was added
      2026-05-04 from a work machine that has since been wiped, and it matched
      none of the keys on this laptop — an account-wide **write** credential to
      every repository the account owns, whose private half is now wherever that
      machine went. Deleting the work address it belonged with from
      *Settings → Emails* did not touch it: an address and a key are two
      registrations, and only one of them was retired. Confirmed by id and title
      before the delete, the way the deploy-key section above asks:

      ```bash
      gh api user/keys/150451623 --jq '"\(.id) \(.title) \(.created_at)"'
      # 150451623 Pronux_HP 2026-05-04T14:13:11Z
      gh api -X DELETE user/keys/150451623
      gh api user/keys --jq '.[] | "\(.id) \(.title)"'
      # 138851969 Linux_Arch_SSh
      # 139253582 macbook pro ssh
      ```

      Two account keys remain: `macbook pro ssh`, matched by its public half to
      this laptop's `~/.ssh/id_ed25519`, and `Linux_Arch_SSh`, a personal machine
      the operator confirms is still theirs. The Pi was not searched for a key
      from the retired machine and does not need to be — the operator states it
      never had SSH access to the Pi and has since been wiped. That is not
      verifiable from here, so it is recorded as stated. → #137.

- [x] `require_extra_approval_for_unattributed_changes` stays `false` on both
      rulesets, and the step that gated it is retired rather than done. It asked
      for a work address to be linked under *Settings → Emails* first, because
      commits from this machine then carried an email GitHub could match to no
      account. Both halves are settled: that address was deleted from the account
      and is unreachable, so it can never be linked, and the premise expired on
      its own — `user.email` here is a personal address GitHub does match,
      verified by reading a commit authored with it back as
      `"author": "MichaelWeinhold"` from
      `gh api repos/:owner/:repo/commits/<sha>`.

      Turning the rule on is what is **not** being done, and not for want of the
      email. Required approvals are `0`, and an unattributed change asks for one
      above that — on a one-person repo, the lock with no key described two boxes
      above. The rule costs nothing until the day a commit arrives with an email
      matching no account, and on that day the pull request carrying it cannot be
      merged by anyone. What it defends against is forged authorship, and the
      shapes that produce one are refused already: neither `main` nor
      `production` takes a direct push, and `.claude/hooks/git_commit_guard.py`
      refuses an AI author or co-author. Reopen it if a second person ever gets
      push access — then an approval exists to be given. → #137.

- [x] Eight commits early in `main`'s history are authored with that deleted
      address and read back from the API as `"author": null` — permanently
      unattributed. They stay. Repairing them means rewriting published history
      on `main` and `production`, which both rulesets refuse a force-push on, and
      a rewritten `main` would diverge from `production` forever. → #137.

- [ ] Confirm in *Settings → Emails* that neither retired work address is still
      on the account in any role, and in *Settings → SSH and GPG keys* that no
      GPG key carries one. The token this session held had neither the `user` nor
      the `admin:gpg_key` scope, so both are taken as stated rather than read
      back. → #137.

- [ ] Search the login keychain for entries under either retired address —
      `security find-internet-password -a <address>` and its
      `find-generic-password` equivalent — and delete what is found. The sandbox
      refused both commands, so this one is unknown rather than clean, which is
      why it is a box and not a sentence. → #137.

- [ ] Decide whether `production` should refuse merges from anywhere but `main`.
      No ruleset expresses this — GitHub can restrict who merges, not what gets
      merged. Enforcing it means a job in `pr.yml` that fails when the base is
      `production` and the head is not `main`. Convention only, until then.

- [ ] Revoke the Buf Schema Registry token, `BSR_TOKEN`, at buf.build. Only the retired
      `RasperyPi` stack used it, and deleting `deploy.env` from the Pi on 2026-10-09 ended
      the copy, not the token. The operator's call. → #286,
      `docs/pi-history/retired-from-the-pi.md`.

### `checks / sudoers` became required, under #427 on 2026-10-24

#409 added the job and left the ruleset edit as a box, so for two days a `visudo` failure was
a visible red rather than a block. Both rulesets were read to a file first, one rule changed,
and the readback diffed rule by rule against that file — the documented ⚠️ is that a PUT
replaces the whole ruleset, so the diff is the evidence that `required_linear_history`,
`allowed_merge_methods` and the `pull_request` parameters came back unchanged.

```
gh api repos/:owner/:repo/rulesets/21996072 > ruleset-main-before.json
gh api repos/:owner/:repo/rulesets/21996108 > ruleset-production-before.json
#   … insert {"context": "checks / sudoers", "integration_id": 15368} …
gh api repos/:owner/:repo/rulesets/<id> --method PUT --input ruleset-<name>-put.json
```

Afterwards both ids list four contexts: `checks / check`, `checks / secrets`,
`checks / sudoers`, `closing-references`. The rule-by-rule diff reported
`required_status_checks` as the only difference on either ruleset, with the inserted context
as its only change.

⚠️ The read-only fields a GET returns — `id`, `node_id`, `created_at`, `updated_at`, `source`,
`source_type`, `_links`, `current_user_can_bypass` — were stripped before the PUT. The API
ignores them, and leaving them in a body that is meant to be the whole ruleset invites the
next person to believe they were set.

### `dependencies` became required, under #609 on 2026-10-29

`.github/workflows/pr-dependencies.yml` (kit ADR 0009, D1) first reported on #612 as
`dependencies`, the job id, with no reusable workflow in front of it. Both rulesets were
read to a file, the read-only fields stripped, one context inserted, and the readback
diffed rule by rule the way `checks / sudoers` was:

```
#   … insert {"context": "dependencies", "integration_id": 15368} …
gh api repos/:owner/:repo/rulesets/<id> --method PUT --input ruleset-<name>-put.json
```

Afterwards both ids list five contexts: `checks / check`, `checks / secrets`,
`checks / sudoers`, `closing-references`, `dependencies`. `required_status_checks` was the
only rule that differed on either ruleset, and no top-level field changed.

Not available on this plan: **secret scanning** and **push protection** are
public-repos-only unless the account has Advanced Security, and the API refuses
to enable them here. The `secrets` job in `checks.yml` is the substitute — it
asks `.gitignore` which tracked files should not be there, so the list of what
counts as a secret lives in `.gitignore` alone and is never copied into the
workflow to drift out of step with it. It catches a committed *file*, not a key
pasted into a source line; that gap is real and closes only by making the repo
public or upgrading. → #16.
