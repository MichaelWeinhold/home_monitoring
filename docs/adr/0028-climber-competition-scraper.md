# 28. The competition scraper is its own component on the Pi, writes to the site's Firestore as a client, and fetches only public HTTPS

- **Status:** Accepted
- **Date:** 2026-10-27
- **Issue:** #524
- **Supersedes:** nothing. It is the second service add-on beside the briefing agent (ADR
  0040, D1), the first `nonpersonal` consumer ADR 0020's #455 amendment anticipated, and the
  first unit whose output leaves the Pi for a store this repository does not run.

## Context

#524 asks for the climbing-competition scraper of the deprecated `RasperyPi` repository to be
understood for its idea, redesigned, and planned as a service on this platform, and whether the
platform is enough for it. The issue body records the one-time read of the archive, what the old
package did, the three defects its own investigations named, and the six gaps this platform
has. This ADR does not repeat them; it decides against them.

### What the consumer is, read 2026-10-27

`localcomp.live` is the maintainer's BoulderMap (confirmed 2026-10-27). It is a static bundle on
Firebase Hosting, project `local-comp-d3d93`, whose browser reads Firestore directly: the
content security policy's `connect-src` allows `*.googleapis.com` and `*.firebaseio.com` and
nothing else. There is no server on the site's side to receive a push, and none can be added
without changing the site. The maintainer holds the Firebase console.

### What this checkout has, measured on `origin/main` at `8261fb4`

| Need | Today |
|---|---|
| Model calls | `home_platform.llm`: router, budgets, breaker, ledger, `closed_schema`, `fenced`. Nothing builds a router yet; `[llm]` is parsed only inside `briefing_agent.config` |
| Free tier | `permits()` lets a `nonpersonal` route name an `unpaid` provider; `[llm.terms]` is keyed per family, and the agent's config declares Gemini `paid` |
| A 429 | `gemini.py` turns every non-2xx into `ProviderError("… status 429")`; the router counts it on the breaker, which opens after 3 and retries after 15 minutes. A spent *daily* quota is indistinguishable from throttling — the old package's defect 1, present here too |
| Images | `LLMMessage.content: str`; the Gemini body carries `{"text": …}` parts only |
| HTML, fuzzy match, robots | none as dependencies; the standard library has `html.parser`, `difflib` and `urllib.robotparser` |
| Credentials | ADR 0024: `LoadCredential=` per unit, `registry.Credential`, own user per unit. D1 already names "two services, two Firebase projects" as a naming case |
| Periodic run | `platform-updates.service` + `.timer`: `oneshot`, `OnCalendar`, `Persistent=true`, `RandomizedDelaySec` |

### Two Google clients, measured in a scratch venv under Python 3.12

| | `google-cloud-firestore` 2.34.1 | `google-auth` 2.62.0 |
|---|---|---|
| Packages installed | 21, including `grpcio`, `protobuf`, `requests`, `urllib3`, `opentelemetry-api` | 6: `cryptography`, `cffi`, `pyasn1`, `pyasn1-modules`, `pycparser`, itself |
| `site-packages` | 65 MB | 15 MB |
| `py.typed` | yes | yes |

`google.auth.jwt.Credentials.from_service_account_info(info, audience=
"https://firestore.googleapis.com/")` followed by `refresh(None)` produced a signed token with
a one-hour expiry **with no network call** — no token endpoint, no transport library. Whether
Firestore's REST endpoint accepts that self-signed token is not yet shown against the real
project; follow-up 1 shows it before any code relies on it.

## Decision

### D1 — Firestore is the service's sink, and the platform does not depend on it

The maintainer's answer to the issue's Q1 is reading (a): the scraper writes to the site's
Firestore. ADR 0004 D2's derivability governs what the Pi needs to be what it
is — its code, its configuration, its state — and all of that stays derivable from `production`
plus `docs/MANUAL_STEPS.md`. Firestore is the site's store. **No platform module and no other
component imports anything that reaches it**, the service's own state (cursors, cache, ledger)
stays on the Pi, and an unreachable Firestore makes this one service's run fail visibly (D8)
and nothing else.

The write path is **Firestore's REST API over the `httpx` client the platform already uses,
authenticated with a self-signed service-account JWT from `google-auth`** — one new
dependency, typed, 6 packages. Writes go in `documents:commit` batches. The service-account key
is a credential under ADR 0024: `LoadCredential=firestore:climbing-comps.firestore-key`,
declared in the add-on's manifest, set by the operator per *Setting a credential*.

The Firestore mapping sits behind a `CompetitionStore` port, so the pipeline names no provider
(rule 1) and a test runs against an in-memory store. The service account's IAM role is the
narrowest that writes documents; that IAM grants Firestore data access per project or per
database and not per collection is taken from the console in follow-up 1, and if it holds, the
key can read everything the site stores.

