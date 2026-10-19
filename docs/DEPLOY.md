# Deploying Skyclutch to ChatGPT Sites

Deploys happen in the **ChatGPT desktop app** (open **sites**, start from this local project) or in a Codex/ChatGPT app session using `@Sites`. Codex CLI can't do this step. **Every deployment URL is production**, so save a version for review first.

## What Sites needs to know

| Item | Value |
|---|---|
| Static files | `game/` (`index.html` is the game, `admin.html` the owner stats page, `shared.js` the shared rules) |
| Server entry | `server/worker.mjs`, a Workers-style module worker: `/api/*` → `server/api.mjs`, everything else → static assets (`env.ASSETS`) |
| Database | D1, binding name **`DB`**. Schema: `server/schema.sql`, then `server/migrations/001-public-hardening.sql` |
| R2 | not used |
| Secret | `OWNER_EMAIL` = Tina's ChatGPT sign-in email. Set it in the site's **Settings** (More actions → Settings), never in code or `.openai/hosting.json` |
| Sign-in | links already point at `/signin-with-chatgpt` and `/signout-with-chatgpt` |
| Dependencies | none |

## Step 1: compatibility check and a review version (no deploy)

Paste into the ChatGPT desktop app, in sites, with this folder open:

> Check whether this project is compatible with sites and make any required changes. The game is static files in `game/`, and the backend is a Workers-style module worker at `server/worker.mjs` that uses a D1 database bound as `DB` (schema in `server/schema.sql`, then `server/migrations/001-public-hardening.sql`). It has no npm dependencies. Keep the server logic in `server/api.mjs` and `game/shared.js` unchanged unless the runtime requires it, and tell me exactly what you changed and why. Don't deploy. Save a version without deploying so I can review it.

Then, in the site's Settings, add the secret `OWNER_EMAIL`.

## Step 2: check the saved version before going public

1. Play as a guest: the menu, a quick match and the daily challenge all work, and results show score and XP.
2. Sign in with ChatGPT: a `Pilot-…` callsign appears and your email is never shown. Pick a word callsign, play a daily, and check you're on the daily leaderboard.
3. Open `/admin.html` signed in as the owner: you see the three stop-rule numbers. Signed out, or as anyone else, it says "Owner only."
4. **Identity header test (blocker if it fails).** From a signed-out browser, send a request that carries a fake identity header and confirm the server ignores it:
   ```
   curl -s -H "oai-authenticated-user-email: someone@example.test" https://<review-url>/api/me
   ```
   It must return `{"signedIn":false}`. If it returns a profile, Sites isn't stripping client headers, and anyone could pose as anyone (including the owner). Stop and report it.
5. Ask Sites whether `cf-connecting-ip` (or `x-forwarded-for`) reaches the server. Without it, the per-network event quota is off. The per-player and per-session quotas still apply.

## Step 3: deploy publicly

> Deploy the reviewed version of this site. Set the audience to anyone on the internet. Give me the deployment URL.

Public publishing must be enabled for the workspace; if it isn't, Sites will say so.

## After launch

- Watch `/admin.html`. Stop rules: ≥ 60% start a second match in their first session, ≥ 30% return on day 1, ≥ 7% on day 7. If they miss, stop; don't build multiplayer.
- Known limit: the game runs in the browser, so a determined cheater can still submit a plausible fake result. Server tickets, real-time checks and per-match caps make that slow and bounded, not impossible.
