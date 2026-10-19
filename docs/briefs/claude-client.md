# Brief for the Claude client subagent: daily mode, results, profile, net layer

Read `HANDOFF.md` and `AGENTS.md` first; their rules bind you. Codex is building the backend in `server/`, `game/admin.html`, `package.json` and `tests/api_test.mjs` at the same time. **Do not touch those.** You own `game/index.html`, and may add client tests under `tests/`. Do not edit `game/shared.js`; if it needs a change, say so in your summary. Already done (keep them): towers crack an egg when toppled, Mender heal 30 → 24.

The API contract (paths, request and response shapes) is in `docs/briefs/codex-backend.md`. The shared rules are in `game/shared.js` (`globalThis.SkyShared`): daily seed, score, XP, levels, cosmetics, callsign checks, caps, `VERSION`. Use them; never re-implement them.

## Musts

- **Offline-first.** On `file://` make **zero** network requests (the stress and UI tests run from `file://`). Over http(s), every backend call fails soft with a short timeout (about 4 s) and the game falls back to guest mode silently. No console errors when the backend is missing.
- Load `shared.js` with a classic `<script src="shared.js"></script>` before the main inline script (module scripts don't load over `file://`).
- Keep `window.SKY` (`simulate`, `bench`, `start`, `state`, `resume`, plus `view`) working. You may add `SKY.daily()` → `{date, seed}` and `SKY.endMatch()` (forces the current match to finish, for e2e tests).
- Cosmetic rendering must not call `g.rng()` (use `Math.random`), so it never perturbs the simulation. Never touch sim code paths for cosmetics.
- Never show an email. Show the callsign only.
- Phone width: no horizontal page scroll; touch controls still work.

## Build

1. **Net layer.** `anonId` in localStorage (`skyclutch.anon`), `sessionId` per page load. Event queue in localStorage (`skyclutch.events`, cap 500), flushed in batches of ≤ 50 to `POST /api/events` at boot, after each match, and on `visibilitychange` → hidden (`navigator.sendBeacon` with a JSON Blob is fine). Events: `session_start` at boot; `match_start` when a human match starts (`props: {mode, hero}`); `match_end` at results (`props: {mode, hero, placement, eggs, kills, duration}`). Spectating and the attract loop are not matches. On `file://` the queue still fills (capped) but is never sent.
2. **Daily challenge.** A "Daily challenge" button beside Play. Seed = `SkyShared.dailySeed(SkyShared.utcDate())`, 4 teams, the date fixed when the match starts. Show today's date on the button or near it. Local record in localStorage `skyclutch.daily` `{date, firstScore, best, attempts}` so guests see their own daily score offline.
3. **Results screen.** Keep what's there. Add: this match's score (`SkyShared.score({placement, eggs: me.banked, kills: me.kills})`), XP gained with a level progress bar, newly unlocked cosmetics, and for daily matches the daily rank. Signed in: `POST /api/match` with `{mode, date, seed, hero, placement, eggs, kills, duration, version: SkyShared.VERSION}` and show the server's `xpGained`, `unlocked`, `rank`, `counted` (say plainly when a daily replay doesn't count: only the first daily run counts). Guest: compute XP, level and unlocks locally (`SkyShared.xpForMatch`, `levelForXp`, `newlyUnlocked`) and store them in the existing `skyclutch.career` object (add `xp`, `matches`, `dailyDays[]`; keep `played/wins/best` intact). Guests over http(s) with a reachable backend see "Sign in to join today's leaderboard" linking to `/signin-with-chatgpt`; on `file://` or with no backend, no sign-in prompt.
4. **Profile and leaderboard in the menu.** Compact, fits the existing card. Shows callsign (signed in, editable with `SkyShared.validCallsign`, `POST /api/profile`, show 409 as "That callsign is taken") or "Guest"; level and XP bar; a cosmetics picker for nest skin and trail (owned items selectable, locked ones show their unlock rule). Sign in / Sign out links (`/signin-with-chatgpt`, `/signout-with-chatgpt`) only when the backend answered. A leaderboard view with Daily and All-time tabs from `GET /api/leaderboard`; offline it says "Leaderboards need a connection."
5. **Cosmetics in play.** Equipped nest skin tints the player's own team nest (`drawNest`); equipped trail draws a short fading trail behind the human player while moving. Rendering only.
6. Update the menu eyebrow from "Prototype 0.2" to the shared `VERSION`.

## Tests

- `python tests/stress.py 300` must stay green (team-slot chi² < 7.81, every hero 20–30%, 0 invalid, 0 errors) and `python tests/ui.py` must pass with no page errors and `sw == cw` on mobile.
- Add `tests/client_net.py` (Playwright, Python): serve `game/` over a local `http.server` on a free port and mock `/api/*` with `page.route`. Check: guest mode with the backend down (all `/api/*` abort) has no console errors and the daily button works; signed-in mock shows the callsign and never an `@`; a daily match finished via `SKY.endMatch()` posts a valid `/api/match` body (passes `SkyShared.validateMatch` when evaluated in the page) and the results show score, XP and rank; events are batched to `/api/events` with valid ids; on `file://` zero requests leave the page except Google Fonts.

## When done

Reply with a short summary: what changed (by area), test output (stress key lines, ui result, client_net result), and anything you think `shared.js` or the API should change.
