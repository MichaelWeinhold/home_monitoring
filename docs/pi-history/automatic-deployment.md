# Automatic deployment to the Pi

Moved verbatim from `docs/MANUAL_STEPS.md`, a section of its own, under #348. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## Automatic deployment to the Pi

**Nothing to do here, and nothing pending.** ADR 0001 D1 rejects anything whose
purpose is to execute code on the Pi from the pipeline, so `production.yml` carries
no install job rather than a gated one: `production` shows only the checks, and a red
`production` still means something is actually wrong. Deploying is
`.claude/skills/promoting-to-production/SKILL.md`, by hand, against the deployment
checkout created above under *Raspberry Pi host* and reached as described under
*Reaching the Pi from a laptop*.

The sketch that used to stand here — a self-hosted runner, and a repository
variable `PI_DEPLOY_ROOT` naming the deployment checkout — was deleted under #58.
It named the same directory as `HOME_MONITORING_PI_ROOT` under a second name, and
ADR 0001 D1 had already rejected the runner it assumed.
