# The Pi's GitHub credential — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *The Pi's GitHub credential*, under #349. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## The Pi's GitHub credential

The Pi clones and pulls this repository, so it holds a credential for it. What it should
hold is a **read-only deploy key**: repo-scoped by construction, unable to reach the REST
API, and it does not expire, so there is nothing to rotate.

What it held instead, observed on 2026-10-06 with `git -C /srv/home_monitoring remote -v`
and `ls ~/.ssh`: `origin` was already `git@github.com:MichaelWeinhold/home_monitoring.git`,
and `~/.ssh/id_ed25519` was the Pi's **only** private key. So the remote URL was not the
problem and never had been — the problem was that the only identity that URL could
authenticate with belonged to the account. Every step below is run **on the Pi**, as
`michi`, except the GitHub ones. → #120.

**Done on 2026-10-06.** The Pi authenticates to this repository with a read-only deploy
key, fingerprint `SHA256:XdvBXUNC24sRBZAeizylOwl5u3x6MVppLgkrKXBawyE`, registered as deploy
key `165533075` with `read_only=true`, and it is the only key the host holds. The borrowed
account key is gone from both the Pi and GitHub. Both proofs below were run and passed, and
re-run after the account key's registration was deleted — the greeting and the refusal are
unchanged, which is what shows the two credentials were really independent.

- [x] Generate the keypair. **No passphrase**: `git pull` runs non-interactively, and a
      passphrase would need an agent that survives reboots. Done 2026-10-06.

      ```bash
      ssh-keygen -t ed25519 -N '' -C 'home_monitoring deploy (rasperypi5)' \
          -f ~/.ssh/home_monitoring_deploy
      ```

      ⚠️ Generate it **on the Pi**. The first attempt ran in a laptop shell, which put the
      private half on a machine that gets backed up and left the Pi's `IdentityFile`
      pointing at a file that did not exist. It was regenerated on the Pi rather than
      copied over: a key that has lived on two hosts cannot be made to un-live there, and
      `scp` plus a `chmod` is more steps than `ssh-keygen` is.

- [x] Add the **public** half as a deploy key: *Settings → Deploy keys → Add deploy key*
      on this repository, pasting `cat ~/.ssh/home_monitoring_deploy.pub`.
      ⚠️ Leave **Allow write access** unticked. A write-enabled deploy key fetches exactly
      as well as a read-only one, so nothing downstream would ever notice the difference —
      the read-only proof below is the only thing that does. Done 2026-10-06, and readable
      back with `gh api repos/:owner/:repo/keys`.

- [x] Give it a host alias in the Pi's `~/.ssh/config` and point the remote at the alias:

      ```
      Host github-home-monitoring
          HostName github.com
          User git
          IdentityFile ~/.ssh/home_monitoring_deploy
          IdentitiesOnly yes
      ```

      ```bash
      git -C /srv/home_monitoring remote set-url origin \
          git@github-home-monitoring:MichaelWeinhold/home_monitoring.git
      git -C /srv/home_monitoring fetch
      ```

      ⚠️ Not `git config core.sshCommand`, which selects the key just as well. The alias is
      chosen because **it is visible to the observe set**: `git -C <checkout> remote -v` is
      in it and `git config` is not (ADR 0004 D2), so the alias makes the credential in use
      readable by anyone, person or agent, while `core.sshCommand` leaves `remote -v`
      reading exactly as it does today. `IdentitiesOnly yes` is what stops `ssh` offering
      every other key it can find. Done 2026-10-06.

- [x] Prove it is the deploy key and not the account, **before** removing anything:

      ```bash
      ssh -T git@github-home-monitoring
      ```

      It must greet `Hi MichaelWeinhold/home_monitoring!` — a deploy key's greeting names
      the **repository**; the account key's is `Hi MichaelWeinhold!`. That one word is the
      whole difference this section exists for. Exit status 1 is normal: GitHub provides no
      shell. Passed 2026-10-06, verbatim: `Hi MichaelWeinhold/home_monitoring! You've
      successfully authenticated, but GitHub does not provide shell access.`

