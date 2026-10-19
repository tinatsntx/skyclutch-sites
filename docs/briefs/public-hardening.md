# Brief: hardening for a public audience

Tina chose a **public** audience. Codex's review found the build is not ready for that. This brief fixes it. Rules from `HANDOFF.md` and `AGENTS.md` still bind, as do the original briefs. Two builders work in parallel on separate files:

- **Codex (server):** `server/*`, `tests/api_test.mjs`, `game/admin.html`, `server/README.md`.
- **Claude subagent (client):** `game/index.html`, `tests/client_net.py`.
- Claude Code (orchestrator) owns `game/shared.js` and `tests/e2e.py`. Don't edit them.

## Already changed in `game/shared.js`

- `validateMatch` now also caps kills at `killCap(duration)` = min(30, 3 + ⌊duration/6⌋) and eggs at `eggCap(duration)` = min(25, 2 + ⌊duration/12⌋).
- Callsigns are no longer free text. `validCallsign` accepts `"<Adjective> <Noun>"` or `"<Adjective> <Noun> <N>"` (N = 2–99) from `CALL_ADJ` and `CALL_NOUN`, or the generated `Pilot-<10 hex>`. This removes offensive names without needing moderators.

## Server (Codex)

1. **Match attempts.** `POST /api/match/start {mode, date (daily only), seed, hero}` → `{attemptId}`. Sign-in required. Validate mode, hero and seed (daily: `seed === S.dailySeed(date)`, date today or yesterday UTC). Add table `attempts(id, player_id, mode, date, seed, hero, started_at, used_at, first_daily)`. `first_daily` = 1 only if the player has no earlier daily attempt for that date, set atomically. At most 20 attempts per player per rolling 10 minutes (429).
2. **`POST /api/match` requires `attemptId`.** The attempt must belong to the player, be unused, match mode, seed, date and hero, have started within the last 20 minutes, and satisfy `now - started_at >= (duration - 3) * 1000`. Mark it used atomically, in the same batch as the insert, so it can be used only once. Daily `counted` becomes `attempt.first_daily`: **the first daily run you start counts**, so quitting a bad run and restarting doesn't help. Keep the rolling 12-matches cap. Errors are `{error:'invalid', fields:['attemptId']}` or `fields:['duration']`.
3. **Events.**
   - Every event carries `id` (`[A-Za-z0-9_-]{8,64}`). Store it with `UNIQUE(anon_id, event_id)` and `INSERT OR IGNORE`, so retries are safe. Return `{accepted: <inserted>, duplicates: <ignored>}`.
   - Quotas return 429 `{error:'quota'}`:
     - ≤ 300 events per anon id per UTC day.
     - ≤ 60 `match_start` per session.
     - ≤ 5000 events per network per UTC day. The network key is the hex SHA-256 of (client IP + day). The IP is `cf-connecting-ip`, else the first hop of `x-forwarded-for`. Skip this quota when neither header is present (local dev).
   - Keep counters in a small table `quotas(key, day, n)`. **Never store a raw IP.**
4. **Retention without full scans.** Compute it with SQL aggregates: each anon id's first day and first session, distinct (anon id, day) pairs, and `match_start` counts per session. Don't load every event row. Keep the response shape the same.
5. Update `tests/api_test.mjs`: attempt flow (wrong owner, reuse, too fast, expired, mismatched seed or hero, daily first-started-counts even when submitted second), duration-scaled caps, event dedup and each quota, new callsign rules, retention unchanged on the existing fixture. Keep the "no `@` in any response" sweep. Update `server/README.md` with the new endpoint.

## Client (Claude subagent)

1. When a signed-in human match starts and the backend answered, call `POST /api/match/start` and keep the `attemptId` on the match. If that call fails, the match still plays. At results, say "Couldn't reach the server, so this run isn't on the leaderboard." and don't post `/api/match`. Send `attemptId` in the `/api/match` body.
2. Daily wording: "Only the first daily run you start each day counts."
3. Callsign editor: replace the text field with selects for adjective, noun and an optional number (none, 2–99) built from `SkyShared.CALL_ADJ`, `CALL_NOUN`. A 409 shows "That callsign is taken. Try adding a number."
4. Event queue:
   - Give each event an `id` when it's created.
   - After a 2xx, remove only the acknowledged ids, re-reading the queue from storage so two tabs can't delete each other's events.
   - The `sendBeacon` on hide sends but deletes nothing (the server dedups resends).
   - On 400, 413 or 429, drop that batch's ids so the queue can't get stuck.
5. Load Google Fonts only over http(s): inject the `<link>` tags from script when `location.protocol !== 'file:'`. Then `file://` makes **zero** requests. Tighten `client_net.py` to assert exactly that.
6. Update `tests/client_net.py` for all of the above. `python tests/ui.py` and `python tests/stress.py 300` must stay green.

## When done

Reply with a short summary: what changed, the exact test counts, and anything still open.