### D2 — It is a service add-on of its own: `addons/climbing-comps/`, unit `climbing-comps`

The scraper is not home monitoring, so it is an add-on (ADR 0040, D1): the uv workspace
member `addons/climbing-comps/`, with its package `climbing_comps` under `src/`, and its
tests, unit files, config example and manual steps in that folder (ADR 0040, D3). It imports
core and the library add-on `llm`, and nothing of the briefing add-on, which imports nothing
of it (rule 7). It runs as `climbing-comps.service`, a `oneshot` as its own user with its own
`StateDirectory=`, started by `climbing-comps.timer`. Its `Addon` manifest declares that unit,
and it runs only while `[addons] enabled` names `climbing-comps`. Nothing in core or in
`home_llm` is edited to make room for it beyond D5 and D6, which serve every caller.

### D3 — The gym registry is the site's, in Firestore; the Pi reads approved gyms and proposes pending ones

Gyms are what the map shows, carry an approval status the site's owner sets, and already live
in Firestore. The Pi does not hold a second copy. Each run reads the gyms, uses the approved
ones' website URLs as gym-website sources, and resolves sightings against approved and pending
gyms (D4). A gym hint that matches none is **written as a new pending gym**, which the owner
approves or deletes in the site or the console. The Pi never approves a gym.

**No per-gym CSS selectors.** The old package stored scraper selectors on the gym. They are
dropped: D7's cache removes the token cost that selectors were trimming, and without them the
gym document holds only site data. A page is reduced to its visible text and its same-domain
links with the standard library's `html.parser`, so **no HTML-parsing dependency** is added.

Everything read from Firestore crosses a trust boundary: each document is parsed into a
`frozen`, `extra="forbid"` pydantic model at the adapter, and a gym's website URL is fetched
only through D6's guard, never trusted because it came from the owner's store.

### D4 — A sighting and a competition are two types, and only Python resolves one into the other

The `"PENDING:{gym_text}"` sentinel is replaced by two types:

- `Sighting` — what a source yields: the extracted fields plus a `GymHint` (name, city, website
  where known). It has no gym id field.
- `Competition` — what is deduplicated and stored: the same fields with `gym: GymId`, a
  `NewType` over the Firestore document id.

Resolution is the one function from `Sighting` to `Competition`, and it either finds a gym or
creates the pending gym of D3 and uses its id. The deduplicator's parameter type is
`Sequence[Competition]`, so running it before resolution is a `mypy` error and not a phantom
duplicate.

**Python computes every identifier and every URL; no model emits one** — the same instinct as
architecture rule 3. A competition's `source_url` is the URL that was fetched, its
`poster_url` is a link found on that page, and its gym id comes from resolution. The extraction
schema carries name, date, start times and description only, each with a size limit, as plain
text.

The old normalized shape is kept in substance — name, date, qualifier and final start, gym,
description, source and poster URL — because it is what the map shows. The Firestore field
names are whatever follow-up 1 reads in the live collections, mapped in the adapter; the domain
types do not take Firestore's spelling.

Two records are the same competition when the date matches, the gym id matches, and the
token-sorted names are at least 85% similar by `difflib.SequenceMatcher.ratio()`. The record
with the deeper `source_url` path wins. Whether `difflib` holds at that threshold is shown by a
fixture of real name pairs in the test suite, not assumed.

### D5 — The service has its own `[llm]` table, its own Gemini key on the unpaid tier, and its routes are `nonpersonal`

`LLMConfig` is a shape, not a singleton: the service parses its own from `[climbing-comps.llm]`
in `config.toml`, the add-on's own table (ADR 0040, D7), with its own routes, budgets and
`[climbing-comps.llm.terms] "gemini" = "unpaid"`, while the agent's `[briefing.llm.terms]`
stays `paid`. Its key is its own credential,
`climbing-comps.gemini-api-key`, from a Google project other than the agent's; its ledger is
in its own state directory. **A free tier never shares a key, a terms line or a ledger with the
mail path.**

Every route of this service declares `payload = "nonpersonal"`. The input is public
announcement pages of gyms and federations. They can carry an organiser's name or a contact
address; the extraction step strips e-mail addresses and phone numbers from the text before it
is fenced, and the classify step sends a page's title and a bounded excerpt only.

Defect 1's second half is fixed in `home_llm`, the `llm` add-on, for every caller: the Gemini adapter
raises **`QuotaExhaustedError`, a `ProviderError`**, when a 429 carries a daily quota failure,
and the router marks that route entry spent until the quota resets rather than counting it on
the breaker. Gemini's per-day quotas reset at midnight Pacific time, 09:00 in Berlin, so the
error carries the reset zone and the mark holds until the next midnight there. The mark is per
entry because the quota is per project per model: a spent model moves the call to the route's
next entry, which may be another model of the same family. Only the route names which models
may serve a task. A per-minute 429 stays an ordinary `ProviderError`. The quota identifiers are
read from a recorded real response, kept as a test fixture, before the code relies on them.

