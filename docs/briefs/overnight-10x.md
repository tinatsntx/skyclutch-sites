# Overnight brief: make Skyclutch 10x better

Tina asked, before going to sleep: "your goal is to 10x this game tonight while i sleep so i wake up to something really AMAZING". The north star is the test's own question: **do players come back?** Every phase should make the first match delightful, make a second match irresistible, and give a reason to return tomorrow.

Read `HANDOFF.md`, `AGENTS.md` and `docs/STORY.md` first. The look and the story are already in place: chibi story birds (Guardian = puffin, Ranger = owl, Striker = swift, Mender = dove), flocks, the Clutch, roosts and caravans. Build on them.

## Rules for every phase

- **Files.** Client phases edit only `game/index.html`, plus their own test files under `tests/`. The server task edits only `server/*`, `tests/api_test.mjs`, `tests/worker_test.mjs` and `scripts/` when needed. Nobody else edits `game/shared.js`; the orchestrator owns it.
- **No commits, pushes or deploys.** The orchestrator verifies, commits and pushes each phase. Nothing is deployed tonight.
- **The simulation is sacred.** `SKY.simulate` with no human must stay byte-identical: `python tests/stress.py 300` must print `chi2(df3) 1.95` and hero win rates guardian 23.3, ranger 25.3, striker 24.3, mender 27.0, with 0 invalid and 0 errors. Rendering, audio and UI code must never call `g.rng()`; use `Math.random`. Phase 3 is the only phase allowed to change bot behaviour, and only in human matches (see Phase 3).
- **Speed.** Low-end phones matter. Keep `SKY.bench` render averages within about 1.2× of the current numbers. Cache static drawing.
- **Offline-first.** No new network requests and no external assets. Music and sound are synthesized with WebAudio. On `file://` the game must still make zero requests.
- Keep `window.SKY` working (`simulate`, `bench`, `start`, `state`, `resume`, `daily`, `endMatch`, `flushEvents`).
- **Phone layout.** No sideways scroll at 390 px, and touch works for every new control.
- No payments, no ads, nothing aimed at under-13s, never show an email, and no real-world brand names.
- **Tests that must pass at the end of each phase:** `python tests/stress.py 300`, `python tests/ui.py`, `python tests/client_net.py`, `python tests/e2e.py`, `node --test tests/api_test.mjs`, `npm run -s test:worker`. Fix or extend tests when a UI change needs it.
- **Screenshots.** Save desktop and phone shots of every new feature as `tests/out/phaseN_<what>.png` for the morning report.
- **When done,** reply with: what you built, the test lines (stress chi² and hero rates, ui, client_net, e2e), the bench render averages before and after, the screenshot paths, and anything left unfinished.

## Shared rules already in `game/shared.js` (use them, don't copy them)

- **Hats**, a third cosmetic kind: `hat_none`, `hat_party` (3 matches), `hat_flower` (2 daily days), `hat_beanie` (level 3), `hat_pirate` (3 wins), `hat_viking` (level 5), `hat_crown` (10 wins).
- `EQUIP_KINDS = ['nest','trail','hat']`. `DEFAULT_EQUIPPED` has `hat: 'hat_none'`. `normalizeEquip(eq)` fills slots missing from older saves.
- `streakFor(days, today)`: consecutive UTC days with a daily match, ending today or yesterday.
- `QUESTS` and `questsFor(date)`: three quests per UTC day, the same for everyone. Each has `done(result)` over `{mode, hero, placement, eggs, kills, steals, towerDmg, duration}`.

## Server task (Codex)

- **Equip.** Normalize `equipped` with `S.normalizeEquip` everywhere it's read or written, so players saved before hats existed keep working. Profile updates validate all three slots.
- **Streak.** `/api/me` → `stats.streak = S.streakFor(<player's daily_scores dates>, today)`. `/api/match` also returns `streak` and the full owned `cosmetics` list.
- **Schema.** No schema change should be needed. If one is, append a new migration in both `drizzle/` and `server/migrations/`, and never edit an applied one.
- **Tests.** Add tests for: hat equip and lock rules, normalization of old two-slot saves, streak math including gaps and yesterday-only, and the new response fields. Keep the "no `@` in any response" sweep. `node scripts/build-sites.mjs` and `npm run -s test:worker` must pass.

## Phase 1: feel, music and sound

