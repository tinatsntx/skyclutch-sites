# Brief for Codex: Skyclutch backend (Sites + D1)

Read `HANDOFF.md` and `AGENTS.md` first; their rules bind you. You own the backend and its tests. Claude Code owns the client (`game/index.html`) at the same time, so **do not edit `game/index.html`, `tests/stress.py`, `tests/ui.py` or `game/shared.js`**. If `shared.js` needs a change, say so in your final summary instead.

Hard limits: work only inside this folder; no deploys, no Sites versions, no publishing; do not use any MCP server (Render, Notion, etc.); no `npm install` or other downloads (zero dependencies); no git commits; no secrets or real emails in code or fixtures (use `owner@example.test`, `alice@example.test`, ...).

## Runtime assumption

Sites' exact runtime is not confirmed. Third-party write-ups say Cloudflare Workers and the hosting file uses a D1 binding called `DB`, so write a **Workers-style module worker** and keep the logic portable:

- `server/api.mjs`: `export async function handle(request, env, opts)` → `Response` for every `/api/*` route. Uses only the Fetch API (`Request`, `Response`, `URL`, `crypto.subtle`, `crypto.randomUUID`) and `env.DB` with the D1 subset `prepare(sql).bind(...).first()/all()/run()` and `env.DB.batch([...])`. `opts.now` (ms) overrides the clock for tests.
- `server/worker.mjs`: `export default { fetch(request, env, ctx) }`. `/api/*` → `handle`; everything else → `env.ASSETS.fetch(request)` when present (static files live in `game/`), else 404.
- `server/schema.sql`: idempotent `CREATE TABLE IF NOT EXISTS` + indexes.
- `server/d1-shim.mjs`: D1 subset over `node:sqlite` (`DatabaseSync`), for local dev and tests only.
- `server/dev.mjs`: local server on `http://localhost:8787` (port from `PORT`). Serves `game/` statically (`/` → `game/index.html`), routes `/api/*` to `handle` with a SQLite file under `.wrangler/dev.sqlite` (git-ignored; `:memory:` when `DB_PATH=:memory:`). Reads `OWNER_EMAIL` from a git-ignored `.env`. Stub `GET /signin-with-chatgpt` and `/signout-with-chatgpt` as redirects to `/` (locally, identity comes from the request header the test sets).
- `.env.example` with `OWNER_EMAIL=` (empty). Root `package.json` with no dependencies, **no `"type": "module"`** (use `.mjs`), scripts `dev` and `test:api`.
- Import the shared rules with a side-effect import, `import '../game/shared.js'`, then `const S = globalThis.SkyShared`. All scoring, XP, levels, cosmetics, callsign checks, caps and the daily seed must come from `S`; never re-implement them.
- Do not create `.openai/hosting.json`; Sites writes it at provisioning.

## Identity

- Signed in when header `oai-authenticated-user-email` is present and non-empty. Normalize (trim, lowercase).
- **Never store or return the raw email.** Store `email_hash` = hex SHA-256 of the normalized email. No response body may contain an email or an `@` from one.
- New players get a callsign like `Pilot-4821` (random, unique), never derived from the email or full name.
- Owner = normalized header email equals normalized `env.OWNER_EMAIL`. If `OWNER_EMAIL` is unset or empty, nobody is owner.
- Note in your summary: this trusts that Sites strips any client-supplied identity header. That must be verified before launch.

## Tables (adjust names if you must, keep the meaning)

- `players(id TEXT PK, email_hash TEXT UNIQUE, callsign TEXT, callsign_lc TEXT UNIQUE, xp INT, equipped TEXT JSON, created_at INT, last_seen INT)`
- `matches(id, player_id, mode, date NULL, seed, hero, placement, eggs, kills, duration, score, xp_gained, version, counted INT, created_at)`
- `daily_scores(date, player_id, score, match_id, created_at, PRIMARY KEY(date, player_id))`: only the **first** valid daily submission per player per UTC date counts.
- `unlocks(player_id, item, at, PRIMARY KEY(player_id, item))`
- `events(id, type, ts, day TEXT 'YYYY-MM-DD', session_id, anon_id, player_id NULL, props TEXT, received_at)` + indexes on `(anon_id, ts)` and `(session_id)`.

