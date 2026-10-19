# Local backend runtime

Requires Node 24 or later. The local D1 shim uses Node's built-in `node:sqlite`
module and was tested with Node 24.12.

Create a git-ignored `.env` at the project root if owner access is needed:

```text
OWNER_EMAIL=
```

Leave it empty to disable owner access locally. Do not put credentials or other
secrets in this repository. Run the local server with `npm run dev`, then open
`http://localhost:8787`. Run API tests with `npm run test:api`.

For local tests only, identity is supplied through the request's Sites identity
header. The development server trusts that header so tests can simulate a
signed-in request; it must never be treated as client-authenticated in a real
deployment. The deployed host must strip client-supplied identity headers.

By default development data is stored in the git-ignored
`.wrangler/dev.sqlite`. Set `DB_PATH=:memory:` for a temporary database, or set
`PORT` to change the listening port. The schema creates its tables when the
local database opens. The exact ChatGPT Sites server runtime and its schema
provisioning process are still unverified; this repository has not deployed or
provisioned any remote storage.


## Match attempts and results

`POST /api/match/start` requires sign-in and accepts `{mode, seed, hero}`,
plus `date` for daily mode. Daily seeds must match the shared rules, and the
date must be today or yesterday UTC. The response is `{attemptId}`. At most
20 attempts can start per player in a rolling ten minutes (429).

Send that `attemptId` with the existing `POST /api/match` result fields:
`{attemptId, mode, date, seed, hero, placement, eggs, kills, duration, version}`.
The attempt must belong to the player, match the run, remain unused, and be
at most 20 minutes old. Server elapsed time must cover `duration - 3` seconds.
Invalid attempts return 400 `{error:"invalid",fields:["attemptId"]}`; runs
submitted too soon return `fields:["duration"]`. Consumption, match insertion,
daily scoring and XP awards share an atomic D1 batch. The rolling cap of
12 completed matches per player per ten minutes still applies.

Only the first daily run **started** for a date counts for that date's score
and bonus XP. Restarting or submitting a later run first cannot replace it.
Non-counted runs still earn normal XP.

## Retry-safe events and quotas

Each event in `POST /api/events` must include an `id` of 8–64 characters from
`[A-Za-z0-9_-]`. The response is `{accepted, duplicates}`. Retrying an event
with the same `(anonId, id)` does not add another row or consume quota.
Database triggers enforce limits atomically; a rejected batch rolls back in
full and returns 429 `{error:"quota"}`:

- 300 events per anonymous id per UTC receipt day.
- 60 `match_start` events per session across all days.
- 5000 events per network per UTC receipt day.

Network identity is the hex SHA-256 of the client IP concatenated with the
UTC receipt day. `cf-connecting-ip` takes precedence over the first hop of
`x-forwarded-for`. Only the hash is stored; raw IPs are never stored. Without
either header, local requests skip the network limit. The production host
must supply trustworthy IP headers as well as strip spoofed identity headers.
Client timestamps still determine retention event days within the accepted
window, but cannot change the receipt-day quotas.

Retention uses SQL aggregates of first days/sessions, distinct visitor days,
and per-session match starts. The API returns only cohort aggregates with
the existing response shape, so `game/admin.html` needs no change.

## Schema upgrades

The local shim automatically upgrades the previous event schema and preserves
its history, using `migrations/001-public-hardening.sql` before `schema.sql`.
For an existing remote database, apply that migration **once**, then the full
schema; for a fresh database apply only `schema.sql`. Historical event ids
become dedup ids and existing receipt-day/session counters are backfilled.
Historical network counters cannot be reconstructed because no IP was stored.
Existing matches and daily scores are preserved; an existing daily score also
reserves that date so it cannot be replaced after upgrade. Match attempts begin
when this upgrade is applied. No remote migration or provisioning has been run.
