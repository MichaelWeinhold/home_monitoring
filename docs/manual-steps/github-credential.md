# The Pi's GitHub credential

The Pi clones and pulls this repository with a **read-only deploy key**: repo-scoped by
construction, unable to reach the REST API, and with nothing to rotate. Applied on 2026-10-06
under #120. Run on the Pi as `michi`, except the GitHub steps.

**State.**

- `~/.ssh/home_monitoring_deploy`, no passphrase, is the Pi's **only** outbound SSH key:
  deploy key `165533075`, `read_only=true`, fingerprint
  `SHA256:XdvBXUNC24sRBZAeizylOwl5u3x6MVppLgkrKXBawyE`.
- `michi`'s `~/.ssh/config` holds the alias, and `origin` points at it:

  ```
  Host github-home-monitoring
      HostName github.com
      User git
      IdentityFile ~/.ssh/home_monitoring_deploy
      IdentitiesOnly yes
  ```

  `origin` is `git@github-home-monitoring:MichaelWeinhold/home_monitoring.git`.
- No account key on the Pi, no `url.*.insteadOf` rewrite in its global git config, and no
  account key registered for it on GitHub.
- Nothing on the Pi pulls on its own, and nothing pulls as `root`: the operator pulls in their
  own session, which is why the alias belongs to `michi`.

**Reproduce.**

```bash
ssh-keygen -t ed25519 -N '' -C 'home_monitoring deploy (rasperypi5)' \
    -f ~/.ssh/home_monitoring_deploy
```

Add the `.pub` half under *Settings → Deploy keys* on this repository, with **Allow write
access unticked**. Write the alias above, then:

```bash
git -C /srv/home_monitoring remote set-url origin \
    git@github-home-monitoring:MichaelWeinhold/home_monitoring.git
git -C /srv/home_monitoring fetch
```

⚠️ Generate the key **on the Pi**, never on a laptop and copied over.

⚠️ No passphrase: `git pull` runs non-interactively.

⚠️ The alias, not `git config core.sshCommand`: `git remote -v` is in the observe set and
`git config` is not, so the alias keeps the credential in use readable. → ADR 0004 D2.

⚠️ A host credential is retired in two places or it is not retired: delete the private half
on the host **and** the public half's registration on GitHub (`gh api -X DELETE
user/keys/<id>`, confirmed by title and id first).

⚠️ A non-interactive `ssh` needs `PATH=/home/michi/.local/bin:$PATH` ahead of `install.sh`,
which does `command -v uv`.

**Verify**, in this order, the second only once no account key exists:

- `ssh -T git@github-home-monitoring` greets `Hi MichaelWeinhold/home_monitoring!` — the
  repository, not the account. Exit `1` is normal.
- `git -C /srv/home_monitoring push --dry-run origin production` is refused:
  `ERROR: The key you are authenticating with has been marked as read only.`, exit `128`.
  A write-enabled key fetches exactly as well, so this is the only check that sees the tick.

**Undo.** Remove the deploy key under *Settings → Deploy keys*; the Pi can then no longer pull.

→ `docs/pi-history/github-credential.md` for the record.
