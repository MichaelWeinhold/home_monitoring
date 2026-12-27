# Security policy

Report a vulnerability privately, through GitHub's private vulnerability reporting: the
**Security** tab of this repository, then **Report a vulnerability**. Do not open a public
issue or pull request for it.

## What to include

- The file, unit or endpoint affected.
- How to reproduce it, or a proof of concept.
- What an attacker gains, and from where: the internet, the LAN, the tailnet or a local
  account.

## What happens next

- This is one person's project for their own house, so there is no response time to
  promise.
- A confirmed report is fixed on `main` and then deployed. The advisory is published
  once the fix runs.
- Credit goes in the advisory unless you ask otherwise.

## Scope

- **In:** the code and the deploy files in this repository. Only the tip of `main` is
  supported; there are no releases.
- **Out:** the operator's own Raspberry Pi, network and accounts. Do not test against
  them.
- **Out:** the third-party services the add-ons call, such as Telegram, Gmail,
  Microsoft Graph and the model providers. Report those to their vendors.

The threat model, with what each defence assumes, is
[`docs/SECURITY.md`](../docs/SECURITY.md).
