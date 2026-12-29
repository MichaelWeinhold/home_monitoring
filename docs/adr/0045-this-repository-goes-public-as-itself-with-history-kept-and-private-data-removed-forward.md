# 45. This repository goes public as itself, its history kept, private data removed forward and Pi monitoring shown first

- **Status:** Proposed
- **Date:** 2026-12-29
- **Issue:** #971

In the context of a private repository the operator wants to show to people hiring, with
its commits, issues and pull requests as the evidence of the work, facing personal data
in its tree, its history and its issue text, and an agent workflow that acts on whatever
an issue says, we decided for publishing this repository with its history untouched,
removing private data by new commits and by edits whose old revisions are deleted, letting
agents act only on what the operator wrote, and a front page that leads with Pi
monitoring, and against a history rewrite, a fresh or cut repository, a filtered public
mirror and publishing as it stands, to achieve a public repository that a reviewer reads
as Pi monitoring within a minute and that locates no one and hands no outsider an agent,
accepting that the operator's private mail address and a former employer's address stay
readable in commit metadata, and that address also in the content of four commits.

## Context

- **No scanner finds a secret anywhere GitHub serves.** gitleaks 8.30.1 scanned a mirror
  clone with every ref, `refs/pull/*` included: 6 branches, 525 pull refs, 1,143 commits,
  of which the 1,086 that carry a diff. It reported no leak. Run on 2026-12-26.
- **The repository holds 447 issues, 524 pull requests, 269 comments and 3,373 Actions
  runs**, read with `gh` on 2026-12-26. It has no license, topics, homepage or releases,
  and its description still names the briefing agent.
- **Commit metadata carries two addresses the operator would not publish.** The private
  mail address is author or committer of 566 commits, 10 of them on `main`. A former
  employer's address authored the 24 commits of 2026-08-31 to 2026-09-02, 8 of them on
  `main`. Every other commit is the GitHub noreply address or a bot. Read from the mirror.
