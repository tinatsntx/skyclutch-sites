# Skyclutch → ChatGPT Sites: handoff

Owner: Tina. Moved on 2026-10-19 from a Claude cloud session into this folder so the build can run locally in Claude Code, next to Codex CLI.

Current scope update (2026-10-20): Tina approved Cloudflare Free friend rooms:
keep the game on Sites, two humans on one flock, six bots filling the other slots.
This supersedes the original multiplayer exclusion below. See
`docs/MULTIPLAYER.md`; offline solo play and the existing ranked daily remain.

## Where things stand

- **Game:** Skyclutch v3. It merges Honor of Kings (hero roles, skill + ultimate, in-match levels, towers guarding a base) with Free Fire (short battle royale, shrinking zone, duos, runs on low-end devices). Tina ruled out Roblox (a platform, not one game) and Minecraft.
- **Code:** single-file HTML5 canvas game in `game/index.html`. Bots only, 4 teams of 2, about 3-minute matches, desktop + mobile touch controls. No dependencies except Google Fonts.
- **Live copy of v3:** https://claude.ai/artifact/FkSjZCJMXyRbPyP9NPYCMR
- **Go/no-go doc:** https://claude.ai/code/artifact/443e2fc8-c80d-4cdb-9112-bc709362557c
  - Verdict: **No-Go** on a self-published real-time multiplayer launch (lobby liquidity, cost, crowded field: Brawl Stars, BedWars, Egg Wars, Farlight 84, etc.).
  - Recommended next step: a **capped, bots-first test on ChatGPT Sites**. That is this build.

### v3 stress results (300 bot matches, headless Chromium)

| Check | Result |
|---|---|
| Win share by team slot | chi² 5.17 (critical 7.81) → fair |
| Hero win rates (fair = 25%) | Guardian 23.4, Ranger 23.0, Striker 25.5, **Mender 28.0** (a bit high) |
| Match length | median 178 s; 93% end by last team standing, 7% on the timer |
| Raids | 2.5 egg steals and 2.2 towers down per match |
| Integrity | 0 invalid states; bot stuck events ≈ 0 |
| Performance | sim step 0.04 ms at 8 players, 0.19 ms at 128; no heap growth over 80 matches |

## Goal of this build

Answer one question cheaply: **do people come back to a bots-first version?** Share with 30–50 players, invite-only first.

