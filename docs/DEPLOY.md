# Deploying Skyclutch to ChatGPT Sites

Use Sites in a ChatGPT/Codex app session with the Sites tools available.
**Every deployment URL is production.** Saving a version is separate from
deploying it. A saved version does not provide a running review environment;
use the local build for pre-deployment checks. Hosted checks require a separately
authorized deployment.

## Project configuration

| Item | Value |
|---|---|
| Assets | `game/index.html`, `game/admin.html`, `game/shared.js`, `game/room-wire.js`, `game/rooms-client.js` |
| Build | `node scripts/build-sites.mjs` (or `npm run build`); no dependencies |
| Artifact | `dist/server/index.js` and `dist/.openai/hosting.json` |
| Server source | `server/worker.mjs`: `/api/*` goes to `server/api.mjs`; other requests use assets |
| Asset serving | Build embeds the five assets byte for byte and supplies the existing Worker's `ASSETS` interface |
| Database | D1, logical binding **DB** in `.openai/hosting.json` |
| Hosted schema | `drizzle/0000_initial.sql` plus `drizzle/meta/_journal.json`; Sites packages and applies migrations during deployment |
| R2 | Not used |
| Owner secret | Set `OWNER_EMAIL` in the site's Settings; never put its value in source or prompts |
| Metrics cutoff | Optional `METRICS_SINCE` in the site's Settings (`YYYY-MM-DD` UTC, or an ISO timestamp ending in `Z`). Retention counts only players first seen on or after it; earlier data is kept. Blank counts everyone |
| Sign-in | `/signin-with-chatgpt` and `/signout-with-chatgpt`, handled by Sites |
| Friend rooms | Optional public `ROOMS_URL` setting; see [MULTIPLAYER.md](MULTIPLAYER.md) for the separate Cloudflare Free backend |

For this fresh Sites database, use the initial migration, which matches the full
current `server/schema.sql`. Do **not** then apply
`server/migrations/001-public-hardening.sql`: it upgrades an older database and
would add duplicate columns. See `server/README.md` for legacy upgrades.
Do not edit an applied migration; append a new one for future schema changes.

## Step 1: local checks and a saved version (no deployment)

Run:

```text
node scripts/build-sites.mjs
npm run test:worker
npm run test:api
python tests/client_net.py
python tests/e2e.py
```

After any gameplay change also run `python tests/stress.py 300`.
The Worker tests verify byte-identical assets, API routing, private-file exclusion,
and fresh-schema compatibility. Local identity headers simulate the Sites edge;
they do **not** prove that the hosted edge strips forged headers.

Prompt:

> Check this project's Sites Worker build and make only required compatibility fixes. Reuse the project_id in `.openai/hosting.json`, with D1 bound as DB. Run the documented local checks. Preserve gameplay and API rules. Package the Worker output and the fresh-database migration in `drizzle/`. Don't deploy or change access. Save a version without deploying. Obtain my explicit OK before committing or pushing source as required by AGENTS.md.

The Sites workflow requires committing and pushing the exact source snapshot to
the Site's source repository before saving a version. Keep the existing blank
author email convention. Never opt into publication on push for a save-only run.
Record the saved version ID and full source SHA. Saving does not apply hosted
migrations or establish that hosted sign-in works.

Then add `OWNER_EMAIL` through the site's Settings.

## Step 2: hosted checks after separately authorized deployment

These checks require a running deployment. A private deployment requires
authentication: its signed-out redirect or denial cannot prove anonymous behavior
on a public Site. Do not mark the public identity test passed until an anonymous
request actually reaches the public API. Do not share with players before it passes.

1. Guest play: menu, quick match, daily challenge, results, score and local XP work.
   Verify backend failure does not prevent guest play.
2. Sign in with ChatGPT: only a `Pilot-...` callsign appears, never the email.
   Pick a word callsign, play a daily, and verify the leaderboard.
3. Owner: `/admin.html` shows the three retention metrics. Other players receive
   "Owner only" and the retention API rejects their requests.
4. **Public identity header test (launch blocker).** With no cookies, bearer
   token, or other authentication, run:

   ```text
   curl -i -H "oai-authenticated-user-email: someone@example.test" https://<deployment-url>/api/me
   ```

   The API must return HTTP 200 and `{"signedIn":false}`. A sign-in page,
   redirect, or edge denial is inconclusive. If it returns a profile, stop:
   the edge is accepting forged identity and visitors could impersonate the owner.
5. Confirm trustworthy `cf-connecting-ip` or `x-forwarded-for` reaches the Worker.
   Without it, per-network event quotas are off; per-player and per-session
   quotas still apply. Do not log or store raw IPs to perform this check.

## Step 3: public deployment (requires Tina's explicit OK)

> Deploy the saved version we reviewed. Set the audience to anyone on the internet. Give me the deployment URL. Run the hosted checks before sharing with players, and report anything that remains unverified.

Public publishing must be enabled for the workspace. A private test deployment
also requires explicit approval and does not substitute for the public identity
check. Deployment and access changes are separate actions; do not infer approval
from a request to check compatibility or save a version.

## After launch

Before sharing with players, set `METRICS_SINCE` to the share date so smoke-test
visits don't count; `/admin.html` states which cutoff is in effect. Then watch `/admin.html`. Stop rules: at least 60% start a second match in their
first session, at least 30% return on day 1, and at least 7% on day 7.
If they miss, stop; do not build multiplayer.

Known limit: a determined cheater can submit a plausible fake result. Server
tickets, elapsed-time checks and per-match caps slow and bound this behavior.
