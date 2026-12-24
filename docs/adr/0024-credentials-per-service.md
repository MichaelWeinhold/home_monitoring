# 24. Each service gets its own user and only its own credentials, delivered by systemd and declared in the registry

- **Status:** Accepted
- **Date:** 2026-12-24
- **Issue:** #476; D6 under #821, as ADR 0040 D4 decided
- **Supersedes:** the *Secrets* section of `docs/SECURITY.md` as it stands — one `.env`, read by
  every unit — and its "optional hardening" line about `.env.age`, which D3 answers. The broker
  account is ADR 0032's, one per unit.

## Context

#476 asks how the Pi should hold the credentials of different services: two services using the
same provider with different projects, each process knowing only its own secrets, a secret more
than one service needs, and a per-service view in the dashboard that a new service gets without
extra work.

### What exists, measured in this checkout

All secrets live in one file, `/srv/home_monitoring/.env`, `michi:briefing` mode `0640`
(`install.sh` sets it on every run). Five units read it, and every one of them runs as the same
user:

| Unit | `User=` | How it reads `.env` | Keys its code actually reads |
|---|---|---|---|
| `briefing-agent` | `briefing` | `EnvironmentFile=` **and** `--env-file` | `TELEGRAM_*`, LLM keys, `GOOGLE_*`, `MS_*`, `TOKEN_ENCRYPTION_KEY` |
| `platform-ui` | `briefing` | `EnvironmentFile=` and `--env-file` | `MQTT_*` |
| `platform-notifier` | `briefing` | `EnvironmentFile=` and `--env-file` | `PLATFORM_*`, `MQTT_*` |
| `platform-sentinel` | `briefing` | `EnvironmentFile=` and `--env-file` | `MQTT_*` |
| `platform-updates` | `briefing` | `--env-file` only | `MQTT_*` |

Three loaders parse the file — `briefing_agent.config.load_secrets`,
`home_platform.notify.settings.notifier_settings` and `home_platform.bus.settings.broker_settings`
— each with `dotenv_values` and then `os.environ`. **The broker credential is the only secret more
than one unit needs**; every other secret has exactly one consumer. The UI, which is the one
inbound surface (ADR 0005 D6), uses nothing but the broker credential and receives all of them.

Five places start a child process — `journalctl` in the sentinel's follower and the archive,
`systemctl` in `home_platform.systemd`, `apt` in the update reader, `halt` in the enactor — and a
child inherits the whole environment, `EnvironmentFile=` included.

### What the host says, read 2026-10-26 from 14:20 CET

The preflight was 7/7 beforehand against `rp5`, with `/srv/home_monitoring` a clean `production`
checkout at `cf1fc8a`. Every reading below changes nothing, and no secret value was printed —
`.env` was read for key names and set-or-empty only.

1. **Debian 13 (trixie), systemd 257.13, kernel 6.18.50+rpt-rpi-2712.** `LoadCredential=` exists
   since 247 and `ImportCredential=` since 254, so both are available. `systemd-creds` is
   installed.
2. **No TPM.** `/dev/tpm*` is absent and `systemd-analyze has-tpm2` answers `partial` with
   `-firmware -driver`. `/var/lib/systemd/credential.secret` does not exist yet.
3. **Of `.env`'s 16 keys, 11 are set.** `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_CLIENT_ID`,
   `GOOGLE_CLIENT_SECRET` and `MS_CLIENT_ID` are empty. Six of the eleven are not secret at all:
   `TELEGRAM_CHAT_ID`, `PLATFORM_CHAT_ID`, `MQTT_HOST`, `MQTT_PORT`, `MS_TENANT_ID`, `OLLAMA_HOST`.