Stop rules (miss them → stop; don't build multiplayer):
- ≥ 60% of new players start a second match in their first session
- ≥ 30% return on day 1
- ≥ 7% return on day 7

Out of scope: real-time multiplayer, payments, ads, more heroes.

## Scope

**Gameplay (client)**
1. A toppled tower cracks one of that team's eggs, so raids matter.
2. Trim Mender (Mend heals 30 → about 24, or shorten Sanctuary) so its win rate moves toward 25%. Rerun the stress test.
3. Daily challenge: one seed per UTC day, same island for everyone. Score formula (placement + eggs banked + kills) lives in one shared function used by client and server.
4. Results screen: daily rank, XP gained, unlocks.

**Backend (Sites + D1)**
5. Optional Sign in with ChatGPT. Guest play must keep working fully offline (today's localStorage career stays).
6. Profile: callsign (never show the email), XP and level, cosmetics earned by milestones (nest skins, trail colors). No purchases.
7. Leaderboards: daily (per seed) and all-time.
8. Retention events into D1, plus an owner-only stats page that computes the three stop-rule numbers.

**Tests**
9. Keep the stress suite green; add API tests and one end-to-end run (sign-in simulated by setting the identity header locally).

## Verified Sites facts

Source: learn.chatgpt.com/codex/sites (overview, creating-a-site, data-and-connections, publishing-and-sharing, managing-a-site), read 2026-10-19.

- **Where deploys happen:** creating, saving, deploying and managing a site happens in ChatGPT on the web or the desktop app, by mentioning `@Sites` or saying "website" in a prompt. The docs say there is **no Sites management view in the Codex CLI or IDE extension**; those are for editing and testing locally before publishing.
- **Local project:** in the desktop app, open **sites** and start from a compatible local project. Example prompt from the docs: "Deploy this project with sites. Check whether it is compatible, make any required changes, and give me the deployment URL."
- **Every deployment URL is production.** To review first: "Save a version without deploying it so I can review it." Versions of a local project are tied to the Git commit used for the build.
- **`.openai/hosting.json`** stores the project link (`project_id`, added once Sites provisions the hosted project) and storage binding names, e.g. `"d1": "DB"`, `"r2": null`. Never put secrets in it. Secrets go in the site's Settings (More actions → Settings); keep `.env` and `.env.example` aligned for local dev.
- **Sign in with ChatGPT:** link to `/signin-with-chatgpt` and `/signout-with-chatgpt`. The server receives identity in request headers `oai-authenticated-user-email` and (optional) `oai-authenticated-user-full-name`. Do authorization on the server.
- **Storage:** D1 relational database (10 GB per site) and R2 object storage. Protocols: HTTP, HTTPS, WebSockets; no raw TCP.
- **Analytics:** visitors and page views are built in, but not retention, hence our own events table.
- **Audience options:** owner + workspace admins (default), selected users or groups, invited external viewers, anyone in the workspace, anyone on the internet (only if public publishing is enabled).
- **Policy:** don't target children under 13. Card data only through a third-party processor (not relevant; no payments).
- **Still unknown:** the exact server runtime and project layout (third-party write-ups say Cloudflare Workers). Resolve it by letting Sites check compatibility or scaffold a starter, then fit the backend to that. Don't guess a framework.

## Proposed API (adjust to the runtime Sites provides)

```
GET  /api/me                 → {signedIn, callsign, xp, level, cosmetics[], equipped}
POST /api/profile            {callsign, equipped}
GET  /api/daily              → {date, seed}
POST /api/match              {mode:'daily'|'quick', seed, hero, placement, eggs, kills, duration, version}
                             → {xpGained, unlocked[], rank}
GET  /api/leaderboard        ?board=daily&date=YYYY-MM-DD  |  ?board=all
POST /api/events             [{type, ts, sessionId, anonId, props}]   batched; session_start, match_start, match_end
GET  /api/admin/retention    owner only (email header must equal env OWNER_EMAIL)
```

- **D1 tables:** `players(id, email, callsign, xp, created_at, last_seen)`, `matches(...)`, `daily_scores(...)`, `unlocks(player_id, item, at)`, `events(...)`.
- **Guests:** anonymous id in localStorage. Events are allowed; the leaderboard requires sign-in.
- **Anti-cheat:** plausibility caps only (max kills and eggs per match, duration bounds, one counted daily submission per player per day). Enough for a 50-person test.

## Team plan (Tina's request)

- **Claude Code** orchestrates and uses its own subagents for the client changes and tests.
- **Codex CLI** builds the backend and does an independent code review, using its own subagents.
  - `gpt-6.1-sol` is already the default model in `~/.codex/config.toml`; `multi_agent = true`, subagent default `gpt-5.6-terra`.
  - Example: `codex exec -C C:\Users\mstin\code\skyclutch-sites "<task>"`
  - Heads-up: that config also sets `approval_policy = "never"` and `sandbox_mode = "danger-full-access"`, so Codex runs commands without asking. `AGENTS.md` here limits it to this folder and forbids deploying.
- **Final step:** deploy from the ChatGPT desktop app (sites), or a Codex/ChatGPT app session using `@Sites`, after Tina picks the audience. Per the docs, Codex CLI can't do this step.

## Running the tests locally (Windows)

```
pip install -r requirements-dev.txt
python -m playwright install chromium
python tests/stress.py 300     # balance, fairness, scale, memory, render bench
python tests/ui.py             # desktop + mobile play-through, screenshots in tests/out/
```

The game exposes `window.SKY` for tests: `simulate`, `bench`, `start`, `state`, `resume`. Keep it working.
