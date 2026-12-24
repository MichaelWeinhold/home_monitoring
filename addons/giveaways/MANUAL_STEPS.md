# The giveaways add-on

The add-on `giveaways` is the giveaway-mail triage, a library add-on with no unit of its
own. It runs inside `briefing-agent.service` as the user `briefing`, through `claude -p`
signed in with the operator's own subscription, and keeps its Pi state in
`/var/lib/briefing-agent/giveaways`. → ADR 0039; ADR 0040, D3 and D9.

**State.** Turned on on the Pi. Of the five hand steps below, the training setting is open.

## Turning it on

**State.** `[addons] enabled` in `config.toml` names `giveaways`, and `config.toml` holds
the `[giveaways]` table from `config.example.toml` in this folder. `install.sh` then syncs
`home-giveaways`; the briefing add-on carries it in today in any case.

**Reproduce.** The five steps below, in order.

**Verify.** `uv run python -m home_platform --config config.toml check-config` names
`giveaways   [giveaways]`, and `.venv/bin/giveaways --config config.toml whoami`, run as
`briefing`, prints the mailbox.

**Undo.** *Turning it off*, below.

### The app registration

An app registration of its own, separate from the agent's: it can move mail but has no
`Mail.Send`.

**State.** App `giveaway-triage`, personal accounts only, public client flows on, delegated
`Mail.ReadWrite`, `User.Read` and `offline_access`, no secret. Its client ID is in
`[giveaways] client_id`; the token is `token.json` in the profile's `giveaways` state
directory, mode 0600.

**Reproduce.** The operator, in the Azure portal: register the app with those settings, then
`uv run giveaways login` and sign in as the `[giveaways] mailbox`.

**Verify**: `uv run giveaways whoami` prints that mailbox.

### The pinned binary

**State.** The pin is `VERSION`, `PLATFORM` and `SHA256` in this folder's `src/giveaway_agent/claude.py`.
The binary sits at `/opt/claude/<VERSION>/claude`, `root:root 0755`, so `briefing` can run it
and not change it. `/opt/claude/2.1.326/claude` is installed, and its sha256 equals the pin.
→ ADR 0039, D7.

**Reproduce**, on the Pi. Print the pin first:

```bash
cd /srv/home_monitoring
.venv/bin/python -m giveaway_agent.claude
```

Set `V` to the version it printed, then download and check:

```bash
V=2.1.326
U=https://downloads.claude.ai/claude-code-releases/$V
curl -fsSL $U/manifest.json | grep -A3 '"linux-arm64"'
curl -fsSLo /tmp/claude $U/linux-arm64/claude
sha256sum /tmp/claude
```

Go on only when the manifest's `checksum` and the `sha256sum` both equal the printed pin.

```bash
sudo install -d -m 755 /opt/claude/$V
sudo install -m 755 /tmp/claude /opt/claude/$V/claude
rm /tmp/claude
```

**Verify.** `ls -l /opt/claude/$V/claude` shows `root root` and `-rwxr-xr-x`;
`/opt/claude/$V/claude --version` prints `$V (Claude Code)`.

**Undo.** `sudo rm -r /opt/claude/$V`.

⚠️ A version bump is one pull request that changes the pin; then repeat this step and remove
the old version's directory. The binary never updates itself: `/opt` is root's, and every run
sets `DISABLE_UPDATES=1`.

### The token

**State.** The token is `/etc/credstore/agent.claude-oauth-token`, minted by `claude
setup-token` from the operator's own subscription and loaded into `briefing-agent.service`
with `LoadCredential=`. It lives one year. → ADR 0039, D2.

**Expires:** 2027-12-23.

**Reproduce.** On the laptop, sign in through the browser and copy the printed token:

```bash
claude setup-token
```

On the Pi, store it by
[*Setting a credential*](../../docs/manual-steps/raspberry-pi-host.md#setting-a-credential) with
`S=agent.claude-oauth-token`. Restart `briefing-agent.service`, which loads a credential only
when it starts. Then write the date one year from today on the *Expires* line.

**Verify.** `journalctl -u briefing-agent.service` since the restart has no `Couldn't read
inherited credential 'agent.claude-oauth-token'`; it needs no `sudo`.

**Undo.** `sudo rm /etc/credstore/agent.claude-oauth-token`; the credential is optional, so the
agent starts without it and the triage reports the lapsed sign-in.

⚠️ Never copy the laptop's `/login` state to the Pi. The legal page forbids storing a
Claude.ai session token outside Anthropic's own flow; `setup-token` is that flow.

⚠️ On the laptop, a run reads the same token from `AGENT_CLAUDE_OAUTH_TOKEN` in `.env`. It
never reads the laptop's own login, since every run has an empty `CLAUDE_CONFIG_DIR`.

### The training setting

**State.** Not yet confirmed off. With training on the account's chats and coding sessions
off at claude.ai, a giveaway mail is kept 30 days and never trained on. → ADR 0039, D2.

- [ ] Turn the setting off and check it.

**Reproduce.** At claude.ai, signed in as the account that minted the token: *Settings* →
*Privacy* → turn *Help improve Claude* off.

**Verify.** Reload the page; the switch still reads off.

⚠️ Nothing on the Pi can read this setting. Check it again whenever the token is renewed.

### The giveaway mailbox's login

**State.** The Pi's `config.toml` has the laptop's `[giveaways]` table, and `briefing` is
signed in as its `mailbox`. The Graph token is `/var/lib/briefing-agent/giveaways/token.json`,
mode 0600, read and written by `briefing` alone. Each daily run refreshes it, and Graph
replaces it on every use. → ADR 0039, D5.

**Reproduce.** Add the laptop's `[giveaways]` table to `/srv/home_monitoring/config.toml`.
Then, on the Pi over SSH, run the device-code login as `briefing`:

```bash
cd /srv/home_monitoring
sudo -u briefing env HOME_PLATFORM_PROFILE=production \
  .venv/bin/giveaways --config config.toml login
```

Open the printed address in a private browser window on the laptop and sign in as the
`[giveaways] mailbox`. `sudo` asks for the password, which is correct for an attended step.

**Verify.** The same command with `whoami` in place of `login` prints that mailbox.

**Undo.** The same command with `logout`.

⚠️ `login` keeps whichever account signs in, and only the other commands refuse a wrong one.
Run `whoami` after it, and `logout` at once on `signed in as …, not …`.

⚠️ A refresh token lapses after 90 days unused. A Pi that misses that many daily runs needs
this login again.

## Turning it off

The add-on has no unit and no user, so `install.sh` sees no trace of it; the teardown
removes what the steps above left.

1. On the Pi, as `briefing`, run `.venv/bin/giveaways --config config.toml logout`.
2. Take `giveaways` out of `[addons] enabled`, and delete the `[giveaways]` table.
3. Delete its state and the pinned binary:

   ```bash
   sudo rm -r /var/lib/briefing-agent/giveaways
   sudo rm -r /opt/claude
   ```

4. Delete `/etc/credstore/agent.claude-oauth-token`, then restart
   `briefing-agent.service`, which starts without the optional credential.
5. In the Azure portal, delete the app registration `giveaway-triage`.

⚠️ The state directory holds the ledger of every giveaway entered; copy it first when the
add-on may come back.

**Verify.** `uv run python -m home_platform --config config.toml check-config` names no
`giveaways` line, and `ls /var/lib/briefing-agent` shows no `giveaways`.
