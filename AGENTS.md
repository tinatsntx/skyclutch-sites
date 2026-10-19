# Rules for every agent in this repo (Claude Code, Codex, and their subagents)

Read `HANDOFF.md` first. It has the goal, scope, verified ChatGPT Sites facts and the proposed API.

- Work only inside this folder.
- **Never** save a Sites version, deploy, publish, change the audience, or share the site without Tina's explicit OK in the current session. Every Sites deployment URL is production.
- Never put secrets, API keys or anyone's email in code, prompts, `.openai/hosting.json` or commits. Secrets live in the site's Settings and a git-ignored local `.env`.
- Never display a player's email. Show the callsign only.
- No payments, no ads, nothing aimed at children under 13.
- The game must keep working as a guest with no network (offline-first). Backend calls fail soft.
- Keep the `window.SKY` test API (`simulate`, `bench`, `start`, `state`, `resume`) working.
- After any gameplay change run `python tests/stress.py 300`. Pass bar: team-slot chi² < 7.81, every hero win rate 20–30%, 0 invalid states, no new console errors.
- Keep changes small and reviewable. Commit only when Tina asks.