## API

All JSON, all errors `{error: "<code>"}` with a fitting status. Check methods (405), cap bodies at 64 KB (413), no CORS headers (same origin only), parameterized SQL only.

```
GET  /api/me        signed out → {signedIn:false}
                    signed in  → upsert player, touch last_seen →
                    {signedIn:true, callsign, xp, level, cosmetics:[ids], equipped:{nest,trail},
                     stats:{matches, wins, dailyDays}, daily:{date, played, score|null, rank|null}}
POST /api/profile   {callsign?, equipped?} (sign-in required, 401 otherwise)
                    callsign: S.validCallsign, unique case-insensitively (409 'callsign_taken')
                    equipped: S.validEquip against the player's owned cosmetics
                    → same shape as /api/me
GET  /api/daily     → {date, seed}  (today UTC, S.dailySeed)
POST /api/match     {mode, date (daily only), seed, hero, placement, eggs, kills, duration, version}
                    sign-in required (guests keep local progress only)
                    S.validateMatch → 400 {error:'invalid', fields:[...]}
                    daily: date must be today or yesterday UTC (a match can cross midnight)
                    rate limit: at most 12 matches per player per rolling 10 minutes (429)
                    firstDaily = no daily_scores row yet for (player, date)
                    xpGained = S.xpForMatch(m, firstDaily); stats before/after → S.newlyUnlocked
                    → {xpGained, xp, level, unlocked:[ids], counted:firstDaily, rank:<daily rank or null>, score}
GET  /api/leaderboard ?board=daily&date=YYYY-MM-DD | ?board=all
                    daily: top 50 by score desc, earlier submission wins ties
                    all: top 50 by xp desc, earlier created_at wins ties
                    → {board, date?, rows:[{rank, callsign, level, score|xp}], me:{rank, ...}|null}
POST /api/events    array of 1..50 {type: session_start|match_start|match_end, ts (ms), sessionId, anonId, props?}
                    guests allowed; ids are 8..64 chars of [A-Za-z0-9_-]; props JSON ≤ 1 KB
                    use client ts when within [now-7 days, now+5 min], else server time; day = UTC date of that
                    attach player_id when signed in → {accepted:n}
GET  /api/admin/retention   owner only (403 otherwise)
```

### Retention math (owner page)

Identity for retention is `anon_id` (it covers guests). For each anon id: `firstDay` = day of its earliest event, `firstSession` = session of its earliest `session_start`.

- **Second match in first session**: share of new players with ≥ 2 `match_start` events in `firstSession`. Target ≥ 60%.
- **Day-1 return**: among players whose day `firstDay+1` has fully ended (UTC), share with any event on `firstDay+1`. Target ≥ 30%.
- **Day-7 return**: same with `firstDay+7`. Target ≥ 7%.

Return `{asOf, newPlayers, secondMatch:{eligible, hit, rate, target:0.6, pass}, d1:{...target:0.3}, d7:{...target:0.07}, cohorts:[{day, newPlayers, secondMatch, d1, d7}]}`. `pass` is `null` when `eligible` is 0.

`game/admin.html`: small standalone page (same visual tone as the game is nice, not required) that fetches `/api/admin/retention` and shows the three numbers against their targets with pass/fail, plus the cohort table. On 403 show "Owner only." and nothing else. No emails anywhere.

## Tests

`tests/api_test.mjs` with `node:test` against `handle` + the shim on `:memory:`, setting identity headers directly. Cover at least: guest `/api/me`; sign-in creates a player with a generated callsign; callsign rules and uniqueness; equip rules; every cap in `validateMatch`; daily seed mismatch rejected; daily first-counts-only; xp/level/unlock math matches `S`; rate limit; leaderboard order, ties and `me`; events validation and day bucketing; retention math on a crafted event set with `opts.now`; admin 403 for non-owner and when `OWNER_EMAIL` is unset; and a sweep asserting **no response body from any test contains `@`**. Run with `node --test tests/api_test.mjs`; it must pass.

## When done

Reply with a short summary: files added, how to run dev + tests, test results (paste the pass/fail counts), anything in `shared.js` you think should change, and open risks.