- **Music**, fully procedural WebAudio with lookahead scheduling:
  - a gentle "sky lullaby" loop on the menu
  - match music that adds layers as the island falls (percussion enters with the crumble, tension in the last phase)
  - short win and loss jingles.
- **Sound effects** with character: bird chirps for skills, egg pops, a roost-crumble rumble, crate cracks, a caravan drone for airdrops, and a soft UI click.
- **Settings panel** (gear button in the menu and during a match): music on/off with volume, sound effects on/off with volume, reduced motion (turns off shake and flashes), and vibration on/off (`navigator.vibrate`, light pulses on hit and egg bank, mobile only). Saved in localStorage. The existing sound toggle maps to these settings.
- **Pause**, for human matches only: Esc or a pause button freezes the match loop and offers Resume, Settings and Leave. It's a bots-only game, so pausing is fine.
- **Game feel:** brief hit-stop on pops, tuned screen shake, squash on landing, and a satisfying egg-bank burst. All rendering only.

## Phase 2: story, onboarding and the hatch

- **Storybook intro.** Plays on first launch, can be skipped, and replays from a "Story" button in the menu. Four panels drawn procedurally on canvas: the Sky Isles on the Updraft, the wind fading and the islands crumbling, four flocks landing with their eggs, and your nest under its Beacon Roost. Use the STORY.md text, page with tap or Enter, and soft music.
- **First-match coach.** Hints appear the first time each situation comes up: move, aim and fire, pick up a stray egg, bank it at your nest, your roost guards you, open a crate, the crumble warning, moving your nest, and stealing from a fallen roost. Each shows once (tracked in localStorage), worded for keyboard or touch.
- **Narrator.** A tiny Elder Gull banner with one line at each phase change ("The Updraft is fading…", "Only the heartstone is left!"). Short, and it never covers the centre of the screen.
- **The hatch.** On a win, the results screen plays your clutch hatching: eggs wobble, crack, and chicks in your team colour pop out and bounce. On a loss, the eggs snooze with little z's.
- **Hero picker.** Each card shows the bird portrait drawn by the real renderer, idling and bouncing.

## Phase 3: bots with personality and a fair first match

- **Speech bubbles for bots.** Short, rate-limited chirps on events: "Mine!", "Eep!", "Not my eggs!", "Roost down!", "Shiny!", a "Hehe" after a steal, a "Nooo…" on a pop. Derive them in the render layer from state changes or non-headless feed events, never from sim RNG, and keep them family-friendly.
- **Player emotes.** Keys 1–4, or a touch emote button with a small wheel: Wave, Laugh, Cry, Heart. Purely cosmetic, shown above your bird.
- **Fair difficulty for new players**, in human non-daily matches only:
  - Add an optional `difficulty` option to `newGame` (default = exactly today's behaviour). Your first three matches get gentler bots (wider aim spread, less aggression, slower reactions); after that, gently adapt to your last five placements.
  - **The daily challenge always uses the default difficulty,** so the leaderboard stays fair.
  - No-human `simulate` output must stay identical. Report the idle-human first-death median before and after, from the stress output.

## Phase 4: reasons to come back

- **Daily quests panel** in the menu, from `SkyShared.questsFor(today)`. Show progress, check each quest after every match, celebrate with confetti when one completes, and show a "Perfect day" badge for all three. Progress is local per date in localStorage, for guests and signed-in players alike.
- **Streak flame** in the menu: the server's `stats.streak` when signed in, `SkyShared.streakFor(career.dailyDays, today)` for guests. Results celebrate when the streak grows.
- **Hats.** Draw the equipped hat on your bird, and give bots random hats at match start (Math.random, rendering only) so every match looks lively. Add a hat picker to Profile with locks and unlock rules, and normalize old local saves with `SkyShared.normalizeEquip`.
- **Next-unlock teaser** on results, such as "2 more wins for the Pirate hat".
- **Share card.** A "Copy result" button on daily results copies a spoiler-free summary for group chats, like `Skyclutch Daily 2026-10-20 · #1 · 175 pts · 🥚🥚🥚 · 🔥3`. Use the Clipboard API with a fallback. No URL with personal data.

## Final review (Codex) and morning report (orchestrator)

Codex reviews the whole night's diff read-only. The orchestrator fixes what's real, runs every test, and publishes a morning report with before/after screenshots and what's left for Tina, including the redeploy prompt.