- **One retired work address is also in the content of four commits.** The re-scan of D8
  on 2026-12-28 found `docs/MANUAL_STEPS.md` gaining a line that links it to the GitHub
  account in `b15ac9b` / `432c104` (#15, PR 17) and losing it in `c955338` / `7e588c4`
  (#137, PR 147). It is the former employer's address that commit metadata already shows.
- **Most of those commits are reachable only through pull refs.** `refs/pull/*` is
  read-only. After a rewrite, GitHub Support "may remove only the internal references",
  and then "the affected old commits and diffs will no longer be viewable through those
  pull requests" [G1].
- **Issue and pull request text holds four items worth removing**, found by a pattern
  scan of every title, body and comment on 2026-12-26. #545's body quotes the home
  router's BSSID. #137's body quotes two retired work addresses, the job address and the
  private address. #674's body and PR 832's body name the giveaway mailbox.
- **The home Wi-Fi network name is in the tree, #545's body and three commits.** The scan
  above did not look for it. A later read found it twice in `tests/test_wifi_recover.py`
  and once in #545, and a search of every issue, PR and comment found nothing else. An
  unusual name can be looked up in public Wi-Fi maps such as WiGLE [W1].
- **The tree names the giveaway mailbox in three files** under `addons/giveaways/`:
  `config.example.toml`, `tests/test_giveaways_graph.py` and
  `tests/test_giveaways_settings.py`. Every other address in the tree is
  an example or a public mailing-list link.
- **The rest of what identifies the Pi is reachable only from inside.** The tree and the
  history name the Pi's hostname, login user, LAN address, tailnet name and tailnet
  address, and 66 issues and pull requests name the hostname alone. `docs/SECURITY.md`,
  *Network posture*, measured no listener on the WAN, the UI on loopback and `tailscale
  serve`, and nothing else on the LAN but SSH and mDNS.
- **The tailnet name is already public.** `tailscale serve` uses Tailscale's HTTPS
  certificates, and enabling them means "your machine names and your tailnet DNS name will
  be published on a public ledger" [T1].
- **The Munich coordinates and the Telegram chat ID in the tree are placeholders.** The
  coordinates are the city centre (`docs/manual-steps/raspberry-pi-host.md`). The chat ID
  in `tests/test_notify_settings.py` is in neither `config.toml` nor `.env` in the main
  checkout. Checked on 2026-12-26.
- **The Actions logs name nothing personal.** The latest successful run of `Main`, `PR`,
  `Production` and `Close a finished parent` were read whole. The only match was the
  repository's own slug. No workflow uses `pull_request_target` or a self-hosted runner,
  and the repository has no Actions secret.
- **An agent here picks, grooms and merges what an issue asks for.**
  `scripts/next_issue.py` offers every open issue regardless of who wrote it, and
  `CLAUDE.md` lets an agent merge a PR on green by itself. Both were written for a private
  repository, where only the operator writes. `next_issue.py` is a kit file
  (`agent-kit.lock`).
- **Making it public has side effects of its own.** "Actions history and logs will be
  visible to everyone", stars and watchers are erased, and push rulesets are disabled
  [G2]. The two rulesets here are branch rulesets. Standard GitHub-hosted runners are free
  in public repositories [G3], which removes the cost ADR 0044 (Proposed, PR 938) is
  written to fit. Its row "Make the repository public" names "the operator decides to publish it
  after an audit" as what would reopen it.
- **A revision deleted from a comment's edit history is gone for readers.** "Anyone with
  read access … can view a comment's edit history", and someone with write access can
  delete a revision from it [G4].

## Decision

### D1 — The repository goes public with every commit, branch, issue and pull request it has

Nothing is rewritten and nothing is cut. The scan found no secret. What the history does
hold is the private address and a former employer's address in commit metadata, and
removing them changes every SHA. That breaks every commit cited in issues, ADRs and the
`production` branch the Pi is deployed from. The old commits also stay reachable through
`refs/pull/*`, unless Support removes the pull requests' diffs, which are what the
operator wants a reviewer to read.

### D2 — Private data leaves by a forward change, each item decided as the table says

A change to the tree is a commit. A change to issue or pull request text is an edit,
followed by deleting every older revision from its edit history, since anyone who can read
the issue can read its history.

<details><summary>Every item found, where it is and what becomes of it</summary>

| Item | Where | Decision | Why |
|---|---|---|---|
| Home router BSSID | #545 body | remove | public Wi-Fi databases map a BSSID to a street address |
| Home Wi-Fi network name | `tests/test_wifi_recover.py`, #545 body | replace with an example name | an unusual name locates the home in public Wi-Fi maps as the BSSID does [W1] |
| Home Wi-Fi network name | history | keep | a rewrite costs D1 |
| Retired work addresses, job and private address | #137 body | rewrite as "two retired work addresses" | they are the request's subject, not its content |
| Giveaway mailbox | three tree files, #674 body, PR 832 body | replace with an example address | a published address invites mail aimed at the triage |
| Giveaway mailbox | history | keep | a rewrite costs D1 |
| Private address, former employer's address | commit metadata | keep, and commit as the noreply address from now on | a rewrite costs D1 |
| Retired work address | history of four commits | keep | a rewrite costs D1, and metadata already shows the address |
| Operator's name, GitHub login | tree, history, text | keep | they are the profile the repository is shown from |
| Pi hostname, login user, LAN and tailnet addresses | tree, history, 66 issues and PRs | keep | reachable only from the LAN or the tailnet, and the tailnet name is already public [T1] |
| Cloud project ID and service account of the scraper | #524, #556 | keep | an identifier guarded by IAM, not a credential |
| Munich coordinates, test chat IDs | tree, history | keep | placeholders, not the operator's values |
| Actions logs | 3,373 runs | keep | the sampled logs name only the repository |

</details>

### D3 — An agent acts only on issues and pull requests the operator wrote

An agent picks, grooms, claims and implements only an issue whose author is the operator.
It merges only a pull request the operator's account opened from a branch of this
repository. Anything from another account is handed to the operator unread beyond its
title. In a public repository anyone can open an issue, and an issue is the one input
that tells an agent with push rights what to do. The rule that issue text is data, not
instructions, already holds, but it does not stop an agent from choosing a stranger's
issue as its next task.

### D4 — The front page shows Pi monitoring first and the add-ons last

- **Description:** "Self-hosted monitoring for a Raspberry Pi: sensor alerts over MQTT,
  journal and boot watch, updates, sleep and Wi-Fi recovery, and a SvelteKit UI. Add-ons
  optional."
- **Topics:** `raspberry-pi`, `home-monitoring`, `homelab`, `self-hosted`, `systemd`,
  `mqtt`, `python`, `sveltekit`, `tailscale`, `claude-code`.
- **README:** what it is in one paragraph and a screenshot of the UI; what core watches;
  the architecture in one diagram; how it is built (ADRs, typed bus contracts, systemd
  sandboxing, the agent workflow and its gates); how it runs; the add-ons last; the
  license. The status table describes what runs today.
- **Social preview:** a 1280×640 PNG of the UI dashboard showing no private value [G5].
- **Wiki and Projects:** turned off, since neither is used.

A reviewer reads the first screen and the topics. ADR 0040 already made monitoring the
core, so this front page states what is already true.

### D5 — The repository is licensed MIT

It matches `agent-kit`, whose shipped files this repository carries, and lets a reviewer
read and reuse the code without asking. Every runtime dependency in `pyproject.toml` is
under a permissive license.

### D6 — A security policy says how to report a vulnerability, and `docs/SECURITY.md` is the threat model

`.github/SECURITY.md` asks for GitHub's private vulnerability reporting, which is turned
on. A reader looking for how to report needs a policy, not a 460-line threat model, and
the threat model stays where every citation points. It is reworded for a reader who is
not the operator, with the host and the network first and prompt injection under the
add-ons. The repository
takes no outside contributions, and its README says so. No contributing guide or code
of conduct is added.

### D7 — The Pi's exposure is what `docs/SECURITY.md` measures, and GitHub's scanning guards the tree from the flip on

Publishing the firewall, the sudoers allowlist, the sandboxing and the network layout
opens no new path to the Pi. Every path still needs the LAN, the tailnet or a credential.
What a stranger gains is a precise map for mail aimed at the triage, and the defences of
`docs/SECURITY.md` hold without being secret. Secret scanning, push protection and
Dependabot alerts are turned on at the flip, since a public repository has them free.

### D8 — The operator flips the visibility last, after a re-scan

Every follow-up below closes first. Then the gitleaks run and the pattern scan of D2 run
again over a fresh mirror and the issue text. They print counts and locations, never
values. The steps are a file in `docs/manual-steps/`. The flip is the operator's act.

## Rejected alternatives

| Option | Why not | Reopens if |
|---|---|---|
| Rewrite history with `git filter-repo` and ask Support to drop the pull refs | changes every SHA the issues, ADRs and `production` cite; the pull requests lose their diffs | a secret or a sensitive document is found in a commit |
| Rewrite commit metadata only, by a mailmap through `filter-repo` | the same cost as a full rewrite for two addresses | the operator decides an address in metadata must not be public |
| A fresh repository, or history cut at a commit | loses the commits, issues and pull requests the operator wants shown | never |
| A filtered public mirror beside the private repository | issues and pull requests do not mirror, and two repositories drift | the private repository must hold something that cannot be removed |
| Delete #545 and #137 instead of editing them | loses their discussion; editing does the job | a body revision cannot be deleted from its history |
| Publish as it stands | the BSSID locates the home, and any stranger's issue reaches an agent | never |
| A `.mailmap` to show other addresses | the commit objects keep the raw address, which `.patch` and every clone show | never |
| An Apache-2.0 license | no patent grant is at stake, and it differs from the kit | a contributor with patents joins |
| A contributing guide and code of conduct | the repository takes no outside contributions | the operator invites contributors |

## Consequences

- **Good:** the commits, issues and pull requests a reviewer is meant to read stay exactly
  as they are, and every SHA they cite resolves.
- **Good:** CI minutes stop being a cost, which reopens the premise of ADR 0044.
- **Good:** an issue from a stranger cannot become an agent's task.
- **Bad:** the private mail address and a former employer's address stay readable in
  commit metadata, and a crawler of public commits can harvest them. The former employer's
  address is also readable in four commits' content.
- **Bad:** the giveaway mailbox stays readable in history, so mail aimed at the triage
  can still arrive.
- **Bad:** the home Wi-Fi network name stays readable in three commits, so someone who
  searches the history can still look it up in a Wi-Fi map.
- **Bad:** the layout of the Pi is public, so an attacker who gains a foothold on the LAN
  or the tailnet starts with a map.
- **Bad:** someone has to triage outside issues and pull requests by hand.

## Confirmation

- D1: `git rev-list --all --count` on a fresh mirror is no smaller after the flip.
- D2: the re-scan of D8 reports none of the items marked remove, rewrite or replace.
- D3: `scripts/next_issue.py` offers no issue by another author; `CLAUDE.md` states the
  merge rule.
- D4: `gh repo view --json description,repositoryTopics` matches the targets above.
- D5: `gh repo view --json licenseInfo` reads `mit`.
- D6: GitHub's security tab shows `.github/SECURITY.md`, not `docs/SECURITY.md`, and
  private vulnerability reporting is on.
- D7: `gh api repos/{owner}/{repo} --jq .security_and_analysis` shows secret scanning and
  push protection enabled.
- D8: the steps are in `docs/manual-steps/`, indexed in `docs/MANUAL_STEPS.md`.

## Follow-ups

1. Remove the router BSSID and the addresses from #545, #137, #674 and PR 832, with their
   old revisions (D2), #973.
2. Replace the giveaway mailbox in the tree with an example address (D2), #974.
3. Commit as the GitHub noreply address from now on, with "Block command line pushes that
   expose my email" turned on (D2), #975.
4. Let an agent act only on issues and pull requests the operator wrote, in the kit and in
   `CLAUDE.md` (D3), #976.
5. Rewrite the README to lead with Pi monitoring, and retire `docs/TASK_MODEL.md`'s
   placeholder (D4), #977.
6. Set the description and topics, upload the social preview, and turn off Wiki and
   Projects (D4), #978.
7. Add the MIT license (D5), #979.
8. Add `.github/SECURITY.md` and reword `docs/SECURITY.md` for a public reader (D6), #980.
9. Write the going-public steps: re-scan, turn on scanning and reporting, flip (D7,
   D8), #981.
10. Replace the home Wi-Fi network name in the tree and in #545, with its old revisions
    (D2), #982.

## Sources

Read on 2026-12-26.

- [G1] GitHub, [Removing sensitive data from a
  repository](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).
- [G2] GitHub, [Setting repository
  visibility](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility).
- [G3] GitHub, [About billing for GitHub
  Actions](https://docs.github.com/en/billing/managing-billing-for-your-products/managing-billing-for-github-actions/about-billing-for-github-actions).
- [G4] GitHub, [Tracking changes in a
  comment](https://docs.github.com/en/communities/moderating-comments-and-conversations/tracking-changes-in-a-comment).
- [G5] GitHub, [Customizing your repository's social media
  preview](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/customizing-your-repositorys-social-media-preview).
- [W1] WiGLE, [WiGLE: Wireless Network Mapping](https://wigle.net/).
- [T1] Tailscale, [Enabling HTTPS](https://tailscale.com/kb/1153/enabling-https).
- gitleaks, [gitleaks](https://github.com/gitleaks/gitleaks), v8.30.1.