### D6 — It fetches public HTTPS only, through one guarded client, and says who it is

`docs/SECURITY.md` gains *Fetching third-party pages*, and this is its content:

- **HTTPS on port 443 only.** Every other scheme and port is refused.
- **Every address a host resolves to is `ipaddress.ip_address(…).is_global`**, checked again at
  every redirect hop; redirects are followed by the guard, never by the client. A gym URL in
  Firestore that names `127.0.0.1`, the LAN or the tailnet is refused and reported.
- **The unit adds `IPAddressDeny=` for link-local, multicast, RFC 1918, `100.64.0.0/10` and
  `fc00::/7`**, with an `IPAddressAllow=` for the resolver if follow-up 5 measures it on the
  LAN. Loopback stays open for the broker; port-443-only is what closes it, since nothing on
  the Pi's loopback listens there.
- **`robots.txt` is honoured** per host through `urllib.robotparser`, fetched through the same
  guard and cached for a day.
- **The user agent names the service and `https://localcomp.live`.**
- **One request at a time per host, at least two seconds apart**, a response cap of 2 MB for a
  page and 10 MB for an image, and a `Content-Type` check before the body is read.

The old package's "a personal tool need not check `robots.txt`" does not carry over: this one
feeds a public site.

### D7 — It runs once a day and cannot spend more than a per-run cap of model calls

`climbing-comps.timer` fires once a day in the Pi's waking hours with `Persistent=true` and a
`RandomizedDelaySec`, so a run missed while the Pi slept (ADR 0008) runs at the next wake.

Defect 1's first half is fixed by **an article cache in the service's SQLite state**, keyed by
URL and a hash of the extracted text: an article whose text has not changed is never sent to a
model again. Per-source cursors are kept beside it. Every operation opens its own connection in
a context manager with a timeout — defect 3 does not return.

**A run stops calling models after `max_model_calls` from config**, independent of the daily
budget, so a lost cache or cursor costs one run's cap and not the day's quota. Pages left
unclassified are picked up by the next run, because they are still uncached.

### D8 — A failing source degrades the run visibly; a silent empty list is not allowed

