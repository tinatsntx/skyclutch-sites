# Friend rooms

The game and its existing D1/profile API stay on ChatGPT Sites. A separate
Cloudflare Worker, `skyclutch-rooms`, runs two-player matches in SQLite-backed
Durable Objects. No Render service, paid plan, or database migration is needed.

Production backend: https://skyclutch-rooms.tinatsntx.workers.dev

## Playing

Choose **Play with a friend**, pick a bird, and create a room. Give its
eight-character code to one friend. They choose a bird and join; the creator
selects **Start together**. Both humans share one flock against six bots.
Sign-in is optional. Solo and daily play remain available offline.

Friend rooms are unranked: they award no XP, quests, career wins, or daily scores.
Opening a menu or disconnecting hands that bird to a bot. Reloading the same
browser tab reconnects using its session-only seat credential. Leaving frees the
seat in a waiting room; a playing match keeps a bot in that seat.

## Free pilot limits

- Two rooms at once, at most 100 new rooms per UTC day.
- At most ten creations per network per UTC day; raw IPs are not stored.
- Waiting rooms expire after ten minutes; playing rooms after six minutes.
- Finished snapshots remain reconnectable for two minutes.

Idle rooms use WebSocket hibernation. Active simulation timers consume Durable
Objects duration. These caps bound normal use; a distributed attack or other
account workloads can still exhaust Cloudflare's shared Free quotas. Exhausted
quotas make rooms unavailable; they do not stop offline solo play. Do not upgrade
the Workers plan without Tina's approval.

## Authority and privacy

The server builds its engine from the exact simulation in `game/index.html`.
It owns movement, combat, bots, terrain, and results. Clients send bounded control
inputs, never positions or scores. The server enforces exactly two seats and
accepts browser connections only from the configured Sites origin. Origin
checks are not identity authentication: seat access uses random credentials,
sent in a WebSocket subprotocol and stored hashed on the server. Credentials
never appear in room URLs, public snapshots, or logs. The UI uses You/Friend;
no email or Sites identity is sent to Cloudflare.

A platform restart ends an active unranked room with an explicit message.
Reconnects recover a running room, not a simulation lost to a server restart.

## Building and deploying

```text
npm ci
npm run test:rooms
npm run build:rooms
node node_modules/wrangler/bin/wrangler.js dev --config multiplayer/wrangler.jsonc
```

`test:rooms` starts an isolated local Worker and stops it afterward. Test state
and logs are under the ignored `tests/out/` folder. The generated engine lives
under ignored `dist/multiplayer/`; rebuild after any simulation change.

For an explicitly authorized release, deploy the backend with:

```text
npm run build:rooms
node node_modules/wrangler/bin/wrangler.js deploy --config multiplayer/wrangler.jsonc
```

Set the Sites **ROOMS_URL** environment variable to the backend's HTTPS origin.
Preserve OWNER_EMAIL and METRICS_SINCE. Build/package/save/deploy the Sites
version through its normal workflow. `GET /api/rooms/config` exposes only the
validated public backend origin; an absent/invalid setting disables rooms.
To disable new frontend connections, clear ROOMS_URL and deploy that environment
revision. Backend limits and origin are in `multiplayer/wrangler.jsonc`.

Run the existing API, Worker, client, e2e, UI, phase, fixes, and 300-match stress
checks. Then verify hosted two-seat joins, reconnects, a full match, forged input
rejection, signed-out identity/header handling, and D1 reads. Browser tests and
phone-size previews do not establish real-device performance.