- [x] ⚠️ **Retire what the first install borrowed.** The clone on 2026-09-30 used
      `~/.ssh/id_ed25519`, which authenticates as the **account** and therefore has write
      access to every repository the account owns — routed in silently by a global
      `url.git@github.com:.insteadof=https://github.com/` in the Pi's git config. A host
      that only ever needs to read one repository should not hold that. Read the rewrite
      before unsetting it, so what was there is recorded:

      ```bash
      git config --global --get-regexp '^url\.' || echo 'no url.* rewrite configured'
      git config --global --unset 'url.git@github.com:.insteadOf'
      rm ~/.ssh/id_ed25519 ~/.ssh/id_ed25519.pub
      ```

      Done 2026-10-06. The rewrite was there, exactly as predicted, and read back as
      `url.git@github.com:.insteadof https://github.com/` before being unset — the first
      time that was confirmed rather than inferred, because the observe set has no entry
      for reading git's global config.

      ⚠️ That `rm` removes the Pi's **only outbound** SSH identity. Before running it,
      what used that key was established rather than guessed: `/srv/home_monitoring` is the
      **only** git checkout on the host, its remote is the alias above, `crontab -l` is
      empty, and no loaded timer pulls anything. So the key's only use was this repository's
      remote, which no longer needs it. Inbound access from the laptop is unaffected — that
      is `~/.ssh/authorized_keys`, a different file, and the preflight passed 7/7 after.

- [x] ⚠️ **Delete the account key's GitHub registration.** Removing the private half from
      the Pi is only half the retirement: the public half stays a registered **account**
      key, so anyone holding a copy of that private key — from a backup, or an image of the
      card — still has write access to every repository the account owns. *Settings → SSH
      and GPG keys*, or:

      ```bash
      gh api -X DELETE user/keys/<id>
      ```

      Done 2026-10-06: `id=138854931`, title `RasperyPi_5`, confirmed by title and id
      before the delete, and the Pi was its only home. Three account keys remained and
      none of them was the Pi's; one of those three went the same way under #137, leaving
      two. Afterwards the deploy key was re-tested — same greeting, same
      refusal — which is the evidence that the Pi's access never depended on the account
      key once the alias was in place.

      This box did not exist until 2026-10-06, when running the section found it missing.
      Nothing above covers it, because the rest of this section is about the Pi and this
      one is about GitHub. **A host credential is retired in two places or it is not
      retired.**

- [x] Prove the deploy key is read-only. Run it **after** the account key is gone, or it
      says nothing about which key answered:

      ```bash
      git -C /srv/home_monitoring push --dry-run origin production
      ```

      The server must **refuse** it. `--dry-run` sends no objects either way, so a pass
      here writes nothing — it is just the bad news, and it means step 2's box was ticked.
      Passed 2026-10-06, verbatim: `ERROR: The key you are authenticating with has been
      marked as read only.`, exit 128.

- [x] Confirm the deploy path still works, which is the only thing the credential is for:
      `git -C /srv/home_monitoring pull`, then `install.sh` as
      `.claude/skills/promoting-to-production/SKILL.md` prescribes, with the `uv` path from
      preflight check 3. Done 2026-10-06: the pull fast-forwarded `8118395..c7cb0ef`
      through the deploy key, and `install.sh` finished with the unit `active/running`,
      `NRestarts=0` **unmoved** across the deploy.

      ⚠️ `install.sh` does `command -v uv`, so a non-interactive `ssh` needs
      `PATH=/home/michi/.local/bin:$PATH` exported ahead of it or it fails at line 51 with
      `uv is not on PATH`. The preflight prints the absolute path; the script still wants
      the directory.

**What this does not cover, and why it is not a reason to leave a box unticked.** The alias
lives in **`michi`'s** `~/.ssh/config`, so it belongs to the operator — who is the only
principal that uses this credential today. Checked on 2026-10-06: `/usr/local/sbin` is empty,
no home-monitoring timer is loaded, and `install.sh` contains no `git` at all. Nothing on the Pi pulls on its own, and nothing pulls
as `root`: the pull happens in the operator's own session, with the operator's key, which is
why the alias living in `michi`'s `~/.ssh/config` is where it belongs. It leaves nothing
above undone.