Each source returns a report — pages fetched, sightings yielded, and failures — and **never an
empty list in place of a failure** (rule 8's instinct). A fetch refused or failed, an HTTP error,
or a page that fetched but yielded no text and no links is a failure, named per source.

The run announces on the existing `home/system/climbing-comps/status` through
`home_platform.presence.announce`: `ok` with the counts, or `degraded` naming the failed sources.
A source failing **three runs in a row**, or Firestore refusing a write, sends a `Notification`
through the platform notifier. A run that finds no competitions is `ok` with a zero count: in
the off-season that is the true answer.

**No new bus topic.** Nothing on the bus consumes the dataset, so `contracts.py` gains nothing
(ADR 0002 D3); status and alerts use the topics that exist.

### D9 — The poster path survives, as an image part on the existing port, and ships last

`LLMMessage` gains an image part — media type and bytes, capped at D6's 10 MB — and the fence
wraps it as untrusted material like any text. **Not a second method and not a second port:**
the payload rule, the budgets, the breaker and the strict schema (ADR 0020, D8) must apply to an
image call exactly as to a text call, and a second path is where one of them is forgotten.

A provider declares whether it accepts images. A route that sends images and names one that
does not fails at config load and raises before dispatch, as D4 of ADR 0020 does for terms —
never a silent drop to text. The service runs without posters until this lands, and a poster
only fills fields the page's text left empty.

## Follow-ups

Filed under #524, which closes when the last of them closes. #558 waits for #556, #559 for
#558, #560 for #559 and #557, and #561 for #560.

1. **Chore**, #556 — read the Firestore collections of `local-comp-d3d93`, create the
   service account with the narrowest writing role, and show a self-signed-JWT
   `documents:commit` into a scratch collection from a laptop. The issue records the schema
   and the role (D1, D3).
2. **Feat**, #557 — `QuotaExhaustedError` in the Gemini adapter and a day-spent mark in the
   router, with a recorded 429 as fixture (D5). Waits for nothing.
3. **Feat**, #558 — `climbing_comps` core: `Sighting`, `Competition`, `GymId`, resolution,
   deduplication, the article cache and cursors, the guarded fetcher, `CompetitionStore` with
   the Firestore adapter, the per-run cap and the status and alert path (D1–D8).
4. **Feat**, #559 — the three sources: `climbercontest.de`, `kletter-event.de` and gym
   websites (D3, D6, D8).
5. **Chore**, #560 — deploy: the unit and timer, the manifest with its user and
   credentials, `IPAddressDeny=` measured against the Pi's resolver, `config.example.toml`
   and `.env.example`, `docs/MANUAL_STEPS.md` for both credentials, and `docs/SECURITY.md`'s
   *Data leaving the Pi* and *Fetching third-party pages* (D1, D2, D5, D6, D7).
6. **Feat**, #561 — the image part on `LLMMessage`, the Gemini adapter's inline image, the
   provider's declaration and its checks, and posters in `climbercontest.de` (D9).

## Consequences

**The Pi writes to the public internet for the first time.** What a hostile page can do through
the model is bounded by the schema: plain text in five fields with size limits, never a URL or
an id. The site renders it; that it renders it as text is the site's job, outside this
repository.

**A Firestore key sits on the Pi that can read more than the map**, if follow-up 1 confirms that
IAM is not per collection. It is granted to one unit only, under its own user.

**Gyms become an approval queue the operator works in the site or the console.** A pending gym
written by the Pi shows nothing until approved, if the site filters by status; that it does is
an assumption follow-up 1 checks.

**The free tier enters the platform, fenced off**: one service, its own key, terms line and
ledger, `nonpersonal` routes only. The mail path cannot reach it, because nothing it loads
names it.

**Changing a gym's site breaks a source loudly**, after three runs, instead of quietly emptying
the map.

## Alternatives considered

**(b) The dataset lives on the Pi and the site reads it from there.** Rejected by the maintainer
and by rule 4: the site's browser would need an endpoint on the Pi, which means a public inbound
listener. **Reopens** if the site moves off Firebase.

**(c) The scraper writes a file and something outside this repository publishes it.**
Rejected: it is reading (a) with the dependency hidden in a script nobody reviews. **Reopens**
never.

**`google-cloud-firestore` or `firebase-admin`.** The official clients. Rejected: 21 packages
and 65 MB, a second HTTP stack beside `httpx` and gRPC on the Pi, for a write a REST call does.
**Reopens** if the service needs listeners, transactions or queries the REST API makes awkward.

**The gym registry as platform state on the Pi.** Rejected: it would duplicate what the site
already stores and shows, and approval would need a UI here. **Reopens** if a second consumer
of the gyms appears on the Pi.

**Per-gym CSS selectors, and `beautifulsoup4`, `lxml` or `selectolax` to apply them.** Rejected
in D3. **Reopens** if a run's model calls stay above `max_model_calls` with a warm cache, which
would mean text extraction is too coarse.

**`rapidfuzz` for deduplication.** Rejected for now in D4: one more compiled dependency for a
ratio the standard library computes. **Reopens** if the fixture of real name pairs shows
`difflib` misjudging at 85%.

**A pending-gym sentinel kept, but as a tagged union.** It would type-check. Rejected because
resolution can always produce a real id by creating the pending gym, so there is no state left
to tag. **Reopens** if the Pi loses the right to create gyms.

**A separate vision port.** Rejected in D9. **Reopens** if a vision-only provider has nothing in
common with `complete`.

**Dropping posters.** It would remove D9 entirely. Rejected because `climbercontest.de` puts
times and qualifiers in the poster and not in the text. **Reopens** if follow-up 4 shows the
text carries them after all.

**Calling the free tier from the agent's `[briefing.llm]` table with a `nonpersonal` route.** Possible
under ADR 0020. Rejected: one family has one terms line, so the agent's Gemini would become
`unpaid` too, and the mail path would be one route edit away from a free tier. **Reopens** if
terms become per entry rather than per family.

**A bus topic for competitions.** Rejected in D8: nothing consumes it. **Reopens** when
something on the Pi does.

**Running the scraper more than once a day.** Rejected: competitions are announced weeks ahead,
and each run spends free-tier calls. **Reopens** if the site wants same-day updates.

## Sources

- The body of #524, including the 2026-10-27 reading of `localcomp.live`'s DNS and headers and
  the one-time read of the archived package and its `docs/investigations/`.
- The maintainer's answers of 2026-10-27, recorded on #524: Q1 is (a), a dependency for it is
  acceptable, `localcomp.live` is their app, and they hold the console.
- `uv pip install` of `google-cloud-firestore` and `google-auth` into scratch Python 3.12 venvs,
  2026-10-27: package lists, `du -sh` of `site-packages`, `py.typed` markers; the offline
  `jwt.Credentials.refresh(None)` probe with a generated RSA key.
- `src/home_platform/llm/` (`port.py`, `router.py`, `gemini.py`, `breaker.py`, `ledger.py`),
  `src/home_platform/registry.py`, `src/briefing_agent/config.py`, `config.example.toml`,
  `deploy/systemd/platform-updates.timer`, `docs/SECURITY.md` *Network posture* and *Data
  leaving the Pi*.
- ADR 0002 D3, ADR 0008, ADR 0020 D4 and D8, ADR 0024 D1 and D6.