4. **One user cannot keep a secret from itself.** `sudo -n -u briefing test -r
   /proc/<platform-ui pid>/environ` succeeds, and `briefing-agent`'s `environ` is `-r--------
   briefing briefing`: any `briefing` process reads every other one's environment. The kernel has
   no Yama (`/proc/sys/kernel/yama/ptrace_scope` is absent), so classic ptrace rules apply and a
   process may also attach to, and read the memory of, any other process with its UID. None of the
   five units sets `ProtectProc=`, `ProcSubset=` or `PrivatePIDs=`.
5. **systemd already hides other units' credentials from a sandboxed unit.** Three system units
   hold credentials today, each in `/run/credentials/<unit>/`, a `noswap`, read-only `tmpfs`, mode
   `dr-x------`. Inside `platform-notifier`'s mount namespace — which `ProtectSystem=strict` gives
   it — `/run/credentials` is mounted over with `/systemd/inaccessible/dir`. A unit with a mount
   namespace sees its own credential directory and nobody else's.
6. **The state directory is shared by design.** `/var/lib/briefing-agent` is `drwxr-x---
   briefing:briefing`. The agent writes `state.db` there, the UI writes the notification rules, the
   sleep schedule and the audit log, the sentinel writes its own state and reads the rules, and
   `pi-sleep` (root, `Group=briefing`) reads the schedule.

Facts 4 and 5 together decide most of this ADR. **The delivery mechanism is not what keeps a
secret from a sibling — the UID is.** Credentials make a secret invisible to a unit that was never
given it, but the moment two units share `briefing`, either can read the other's memory, and
`/proc/<pid>/environ` makes that a one-line read rather than an exploit.

## Decision

Two changes, separable, in this order: secrets move from the environment into systemd
credentials (D1–D3), and each unit gets its own user (D5). The first makes a grant explicit; the
second makes it hold.

### D1 — A secret is a systemd credential, loaded per unit from `/etc/credstore/`

Every secret moves out of `.env` into one file per secret in `/etc/credstore/`, `root:root`,
directory `0700`, files `0600`. A unit names each secret it receives:

```ini
LoadCredential=bot-token:notifier.telegram-bot-token
LoadCredential=mqtt-password:platform.mqtt-password
```

The left side is the name the process sees, at `$CREDENTIALS_DIRECTORY/bot-token`. The right side
is not an absolute path, so systemd searches `/etc/credstore/` for it (systemd.exec(5), measured
on the Pi's own man page). The service user never has access to `/etc/credstore/`; systemd reads
the file as root and hands the unit a private, read-only, non-swappable copy.

`EnvironmentFile=` leaves every unit, and `--env-file` leaves every production `ExecStart=`.

**The Firebase case is a naming case, and this handles it.** Two services with two projects get
`LoadCredential=firebase:svc-a.firebase` and `LoadCredential=firebase:svc-b.firebase`. Both read
`$CREDENTIALS_DIRECTORY/firebase`, from different files, and neither can see the other's. A
service-account JSON file is a valid credential; the limit is 1 MB per unit.

**A store name is `<owner>.<name>`**, where the owner is the unit's stem without its
`platform-` prefix, or `platform` for a shared secret (D4).

### D2 — One module reads credentials; production refuses the environment

A new `home_platform.secrets` is the only module that reads `CREDENTIALS_DIRECTORY`, as
`home_platform.profile` is the only one that reads `HOME_PLATFORM_PROFILE` (rule 5):

- Under the production profile it reads `$CREDENTIALS_DIRECTORY/<name>` and nothing else. An unset
  directory, or a required credential that is missing, raises — never a plausible default
  (rule 8).
- Under a development profile it reads the `.env` key named after the credential —
  `bot-token` in `notifier` is `NOTIFIER_BOT_TOKEN` — so a laptop keeps working with one file and no
  systemd.

The three loaders in *Context* stop calling `dotenv_values` and ask this module. A credential's
value is never logged, never put in an exception message, and never published; a complaint names
the credential, as `home_platform.validation.complaints` already does for a field.

A value that is not secret is not a credential: the chat IDs, the broker host and port, the
tenant and the Ollama URL move to `config.toml`.

### D3 — Credentials are stored in plaintext; `systemd-creds` encryption is not adopted

`LoadCredentialEncrypted=` with no TPM (fact 2) encrypts under
`/var/lib/systemd/credential.secret`, a key on the same SD card as the ciphertext. Someone holding
the card holds both. It protects a copy of `/etc/credstore.encrypted/` that leaves the Pi without
`/var/lib/systemd/`, and there is no such copy. It also costs a manual `systemd-creds setup` and
an encryption step on every rotation.

The same argument closes `docs/SECURITY.md`'s optional `.env.age`: decrypting at boot needs the
key on the board.

### D4 — A shared secret is stored once and granted by name

A secret more than one unit needs lives once in the store as `platform.<name>`, and each unit that
needs it says so in its own `LoadCredential=` line. There is no "global" credential every unit
receives: **the grant list is the set of unit files, reviewable in git**, and a unit that does not
name a credential cannot see it (fact 5).

The broker password is the only such secret today, `platform.mqtt-password`, granted to the UI,
the notifier, the sentinel, metrics and the update check. It stops being shared under ADR 0032:
each of those units gets its own broker account, confined by an ACL, and its own
`<owner>.mqtt-password`. The username is not a secret and leaves the store with it.

`TOKEN_ENCRYPTION_KEY` looked like a global candidate and is not one: only the agent encrypts
refresh tokens. It becomes `agent.token-encryption-key`.

### D5 — Each unit runs as its own system user

`briefing` stays the agent's user, since it owns `state.db` and the refresh tokens. The UI, the
notifier, the sentinel, the metrics sampler, the update check, `pi-wifi` and `pi-sleep` each get
their own `nologin` system user, named after the unit (`platform-ui`, …); the last two hold
their one privileged action through polkit (ADR 0038). With separate UIDs, fact 4's environment read and ptrace attach
fail on ordinary permissions, and D1's grant becomes the boundary.

The shared state directory (fact 6) is split the same way: each unit gets its own
`StateDirectory=`. A file one unit writes and another reads — the notification rules, the sleep
schedule — is readable by group on the writer's directory, and the reader is a member of that
group and nothing else. Nothing is group-writable.

This is the larger change. It touches the sudoers allowlist (ADR 0018), `install.sh`'s ownership
repair, the preflight's `[briefing]` checks and the state paths in `layout(profile)`. D1–D4 do not
wait for it, and do not stand without it: until it lands, a compromised unit still reads a
sibling's secrets out of its memory.

### D6 — Each unit's row declares its credentials, core's in the registry and an add-on's in its manifest, and the unit files are held to it

`home_platform.registry.Unit` holds `credentials: tuple[Credential, ...]`, where a `Credential`
holds the in-unit name, the store name and whether it is required. A core unit's row is in
`home_platform.registry`; an add-on's is in its manifest, so `briefing-agent.service`'s
credentials are declared in `briefing_agent.addon` (ADR 0040, D4). The row is the one
declaration:

- A test holds every shipped unit file's `LoadCredential=` lines to the row, as
  `tests/test_install_script.py` already holds the units to their sandboxing settings, and fails
  on any `EnvironmentFile=`.
- `home_platform.secrets` reads only names the row declares for the calling unit, found among
  core's rows and every installed manifest's.
- The UI lists them (D7).

A new service therefore gets credential handling by adding a row, in core or in its add-on's
manifest, and its unit file, and the test refuses a unit file that does not match.

### D7 — The dashboard shows which credentials a unit has, never a value, and writes none

The unit list on `/` gains a per-unit detail with its declared credentials: name, store name, and
whether it is shared. That is the cheap and safe end of the issue's point 2.

Whether a credential is present is not shown as a separate fact, because it already is one: a
unit with a missing required credential refuses to start, and the unit table shows its state and
the journal shows the line naming the missing credential. The UI never reads a credential's value
and has no access to `/etc/credstore/`.

**The UI does not set or rotate a credential.** Writing `/etc/credstore/` needs root, and the UI
runs with no sudo and `NoNewPrivileges=yes` (ADR 0010, *The sandbox the UI runs in*). A browser
form that writes secrets would be the first path from the tunnel to root-owned files. Setting a
credential is an attended step at the operator's terminal (D8).

### D8 — Setting or rotating a credential is a manual step with password `sudo`

`docs/MANUAL_STEPS.md` gains *Setting a credential*, for the operator's password-protected
`sudo`, never the passwordless allowlist:

```bash
sudo install -d -m 0700 /etc/credstore
systemd-ask-password -n "notifier.telegram-bot-token:" \
    | sudo install -m 0600 /dev/stdin /etc/credstore/notifier.telegram-bot-token
