# Claude Code — the giveaway triage on the Pi

The daily agent runs the giveaway triage through `claude -p`, signed in with the operator's
own subscription. Four hand steps carry it: the pinned binary, its token, the training
setting, and the giveaway mailbox's login as `briefing`. → ADR 0039.

**State.** None of the four is done on the Pi yet; they run at the promotion that ships
`giveaways triage`.

## The pinned binary

**State.** The pin is `VERSION`, `PLATFORM` and `SHA256` in `src/giveaway_agent/claude.py`.
The binary sits at `/opt/claude/<VERSION>/claude`, `root:root 0755`, so `briefing` can run it
and not change it. → ADR 0039, D7.

- [ ] Install the pinned version on the Pi.

**Reproduce**, on the Pi. Print the pin first:

```bash
cd /srv/home_monitoring
.venv/bin/python -m giveaway_agent.claude
```

Set `V` to the version it printed, then download and check:

```bash
V=2.1.326
U=https://downloads.claude.ai/claude-code-releases/$V
curl -fsSL $U/manifest.json | grep -o '"linux-arm64"[^}]*'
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

## The token

**State.** The token is `/etc/credstore/agent.claude-oauth-token`, minted by `claude
setup-token` from the operator's own subscription and loaded into `briefing-agent.service`
with `LoadCredential=`. It lives one year. → ADR 0039, D2.

**Expires:** not minted yet.

- [ ] Mint the token, store it, and write its expiry date on the line above.

**Reproduce.** On the laptop, sign in through the browser and copy the printed token:

```bash
claude setup-token
```

On the Pi, store it by
[*Setting a credential*](raspberry-pi-host.md#setting-a-credential) with
`S=agent.claude-oauth-token`. Then write the date one year from today on the *Expires* line.

**Verify.** `sudo wc -c /etc/credstore/agent.claude-oauth-token` is more than zero.

**Undo.** `sudo rm /etc/credstore/agent.claude-oauth-token`; the credential is optional, so the
agent starts without it and the triage reports the lapsed sign-in.

⚠️ Never copy the laptop's `/login` state to the Pi. The legal page forbids storing a
Claude.ai session token outside Anthropic's own flow; `setup-token` is that flow.

⚠️ On the laptop, a run reads the same token from `AGENT_CLAUDE_OAUTH_TOKEN` in `.env`. It
never reads the laptop's own login, since every run has an empty `CLAUDE_CONFIG_DIR`.

## The training setting

**State.** Training on the account's chats and coding sessions is off at claude.ai, so a
giveaway mail is kept 30 days and never trained on. → ADR 0039, D2.

- [ ] Turn the setting off and check it.

**Reproduce.** At claude.ai, signed in as the account that minted the token: *Settings* →
*Privacy* → turn *Help improve Claude* off.

**Verify.** Reload the page; the switch still reads off.

⚠️ Nothing on the Pi can read this setting. Check it again whenever the token is renewed.

## The giveaway mailbox's login

**State.** The Graph token is `/var/lib/briefing-agent/giveaways/token.json`, mode 0600,
read and written by `briefing` alone. Each daily run refreshes it, and Graph replaces it on
every use. → ADR 0039, D5.

- [ ] Copy `[giveaways]` into the Pi's `config.toml` and seed the login.

**Reproduce.** Add the laptop's `[giveaways]` table to `/srv/home_monitoring/config.toml`.
Then, on the Pi over SSH, run the device-code login as `briefing`:

```bash
cd /srv/home_monitoring
sudo -u briefing env HOME_PLATFORM_PROFILE=production \
  .venv/bin/giveaways --config config.toml login
```

Open the printed address on the laptop and sign in as the `[giveaways] mailbox`. `sudo`
asks for the password, which is correct for an attended step.

**Verify.** The same command with `whoami` in place of `login` prints that mailbox.

**Undo.** The same command with `logout`.

⚠️ A refresh token lapses after 90 days unused. A Pi that misses that many daily runs needs
this login again.