sudo systemctl restart platform-notifier.service
```

`systemd-ask-password` keeps the value out of shell history and off the screen. A credential is
read at unit start, so a rotation is a restart.

No allowlist line writes `/etc/credstore/`. Secrets are already not derivable from `production`;
this keeps them that way and says where they live.

## Follow-ups

Filed under #476, which closes when the last of them closes. #497 waits for #496; #498 and
#499 wait for #497.

1. **Feat**, #496 — `home_platform.secrets` and `registry.Credential`: the production and development
   readers, the three loaders moved onto it, and the unit-file test (D2, D6).
2. **Chore**, #497 — move the Pi to `/etc/credstore/`: `LoadCredential=` in the units, no
   `EnvironmentFile=` or production `--env-file`, the non-secret keys into `config.toml`,
   `.env.example` reduced to the development form, `docs/MANUAL_STEPS.md` *Setting a credential*
   and the one-time migration, `docs/SECURITY.md` *Secrets* rewritten (D1, D3, D4, D8).
3. **Feat**, #498 — one system user and state directory per unit: the units, `install.sh`, the sudoers
   allowlist, the preflight and `layout(profile)` (D5).
4. **Feat**, #499 — the per-unit credential detail in the platform UI (D7).

## Consequences

**The UI stops holding the mailbox.** Today a compromise of the one unit reachable through the
tunnel reads `TOKEN_ENCRYPTION_KEY` from its own environment and `state.db` from a directory it
may write. After D1 it holds the broker password only; after D5 it cannot read the agent's memory
or its state.

**The agent stops holding the platform's alert channel.** `PLATFORM_BOT_TOKEN` was in the
environment of the unit that processes untrusted mail and LLM output. The platform bot exists so
that alerts survive a broken agent (`.env.example`), and now that holds against a compromised
agent as well.

**Child processes stop inheriting secrets.** `journalctl`, `systemctl`, `apt` and `halt` run with
no credential in their environment.

**A new secret is a manual step on the Pi**, as it already was — but now with a named file per
secret rather than an edit to a shared file, and the unit that needs it fails to start until it
exists.

**Development still uses one `.env`.** The per-service separation is a production property. A
test cannot show a sibling being refused; the unit-file test shows that the grant is what the
registry says.

**The broker credential is the one this ADR left shared**, until ADR 0032 gives each unit its
own account and confines it with an ACL.

## Alternatives considered

**One `.env` per service**, mode `0640` to that service's group. The smallest change from today,
and with D5 it does separate the services. Rejected: the secrets stay in the environment, so
every child process and `/proc/<pid>/environ` still carry them, and a shared secret is copied
into every file that needs it. **Reopens** if a service ever runs somewhere systemd does not
start it.

**Credentials alone, keeping one user.** Gives explicit grants and keeps secrets out of the
environment, and was the tempting stopping point. Rejected as a final state by fact 4: same UID,
no Yama, so a sibling's memory is readable. Kept as the first step (D5's ordering). **Reopens**
never on its own; a kernel with Yama `ptrace_scope ≥ 1` would narrow the gap but not close
`/proc/<pid>/environ` for a still-running pre-D1 unit.

**`PrivatePIDs=` or `ProtectProc=invisible` instead of separate users.** `PrivatePIDs=` is new in
systemd 257 and would hide the siblings from `/proc`. Rejected: it hides processes and leaves the
shared state directory, and `ProtectProc=invisible` hides only other UIDs' processes, which is no
help while every unit is `briefing`. **Reopens** as defence in depth once D5 has landed.

**`DynamicUser=`.** The systemd-native form of D5. Rejected: a dynamic UID changes with each start,
which the sudoers allowlist, the preflight's `sudo -n -u <user> test` checks and the
group-readable shared files all need to name. **Reopens** for a unit that shares no state and
needs no allowlist line.

**`LoadCredentialEncrypted=` with the host key.** Rejected in D3. **Reopens** if a TPM or secure
element is fitted, or if a copy of `/etc/` starts leaving the Pi on its own.

**HashiCorp Vault, OpenBao or Infisical.** A secrets server with policies and audit. Rejected: it
is another daemon with its own unseal secret on the same card, for a host with five
consumers. **Reopens** if the platform
grows to a second host that needs the same secrets.

**`sops`/`age`-encrypted secrets in the repository.** Makes the Pi rebuildable from `production`
alone. Rejected: the decryption key has to be on the board (D3), and the ciphertext would be on
GitHub for no gain. **Reopens** if rebuilding the Pi without the operator at hand becomes a
requirement.

**The Secret Service API or a keyring.** Rejected: it needs a logged-in session bus, and nothing on
this host has one.

**Editing secrets from the platform UI.** Rejected in D7. **Reopens** only with a separate,
root-run writer that the UI asks over a channel that carries the operator's identity — which is
ADR 0010's unit-control question again, not a form.

**Per-service broker accounts in this ADR.** Without an ACL they separate nothing, so they were
left to ADR 0012 D6. ADR 0032 now decides both together.

## Sources

- Readings on this Pi, 2026-10-26 from 14:20 CET, after a 7/7 preflight against `rp5` with
  `/srv/home_monitoring` clean at `cf1fc8a`: `systemctl --version`, `/etc/os-release`, `uname -r`,
  `systemd-analyze has-tpm2`, `ls` of `/dev/tpm*`, `/var/lib/systemd/credential.secret` and
  `/run/credentials/`; `id briefing`; `ls -l` of `.env` and `config.toml`; the key names of `.env`
  with set-or-empty only; `/proc/<pid>/mountinfo` of `platform-notifier` and `platform-ui`;
  `systemctl show -p ProtectProc,ProcSubset,PrivatePIDs,SystemCallFilter` for the four
  long-running units; `sudo -n -u briefing test -r /proc/<pid>/environ`; `ls -l` of the agent's
  `environ`; `stat` of `/var/lib/briefing-agent`.
- `man systemd.exec` on the Pi, section *CREDENTIALS*: `LoadCredential=`,
  `LoadCredentialEncrypted=`, `ImportCredential=`, the credstore search path, the 1 MB limit, and
  access restricted to the unit's user.
- systemd, *System and Service Credentials*, https://systemd.io/CREDENTIALS/: credentials are not
  inherited by child processes, are immutable for the service's life, and are hidden from other
  services by mount namespacing.
- `deploy/systemd/*.service`, `deploy/systemd/install.sh`, `deploy/sudoers/020_briefing-deploy`,
  `src/briefing_agent/config.py`, `src/home_platform/notify/settings.py`,
  `src/home_platform/bus/settings.py`, `src/home_platform/registry.py`, `.env.example`.
- ADR 0005 D6, ADR 0010 *Who can reach what today*, ADR 0012 D6, ADR 0018.
