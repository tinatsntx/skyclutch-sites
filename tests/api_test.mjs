import {after, test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import '../game/shared.js';
import {handle} from '../server/api.mjs';
import {createDB} from '../server/d1-shim.mjs';

const S = globalThis.SkyShared;
const NOW = Date.UTC(2026, 9, 19, 12, 0, 0);
const DAY = 86_400_000;
const responseBodies = [];

async function usingDb(t, run) {
  const db = await createDB(':memory:');
  t.after(() => db.close());
  return run(db);
}

async function api(db, {
  path,
  method = 'GET',
  email,
  json,
  raw,
  now = NOW,
  owner = 'owner@example.test',
  metricsSince,
  origin,
  contentType = 'application/json',
  extraHeaders = {},
} = {}) {
  const headers = new Headers(extraHeaders);
  if (email) headers.set('oai-authenticated-user-email', email);
  if (origin) headers.set('origin', origin);
  let body;
  if (json !== undefined) {
    body = JSON.stringify(json);
    headers.set('content-type', contentType);
  } else if (raw !== undefined) {
    body = raw;
    headers.set('content-type', contentType);
  }
  const request = new Request(`https://skyclutch.test${path}`, {method, headers, body});
  const env = {DB: db};
  if (owner !== null) env.OWNER_EMAIL = owner;
  if (metricsSince !== undefined) env.METRICS_SINCE = metricsSince;
  const response = await handle(request, env, {now});
  const text = await response.text();
  responseBodies.push(text);
  let data;
  try { data = JSON.parse(text); } catch { assert.fail(`API returned non-JSON for ${path}`); }
  return {response, data};
}

function dateAt(now = NOW) {
  return S.utcDate(new Date(now));
}

function dailyMatch(now = NOW, changes = {}) {
  const date = dateAt(now);
  return {
    mode: 'daily', date, seed: S.dailySeed(date), hero: 'guardian', placement: 1,
    eggs: 2, kills: 3, duration: 180, version: S.VERSION, ...changes,
  };
}

function quickMatch(changes = {}) {
  return {
    mode: 'quick', seed: 12345, hero: 'guardian', placement: 2,
    eggs: 1, kills: 1, duration: 120, version: S.VERSION, ...changes,
  };
}

// Existing result tests explicitly start a run at its simulated start time.
async function submit(db, options) {
  const m = options.json, now = options.now ?? NOW;
  if (!S.validateMatch(m).ok) return api(db, options);
  const start = await api(db, {path: '/api/match/start', method: 'POST', email: options.email,
    now: now - m.duration * 1000, json: {mode: m.mode, date: m.date, seed: m.seed, hero: m.hero}});
  if (start.response.status !== 200) return start;
  return api(db, {...options, json: {...m, attemptId: start.data.attemptId}});
}

async function namePlayer(db, email, callsign, now = NOW) {
  const result = await api(db, {path: '/api/profile', method: 'POST', email, now, json: {callsign}});
  assert.equal(result.response.status, 200);
  return result.data;
}

test('guest identity, route methods, and signed-in player creation', async t => usingDb(t, async db => {
  let result = await api(db, {path: '/api/me'});
  assert.equal(result.response.status, 200);
  assert.deepEqual(result.data, {signedIn: false});

  result = await api(db, {path: '/api/profile', method: 'POST', json: {callsign: 'Guest'}});
  assert.equal(result.response.status, 401);
  assert.equal(result.data.error, 'unauthorized');

  result = await api(db, {path: '/api/daily', method: 'POST', json: {}});
  assert.equal(result.response.status, 405);
  assert.equal(result.response.headers.get('allow'), 'GET');

  result = await api(db, {path: '/api/me', email: '  Alice@Example.Test  '});
  assert.equal(result.response.status, 200);
  assert.equal(result.data.signedIn, true);
  assert.deepEqual(result.data.equipped, S.DEFAULT_EQUIPPED);
  assert.deepEqual(result.data.cosmetics, ['nest_classic', 'trail_none', 'hat_none']);
  assert.equal(result.data.stats.streak, 0);
  assert.equal(S.validCallsign(result.data.callsign), true);
  assert.match(result.data.callsign, /^Pilot-/);
  assert.equal(Object.hasOwn(result.data, 'email'), false);

  const again = await api(db, {path: '/api/me', email: 'alice@example.test'});
  assert.equal(again.data.callsign, result.data.callsign);
  const stored = await db.prepare('SELECT email_hash, callsign FROM players').first();
  assert.match(stored.email_hash, /^[a-f0-9]{64}$/);
  assert.equal(stored.callsign, result.data.callsign);
}));

test('profile validates callsigns and cosmetics, strips extra fields, and enforces uniqueness', async t => usingDb(t, async db => {
  const alice = 'alice@example.test';
  await api(db, {path: '/api/me', email: alice});

  let result = await api(db, {path: '/api/profile', method: 'POST', email: alice, json: {callsign: 'x'}});
  assert.equal(result.response.status, 400);
  assert.equal(result.data.error, 'invalid_callsign');

  result = await api(db, {path: '/api/profile', method: 'POST', email: alice, json: {
    callsign: 'Swift Falcon 7',
    equipped: {nest: 'nest_classic', trail: 'trail_none', ignored: 'discard-me'},
  }});
  assert.equal(result.response.status, 200);
  assert.deepEqual(result.data.equipped, S.DEFAULT_EQUIPPED);

  result = await api(db, {path: '/api/profile', method: 'POST', email: alice, json: {
    equipped: {nest: 'nest_moss', trail: 'trail_none'},
  }});
  assert.equal(result.response.status, 400);
  assert.equal(result.data.error, 'invalid_equipped');

  await namePlayer(db, 'bob@example.test', 'Brave Otter');
  result = await api(db, {path: '/api/profile', method: 'POST', email: 'bob@example.test', json: {callsign: 'Swift Falcon 7'}});
  assert.equal(result.response.status, 409);
  assert.equal(result.data.error, 'callsign_taken');
}));

test('old two-slot saves normalize on reads and callsign-only profile writes', async t => usingDb(t, async db => {
  const email = 'legacy@example.test';
  await api(db, {path: '/api/me', email});
  await db.prepare('UPDATE players SET equipped = ?').bind(JSON.stringify({
    nest: 'nest_classic', trail: 'trail_none', ignored: 'discard-me',
  })).run();
  let result = await api(db, {path: '/api/me', email});
  assert.equal(result.response.status, 200);
  assert.deepEqual(result.data.equipped, S.DEFAULT_EQUIPPED);
  result = await api(db, {path: '/api/profile', method: 'POST', email, json: {callsign: 'Brave Puffin'}});
  assert.equal(result.response.status, 200);
  assert.deepEqual(result.data.equipped, S.DEFAULT_EQUIPPED);
  assert.deepEqual(JSON.parse((await db.prepare('SELECT equipped FROM players').first()).equipped), S.DEFAULT_EQUIPPED);
}));

test('profile rejects locked, unknown, wrong-kind and malformed equipment in every slot', async t => usingDb(t, async db => {
  const email = 'hats@example.test';
  for (const equipped of [null, [], 'hat_none',
    ...S.EQUIP_KINDS.flatMap(kind => ['unknown', null, 5, {}, [],
      kind === 'hat' ? 'nest_classic' : 'hat_none',
      kind === 'nest' ? 'nest_moss' : kind === 'trail' ? 'trail_sky' : 'hat_party',
    ].map(value => ({...S.DEFAULT_EQUIPPED, [kind]: value}))),
  ]) {
    const result = await api(db, {path: '/api/profile', method: 'POST', email, json: {equipped}});
    assert.equal(result.response.status, 400, JSON.stringify(equipped));
    assert.equal(result.data.error, 'invalid_equipped');
  }
  assert.deepEqual(JSON.parse((await db.prepare('SELECT equipped FROM players').first()).equipped), S.DEFAULT_EQUIPPED);
}));

for (const milestone of [
  {hat: 'hat_party', matches: 3}, {hat: 'hat_flower', dailyDays: 2},
  {hat: 'hat_beanie', level: 3}, {hat: 'hat_pirate', wins: 3},
  {hat: 'hat_viking', level: 5}, {hat: 'hat_crown', wins: 10},
]) {
  test(`${milestone.hat} unlocks at its milestone and persists when equipped`, async t => usingDb(t, async db => {
    const email = 'hats@example.test';
    await api(db, {path: '/api/me', email});
    const m = milestone.dailyDays ? dailyMatch() : quickMatch({placement: milestone.wins ? 1 : 2});
    if (milestone.level) {
      await db.prepare('UPDATE players SET xp = ?').bind(S.xpForLevel(milestone.level) - S.xpForMatch(m, false)).run();
    }
    for (let n = 1; n < (milestone.matches || milestone.wins || milestone.dailyDays || 1); n++) {
      const now = milestone.dailyDays ? NOW - DAY : NOW;
      const result = await submit(db, {path: '/api/match', method: 'POST', email, now,
        json: milestone.dailyDays ? dailyMatch(now) : m});
      assert.equal(result.response.status, 200);
      assert.ok(!result.data.cosmetics.includes(milestone.hat));
    }
    const equipped = {...S.DEFAULT_EQUIPPED, hat: milestone.hat};
    let result = await api(db, {path: '/api/profile', method: 'POST', email, json: {equipped}});
    assert.equal(result.response.status, 400);
    assert.equal(result.data.error, 'invalid_equipped');
    result = await submit(db, {path: '/api/match', method: 'POST', email, json: m});
    assert.equal(result.response.status, 200);
    assert.ok(result.data.unlocked.includes(milestone.hat));
    assert.ok(result.data.cosmetics.includes(milestone.hat));
    assert.ok(result.data.cosmetics.includes('hat_none'));
    const me = await api(db, {path: '/api/me', email});
    assert.deepEqual(result.data.cosmetics, me.data.cosmetics);
    assert.equal(result.data.streak, me.data.stats.streak);
    result = await api(db, {path: '/api/profile', method: 'POST', email,
      json: {equipped: {...equipped, ignored: 'discard-me'}}});
    assert.equal(result.response.status, 200);
    assert.deepEqual(result.data.equipped, equipped);
    assert.deepEqual(JSON.parse((await db.prepare('SELECT equipped FROM players').first()).equipped), equipped);
    assert.deepEqual((await api(db, {path: '/api/me', email})).data.equipped, equipped);
    result = await api(db, {path: '/api/profile', method: 'POST', email, json: {callsign: 'Brave Puffin'}});
    assert.deepEqual(result.data.equipped, equipped);
  }));
}

test('shared streak math handles empty, yesterday-only, gaps, duplicates and UTC calendar boundaries', () => {
  for (const [days, today, expected] of [
    [[], '2026-10-19', 0],
    [['2026-10-19'], '2026-10-19', 1],
    [['2026-10-18'], '2026-10-19', 1],
    [['2026-10-17'], '2026-10-19', 0],
    [['2026-10-15', '2026-10-17', '2026-10-18'], '2026-10-19', 2],
    [['2026-10-19', '2026-10-17', '2026-10-18', '2026-10-18'], '2026-10-19', 3],
    [['2026-12-30', '2026-12-31', '2027-01-01'], '2027-01-01', 3],
    [['2028-02-28', '2028-02-29'], '2028-03-01', 2],
  ]) assert.equal(S.streakFor(days, today), expected, `${today}: ${days}`);
});

test('me and match return player-specific streaks from daily scores, including gaps and replays', async t => usingDb(t, async db => {
  const email = 'streak@example.test';
  for (const offset of [-5, -3, -2]) {
    const now = NOW + offset * DAY;
    assert.equal((await submit(db, {path: '/api/match', method: 'POST', email, now, json: dailyMatch(now)})).response.status, 200);
  }
  await submit(db, {path: '/api/match', method: 'POST', email: 'other@example.test',
    now: NOW - DAY, json: dailyMatch(NOW - DAY)});
  let me = await api(db, {path: '/api/me', email});
  assert.equal(me.data.stats.streak, 0);
  let result = await submit(db, {path: '/api/match', method: 'POST', email,
    json: dailyMatch(NOW - DAY)});
  assert.equal(result.response.status, 200);
  assert.equal(result.data.streak, 3);
  me = await api(db, {path: '/api/me', email});
  assert.deepEqual(me.data.stats, {matches: 4, wins: 4, dailyDays: 4, streak: 3});
  assert.equal(me.data.daily.played, false);
  result = await submit(db, {path: '/api/match', method: 'POST', email, json: quickMatch()});
  assert.equal(result.response.status, 200);
  assert.equal(result.data.streak, 3);
  for (const counted of [true, false]) {
    result = await submit(db, {path: '/api/match', method: 'POST', email, json: dailyMatch()});
    assert.equal(result.response.status, 200);
    assert.equal(result.data.counted, counted);
    assert.equal(result.data.streak, 4);
    me = await api(db, {path: '/api/me', email});
    assert.equal(me.data.stats.streak, 4);
    assert.deepEqual(result.data.cosmetics, me.data.cosmetics);
  }
  assert.equal((await api(db, {path: '/api/me', email, now: NOW + DAY})).data.stats.streak, 4);
  assert.equal((await api(db, {path: '/api/me', email, now: NOW + 2 * DAY})).data.stats.streak, 0);
}));

test('daily endpoint and every shared match plausibility cap are enforced', async t => usingDb(t, async db => {
  const email = 'alice@example.test';
  let result = await api(db, {path: '/api/daily'});
  assert.deepEqual(result.data, {date: dateAt(), seed: S.dailySeed(dateAt())});

  const cases = [
    ['mode', {mode: 'ranked'}],
    ['seed', {seed: 0}],
    ['seed', {seed: 0x1_0000_0000}],
    ['seed', {seed: 1.5}],
    ['hero', {hero: 'unknown'}],
    ['placement', {placement: 0}],
    ['placement', {placement: S.CAPS.teams + 1}],
    ['placement', {placement: 1.5}],
    ['eggs', {eggs: S.CAPS.maxEggs + 1}],
    ['eggs', {eggs: -1}],
    ['eggs', {eggs: 1.5}],
    ['kills', {kills: S.CAPS.maxKills + 1}],
    ['kills', {kills: -1}],
    ['kills', {kills: 1.5}],
    ['duration', {duration: S.CAPS.minDuration - 1}],
    ['duration', {duration: S.CAPS.maxDuration + 1}],
    ['version', {version: 'v'.repeat(21)}],
    ['version', {version: 3}],
    ['date', {date: '2026-99-99'}],
  ];
  for (const [field, changes] of cases) {
    result = await submit(db, {path: '/api/match', method: 'POST', email, json: dailyMatch(NOW, changes)});
    assert.equal(result.response.status, 400, field);
    assert.equal(result.data.error, 'invalid', field);
    assert.ok(result.data.fields.includes(field), `${field}: ${JSON.stringify(result.data)}`);
  }

  result = await submit(db, {path: '/api/match', method: 'POST', email, json: dailyMatch(NOW, {seed: 1})});
  assert.equal(result.response.status, 400);
  assert.ok(result.data.fields.includes('seed'));

  result = await submit(db, {path: '/api/match', method: 'POST', email, json: dailyMatch(NOW, {date: '2026-10-17', seed: S.dailySeed('2026-10-17')} )});
  assert.equal(result.response.status, 400);
  assert.ok(result.data.fields.includes('date'));

  for (const duration of [S.CAPS.minDuration, S.CAPS.maxDuration]) {
    result = await submit(db, {path: '/api/match', method: 'POST', email, json: quickMatch({
      seed: 0xffffffff, placement: S.CAPS.teams, eggs: S.eggCap(duration),
      kills: S.killCap(duration), duration,
    })});
    assert.equal(result.response.status, 200, `duration ${duration} should be accepted`);
  }

  const yesterday = dateAt(NOW - DAY);
  result = await submit(db, {path: '/api/match', method: 'POST', email, json: dailyMatch(NOW, {
    date: yesterday, seed: S.dailySeed(yesterday),
  })});
  assert.equal(result.response.status, 200);
  const tomorrow = dateAt(NOW + DAY);
  result = await submit(db, {path: '/api/match', method: 'POST', email, json: dailyMatch(NOW, {
    date: tomorrow, seed: S.dailySeed(tomorrow),
  })});
  assert.equal(result.response.status, 400);
  assert.ok(result.data.fields.includes('date'));

  result = await api(db, {path: '/api/profile', method: 'POST', email, raw: '{"callsign":'});
  assert.equal(result.response.status, 400);
  assert.equal(result.data.error, 'invalid_json');

  result = await api(db, {path: '/api/profile', method: 'POST', email, raw: 'x'.repeat(65 * 1024)});
  assert.equal(result.response.status, 413);
  assert.equal(result.data.error, 'body_too_large');
}));

test('daily counting, XP, levels, and newly unlocked cosmetics use SkyShared', async t => usingDb(t, async db => {
  const email = 'alice@example.test';
  const firstMatch = dailyMatch();
  const before = {level: 1, wins: 0, matches: 0, dailyDays: 0};
  const after = {level: 1, wins: 1, matches: 1, dailyDays: 1};
  let result = await submit(db, {path: '/api/match', method: 'POST', email, json: firstMatch});
  const expectedFirstXp = S.xpForMatch(firstMatch, true);
  assert.equal(result.response.status, 200);
  assert.equal(result.data.xpGained, expectedFirstXp);
  assert.equal(result.data.xp, expectedFirstXp);
  assert.equal(result.data.level, S.levelForXp(expectedFirstXp));
  assert.deepEqual(result.data.unlocked, S.newlyUnlocked(before, after));
  assert.equal(result.data.counted, true);
  assert.equal(result.data.rank, 1);
  assert.equal(result.data.score, S.score(firstMatch));

  const repeat = {...firstMatch, eggs: S.eggCap(250), kills: S.killCap(250), duration: 250};
  result = await submit(db, {path: '/api/match', method: 'POST', email, json: repeat});
  assert.equal(result.response.status, 200);
  assert.equal(result.data.counted, false);
  assert.equal(result.data.xpGained, S.xpForMatch(repeat, false));
  assert.equal(result.data.xp, expectedFirstXp + S.xpForMatch(repeat, false));
  assert.equal(result.data.level, S.levelForXp(result.data.xp));
  assert.deepEqual(result.data.unlocked, S.newlyUnlocked(
    {level: S.levelForXp(expectedFirstXp), wins: 1, matches: 1, dailyDays: 1},
    {level: S.levelForXp(result.data.xp), wins: 2, matches: 2, dailyDays: 1},
  ));

  const me = await api(db, {path: '/api/me', email});
  assert.deepEqual(me.data.stats, {matches: 2, wins: 2, dailyDays: 1, streak: 1});
  assert.deepEqual(me.data.daily, {date: dateAt(), played: true, score: S.score(firstMatch), rank: 1});
  const equipped = await api(db, {path: '/api/profile', method: 'POST', email, json: {
    equipped: {nest: 'nest_moss', trail: 'trail_coral'},
  }});
  assert.equal(equipped.response.status, 200);
  assert.deepEqual(equipped.data.equipped, {nest: 'nest_moss', trail: 'trail_coral', hat: 'hat_none'});
}));

test('concurrent daily submissions grant one counted score and preserve both XP awards', async t => usingDb(t, async db => {
  const email = 'race@example.test';
  const first = dailyMatch(NOW, {eggs: 1});
  const second = dailyMatch(NOW, {eggs: 2});
  const results = await Promise.all([
    submit(db, {path: '/api/match', method: 'POST', email, json: first}),
    submit(db, {path: '/api/match', method: 'POST', email, json: second}),
  ]);
  assert.deepEqual(results.map(result => result.response.status).sort(), [200, 200]);
  assert.equal(results.filter(result => result.data.counted).length, 1);
  assert.equal(results.filter(result => result.data.unlocked.includes('trail_coral')).length, 1);
  const me = await api(db, {path: '/api/me', email});
  const expectedXp = S.xpForMatch(first, false) + S.xpForMatch(second, false) + S.DAILY_BONUS;
  assert.equal(me.data.xp, expectedXp);
  assert.equal(Math.max(...results.map(result => result.data.xp)), expectedXp);
  assert.ok(results.every(result => result.data.xp > 0 && result.data.xp <= expectedXp));
  assert.equal(me.data.stats.dailyDays, 1);
}));

test('rate limit allows exactly twelve rolling-ten-minute matches', async t => usingDb(t, async db => {
  const email = 'alice@example.test';
  for (let index = 0; index < 12; index++) {
    const result = await submit(db, {path: '/api/match', method: 'POST', email, json: quickMatch()});
    assert.equal(result.response.status, 200, `match ${index + 1}`);
  }
  const limited = await submit(db, {path: '/api/match', method: 'POST', email, json: quickMatch()});
  assert.equal(limited.response.status, 429);
  assert.equal(limited.data.error, 'rate_limited');
  const released = await submit(db, {path: '/api/match', method: 'POST', email, now: NOW + 600_000, json: quickMatch()});
  assert.equal(released.response.status, 200);
}));

test('parallel rate checks accept no more than twelve matches', async t => usingDb(t, async db => {
  const attempts = await Promise.all(Array.from({length: 15}, () => submit(db, {
    path: '/api/match', method: 'POST', email: 'race@example.test', json: quickMatch(),
  })));
  assert.equal(attempts.filter(result => result.response.status === 200).length, 12);
  assert.equal(attempts.filter(result => result.response.status === 429).length, 3);
}));

test('leaderboards rank score and XP ties by earlier submission or player creation and return me', async t => usingDb(t, async db => {
  const first = 'alpha@example.test';
  const second = 'bravo@example.test';
  await namePlayer(db, first, 'Swift Falcon', NOW);
  await submit(db, {path: '/api/match', method: 'POST', email: first, now: NOW, json: dailyMatch(NOW)});
  await namePlayer(db, second, 'Brave Otter', NOW + 1);
  await submit(db, {path: '/api/match', method: 'POST', email: second, now: NOW + 1, json: dailyMatch(NOW + 1)});

  let result = await api(db, {path: `/api/leaderboard?board=daily&date=${dateAt()}`, email: second});
  assert.equal(result.response.status, 200);
  assert.deepEqual(result.data.rows.map(row => row.callsign), ['Swift Falcon', 'Brave Otter']);
  assert.equal(result.data.me.callsign, 'Brave Otter');
  assert.equal(result.data.me.rank, 2);
  assert.equal(result.data.rows[0].score, S.score(dailyMatch()));

  result = await api(db, {path: '/api/leaderboard?board=all', email: second});
  assert.deepEqual(result.data.rows.map(row => row.callsign), ['Swift Falcon', 'Brave Otter']);
  assert.equal(result.data.me.rank, 2);
  assert.equal(result.data.rows[0].xp, result.data.rows[1].xp);
}));

test('leaderboards can rank daily score differently from all-time XP and return an out-of-page me row', async t => usingDb(t, async db => {
  const dailyLeader = 'daily@example.test';
  const xpLeader = 'xp@example.test';
  await namePlayer(db, dailyLeader, 'Clever Comet', NOW);
  await submit(db, {path: '/api/match', method: 'POST', email: dailyLeader, now: NOW, json: dailyMatch(NOW, {eggs: 5})});
  await namePlayer(db, xpLeader, 'Lucky Badger', NOW + 1);
  await submit(db, {path: '/api/match', method: 'POST', email: xpLeader, now: NOW + 1, json: dailyMatch(NOW + 1, {eggs: 0, kills: 0})});
  await submit(db, {path: '/api/match', method: 'POST', email: xpLeader, now: NOW + 1, json: quickMatch()});
  await submit(db, {path: '/api/match', method: 'POST', email: xpLeader, now: NOW + 1, json: quickMatch()});

  let result = await api(db, {path: `/api/leaderboard?board=daily&date=${dateAt()}`, email: xpLeader});
  assert.equal(result.data.rows[0].callsign, 'Clever Comet');
  result = await api(db, {path: '/api/leaderboard?board=all', email: xpLeader});
  assert.equal(result.data.rows[0].callsign, 'Lucky Badger');

  const low = 'low@example.test';
  await api(db, {path: '/api/me', email: low, now: NOW - 1});
  for (let index = 0; index < 50; index++) {
    await submit(db, {path: '/api/match', method: 'POST', email: `player${index}@example.test`, now: NOW + index + 2, json: quickMatch()});
  }
  result = await api(db, {path: '/api/leaderboard?board=all', email: low});
  assert.equal(result.data.rows.length, 50);
  assert.equal(result.data.me.rank, 53);
  assert.equal(result.data.rows.some(row => row.callsign === result.data.me.callsign), false);
}));

test('events validate batches, bucket out-of-range timestamps, and never accept email-shaped props', async t => usingDb(t, async db => {
  const valid = [
    {id: 'event_0001', type: 'session_start', ts: NOW - 8 * DAY, sessionId: 'session_01', anonId: 'anon_0001'},
    {id: 'event_0002', type: 'match_start', ts: NOW + 301_000, sessionId: 'session_01', anonId: 'anon_0001', props: {map: 'daily'}},
    {id: 'event_0003', type: 'match_end', ts: NOW - DAY, sessionId: 'session_01', anonId: 'anon_0001'},
  ];
  let result = await api(db, {path: '/api/events', method: 'POST', email: 'alice@example.test', json: valid});
  assert.equal(result.response.status, 200);
  assert.deepEqual(result.data, {accepted: 3, duplicates: 0});
  const events = await db.prepare('SELECT day, ts, player_id FROM events ORDER BY rowid').all();
  assert.deepEqual(events.results.map(row => row.day), [dateAt(), dateAt(), dateAt(NOW - DAY)]);
  assert.deepEqual(events.results.map(row => row.ts), [NOW, NOW, NOW - DAY]);
  assert.ok(events.results.every(row => typeof row.player_id === 'string' && row.player_id.length > 0));

  result = await api(db, {path: '/api/events', method: 'POST', json: []});
  assert.equal(result.response.status, 400);
  assert.equal(result.data.error, 'invalid_events');
  result = await api(db, {path: '/api/events', method: 'POST', json: [{...valid[0], anonId: 'short'}]});
  assert.equal(result.response.status, 400);
  result = await api(db, {path: '/api/events', method: 'POST', json: [{...valid[0], sessionId: 's'.repeat(65)}]});
  assert.equal(result.response.status, 400);
  result = await api(db, {path: '/api/events', method: 'POST', json: [{...valid[0], anonId: 'a'.repeat(65)}]});
  assert.equal(result.response.status, 400);
  result = await api(db, {path: '/api/events', method: 'POST', json: [{...valid[0], type: 'other'}]});
  assert.equal(result.response.status, 400);
  result = await api(db, {path: '/api/events', method: 'POST', json: [{...valid[0], props: {blob: 'x'.repeat(1025)}}]});
  assert.equal(result.response.status, 400);
  result = await api(db, {path: '/api/events', method: 'POST', json: [{...valid[0], props: {contact: 'person@example.test'}}]});
  assert.equal(result.response.status, 400);
  assert.equal(result.data.error, 'invalid_props');

  const batch = Array.from({length: 50}, (_, index) => ({
    id: `event_${index.toString().padStart(4, '0')}`, type: 'match_end', ts: NOW, sessionId: `session_${String(index).padStart(2, '0')}`,
    anonId: 'anon_many', props: {index},
  }));
  result = await api(db, {path: '/api/events', method: 'POST', json: batch});
  assert.deepEqual(result.data, {accepted: 50, duplicates: 0});
  result = await api(db, {path: '/api/events', method: 'POST', json: [...batch, batch[0]]});
  assert.equal(result.response.status, 400);
  assert.equal(result.data.error, 'invalid_events');
}));

test('cross-origin simple POSTs are rejected before event writes', async t => usingDb(t, async db => {
  const event = [{id: 'event_0001', type: 'session_start', ts: NOW, sessionId: 'session_01', anonId: 'anon_0001'}];
  let result = await api(db, {
    path: '/api/events', method: 'POST', raw: JSON.stringify(event), contentType: 'text/plain',
    origin: 'https://elsewhere.test',
  });
  assert.equal(result.response.status, 403);
  assert.equal(result.data.error, 'cross_origin');
  let count = await db.prepare('SELECT COUNT(*) AS n FROM events').first();
  assert.equal(count.n, 0);

  result = await api(db, {
    path: '/api/events', method: 'POST', raw: JSON.stringify(event), contentType: 'text/plain',
    origin: 'https://skyclutch.test',
  });
  assert.equal(result.response.status, 200);
  count = await db.prepare('SELECT COUNT(*) AS n FROM events').first();
  assert.equal(count.n, 1);
}));

test('retention applies owner access and computes second-match, day-1, and day-7 cohorts', async t => usingDb(t, async db => {
  let result = await api(db, {path: '/api/admin/retention', email: 'notowner@example.test'});
  assert.equal(result.response.status, 403);
  result = await api(db, {path: '/api/admin/retention', email: 'owner@example.test', owner: ''});
  assert.equal(result.response.status, 403);
  result = await api(db, {path: '/api/admin/retention', email: 'owner@example.test', owner: null});
  assert.equal(result.response.status, 403);

  result = await api(db, {path: '/api/admin/retention', email: 'owner@example.test'});
  assert.equal(result.response.status, 200);
  assert.deepEqual(result.data.secondMatch, {eligible: 0, hit: 0, rate: null, target: 0.6, pass: null});
  assert.deepEqual(result.data.d1, {eligible: 0, hit: 0, rate: null, target: 0.3, pass: null});
  assert.deepEqual(result.data.d7, {eligible: 0, hit: 0, rate: null, target: 0.07, pass: null});

  const jan1 = Date.UTC(2026, 0, 1, 12);
  let eventIndex = 0;
  const event = (type, offset, sessionId, anonId) => ({id: `event_${++eventIndex}`.padEnd(8, '0'), type, ts: jan1 + offset * DAY, sessionId, anonId});
  const crafted = [
    event('session_start', 0, 'session_A', 'anon_A01'),
    event('match_start', 0, 'session_A', 'anon_A01'),
    event('match_start', 0, 'session_A', 'anon_A01'),
    event('match_end', 1, 'session_A', 'anon_A01'),
    event('match_start', 7, 'session_B', 'anon_A01'),
    event('session_start', 0, 'session_C', 'anon_B01'),
    event('match_start', 0, 'session_C', 'anon_B01'),
    event('session_start', 8, 'session_D', 'anon_C01'),
    event('match_start', 8, 'session_D', 'anon_C01'),
  ];
  // Event ingestion only retains client timestamps within seven days, so build
  // the historical cohort through two valid ingestion windows.
  result = await api(db, {path: '/api/events', method: 'POST', json: crafted.slice(0, 7), now: Date.UTC(2026, 0, 8, 12)});
  assert.deepEqual(result.data, {accepted: 7, duplicates: 0});
  result = await api(db, {path: '/api/events', method: 'POST', json: crafted.slice(7), now: Date.UTC(2026, 0, 9, 12)});
  assert.deepEqual(result.data, {accepted: 2, duplicates: 0});

  result = await api(db, {path: '/api/admin/retention', email: ' OWNER@EXAMPLE.TEST ', now: Date.UTC(2026, 0, 10, 12)});
  assert.equal(result.response.status, 200);
  assert.equal(result.data.asOf, '2026-01-10T12:00:00.000Z');
  assert.equal(result.data.newPlayers, 3);
  assert.deepEqual(result.data.secondMatch, {eligible: 3, hit: 1, rate: 1 / 3, target: 0.6, pass: false});
  assert.deepEqual(result.data.d1, {eligible: 2, hit: 1, rate: 0.5, target: 0.3, pass: true});
  assert.deepEqual(result.data.d7, {eligible: 2, hit: 1, rate: 0.5, target: 0.07, pass: true});
  assert.deepEqual(result.data.cohorts.map(cohort => cohort.day), ['2026-01-01', '2026-01-09']);
  assert.deepEqual(result.data.cohorts[0].secondMatch, {eligible: 2, hit: 1, rate: 0.5, target: 0.6, pass: false});
  assert.deepEqual(result.data.cohorts[1].d1, {eligible: 0, hit: 0, rate: null, target: 0.3, pass: null});
}));

test('METRICS_SINCE leaves out players first seen before the cutoff without deleting data', async t => usingDb(t, async db => {
  const jan = d => Date.UTC(2026, 0, d, 12);
  let i = 0;
  const ev = (type, ts, sessionId, anonId) => ({id: `since_${++i}`.padEnd(8, '0'), type, ts, sessionId, anonId});
  // anon_T01 is test traffic from Jan 1 that comes back on Jan 9; anon_P01 is a real player from Jan 8.
  await api(db, {path: '/api/events', method: 'POST', now: jan(7), json: [
    ev('session_start', jan(1), 'session_T1', 'anon_T01'), ev('match_start', jan(1), 'session_T1', 'anon_T01')]});
  await api(db, {path: '/api/events', method: 'POST', now: jan(9), json: [
    ev('session_start', jan(8), 'session_P1', 'anon_P01'), ev('match_start', jan(8), 'session_P1', 'anon_P01'),
    ev('match_start', jan(8), 'session_P1', 'anon_P01'), ev('session_start', jan(9), 'session_P2', 'anon_P01'),
    ev('session_start', jan(9), 'session_T2', 'anon_T01')]});
  const retention = metricsSince => api(db, {path: '/api/admin/retention', email: 'owner@example.test', now: jan(12), metricsSince});

  let r = await retention(undefined);
  assert.equal(r.data.since, null);
  assert.equal(r.data.newPlayers, 2);

  for (const cutoff of ['2026-01-05', '2026-01-08T00:00:00Z', '2026-01-08T09:00:00+05:00']) {
    r = await retention(cutoff);
    assert.equal(r.response.status, 200);
    assert.equal(r.data.newPlayers, 1, cutoff);
    assert.equal(r.data.sinceError, undefined);
    assert.deepEqual(r.data.secondMatch, {eligible: 1, hit: 1, rate: 1, target: 0.6, pass: true});
    assert.deepEqual(r.data.d1, {eligible: 1, hit: 1, rate: 1, target: 0.3, pass: true});
    assert.deepEqual(r.data.cohorts.map(c => c.day), ['2026-01-08']);
  }
  assert.equal((await retention('2026-01-05')).data.since, '2026-01-05T00:00:00.000Z');

  for (const bad of ['2026-02-30', '2026-01-08T00:00:00', 'yesterday']) {
    r = await retention(bad);
    assert.equal(r.response.status, 200);
    assert.equal(r.data.since, null);
    assert.equal(r.data.sinceError, 'invalid');
    assert.equal(r.data.newPlayers, 2, bad);
  }
  r = await retention('   ');
  assert.equal(r.data.since, null);
  assert.equal(r.data.sinceError, undefined);

  const kept = await db.prepare('SELECT COUNT(*) AS n FROM events').first();
  assert.equal(kept.n, 7);
}));

test('version data cannot become an email storage side channel', async t => usingDb(t, async db => {
  const result = await submit(db, {path: '/api/match', method: 'POST', email: 'alice@example.test', json: quickMatch({version: 'v@example.test'})});
  assert.equal(result.response.status, 400);
  assert.deepEqual(result.data, {error: 'invalid', fields: ['version']});
}));

test('an attempt survives a long pause (finished three hours after it started)', async t => usingDb(t, async db => {
  const email = 'alice@example.test', m = quickMatch({duration: 120});
  const attemptId = await startRun(db, email, m);
  const r = await api(db, {path: '/api/match', method: 'POST', email, now: NOW + 3 * 60 * 60_000, json: {...m, attemptId}});
  assert.equal(r.response.status, 200, JSON.stringify(r.data));
}));

async function startRun(db, email, m = quickMatch(), now = NOW) {
  const result = await api(db, {path: '/api/match/start', method: 'POST', email, json: m, now});
  assert.equal(result.response.status, 200, JSON.stringify(result.data));
  assert.equal(typeof result.data.attemptId, 'string');
  return result.data.attemptId;
}

function eventRecord(changes = {}) {
  return {id: crypto.randomUUID(), type: 'match_end', ts: NOW,
    anonId: 'anon_0001', sessionId: 'session_01', ...changes};
}
const postEvents = (db, records, options = {}) => api(db, {
  path: '/api/events', method: 'POST', json: records, ...options,
});

test('attempt start requires identity and validates mode, hero, seed and UTC date', async t => usingDb(t, async db => {
  let r = await api(db, {path: '/api/match/start', method: 'POST', json: quickMatch()});
  assert.equal(r.response.status, 401);
  for (const [field, changes] of [['mode', {mode: 'ranked'}], ['hero', {hero: 'other'}],
    ['seed', {seed: 0}], ['seed', {seed: 2 ** 32}], ['seed', {seed: 1.5}],
    ['seed', {seed: '12'}], ['seed', {seed: 123}],
    ['date', {date: dateAt(NOW + DAY)}], ['date', {date: dateAt(NOW - 2 * DAY)}],
    ['date', {date: '2026-02-30'}], ['date', {date: null}]]) {
    r = await api(db, {path: '/api/match/start', method: 'POST', email: 'alice@example.test',
      json: dailyMatch(NOW, changes)});
    assert.equal(r.response.status, 400);
    assert.ok(r.data.fields.includes(field));
  }
  for (const json of [null, [], 'wrong']) {
    r = await api(db, {path: '/api/match/start', method: 'POST', email: 'alice@example.test', json});
    assert.equal(r.response.status, 400);
  }
  await startRun(db, 'alice@example.test', dailyMatch());
  await startRun(db, 'alice@example.test', dailyMatch(NOW - DAY));
}));

test('attempt owner, reuse, missing id, expiry, mismatched mode/seed/date/hero and elapsed time are enforced', async t => usingDb(t, async db => {
  const email = 'alice@example.test', m = quickMatch({duration: 120});
  const attemptId = await startRun(db, email, m);
  const send = (changes = {}, options = {}) => api(db, {path: '/api/match', method: 'POST',
    email, now: NOW + 120_000, json: {...m, attemptId, ...changes}, ...options});
  for (const changes of [{attemptId: undefined}, {attemptId: 'missing'}, {attemptId: {}},
    {seed: 99}, {hero: 'mender'}, {mode: 'daily', date: dateAt(), seed: S.dailySeed(dateAt())}]) {
    const r = await send(changes);
    assert.equal(r.response.status, 400);
    assert.deepEqual(r.data, {error: 'invalid', fields: ['attemptId']});
  }
  let r = await send({}, {email: 'bob@example.test'});
  assert.deepEqual(r.data, {error: 'invalid', fields: ['attemptId']});
  r = await send({}, {now: NOW + 116_999});
  assert.deepEqual(r.data, {error: 'invalid', fields: ['duration']});
  r = await send({}, {now: NOW + 12 * 60 * 60_000 + 1});
  assert.deepEqual(r.data, {error: 'invalid', fields: ['attemptId']});
  r = await send({}, {now: NOW + 117_000});
  assert.equal(r.response.status, 200);
  r = await send();
  assert.deepEqual(r.data, {error: 'invalid', fields: ['attemptId']});
  const dailyId = await startRun(db, email, dailyMatch(NOW - DAY));
  r = await api(db, {path: '/api/match', method: 'POST', email, now: NOW + 180_000,
    json: {...dailyMatch(), attemptId: dailyId}});
  assert.deepEqual(r.data, {error: 'invalid', fields: ['attemptId']});
  const count = await db.prepare('SELECT COUNT(*) AS n FROM matches').first();
  assert.equal(count.n, 1);
}));

test('concurrent reuse awards only once and does not consume a rate-limited attempt', async t => usingDb(t, async db => {
  const email = 'race@example.test', m = quickMatch();
  const attemptId = await startRun(db, email, m);
  const results = await Promise.all(Array.from({length: 6}, () => api(db, {
    path: '/api/match', method: 'POST', email, now: NOW + 120_000, json: {...m, attemptId},
  })));
  assert.equal(results.filter(r => r.response.status === 200).length, 1);
  for (const r of results.filter(r => r.response.status !== 200)) {
    assert.deepEqual(r.data, {error: 'invalid', fields: ['attemptId']});
  }
  for (let n = 0; n < 11; n++) assert.equal((await submit(db, {
    path: '/api/match', method: 'POST', email, now: NOW + 120_000, json: m,
  })).response.status, 200);
  const waiting = await startRun(db, email, m);
  const limited = await api(db, {path: '/api/match', method: 'POST', email,
    now: NOW + 120_000, json: {...m, attemptId: waiting}});
  assert.equal(limited.response.status, 429);
  assert.equal((await db.prepare('SELECT used_at FROM attempts WHERE id = ?').bind(waiting).first()).used_at, null);
  const released = await api(db, {path: '/api/match', method: 'POST', email,
    now: NOW + 720_000, json: {...m, attemptId: waiting}});
  assert.equal(released.response.status, 200);
}));

test('daily first started run counts when submitted second; abandoned first run cannot be replaced', async t => usingDb(t, async db => {
  const email = 'alice@example.test', first = dailyMatch(), second = dailyMatch(NOW, {eggs: 5});
  const firstId = await startRun(db, email, first);
  const secondId = await startRun(db, email, second, NOW + 1);
  let r = await api(db, {path: '/api/match', method: 'POST', email, now: NOW + 180_001,
    json: {...second, attemptId: secondId}});
  assert.equal(r.response.status, 200);
  assert.equal(r.data.counted, false);
  assert.equal(r.data.rank, null);
  assert.equal(r.data.xpGained, S.xpForMatch(second, false));
  r = await api(db, {path: '/api/match', method: 'POST', email, now: NOW + 180_002,
    json: {...first, attemptId: firstId}});
  assert.equal(r.response.status, 200);
  assert.equal(r.data.counted, true);
  assert.equal(r.data.xpGained, S.xpForMatch(first, true));
  const row = await db.prepare('SELECT score FROM daily_scores').first();
  assert.equal(row.score, S.score(first));
  await startRun(db, 'bob@example.test', first);
  const replayId = await startRun(db, 'bob@example.test', second, NOW + 1);
  r = await api(db, {path: '/api/match', method: 'POST', email: 'bob@example.test', now: NOW + 180_001,
    json: {...second, attemptId: replayId}});
  assert.equal(r.data.counted, false);
  assert.equal(r.data.rank, null);
}));

test('concurrent attempt starts permit twenty per rolling ten minutes and one first daily', async t => usingDb(t, async db => {
  const results = await Promise.all(Array.from({length: 24}, () => api(db, {
    path: '/api/match/start', method: 'POST', email: 'race@example.test', json: dailyMatch(),
  })));
  assert.equal(results.filter(r => r.response.status === 200).length, 20);
  assert.equal(results.filter(r => r.response.status === 429).length, 4);
  const first = await db.prepare('SELECT SUM(first_daily) AS n FROM attempts').first();
  assert.equal(first.n, 1);
  await startRun(db, 'race@example.test', dailyMatch(), NOW + 600_000);
}));

test('duration-scaled kill and egg ceilings enforce boundaries', async t => usingDb(t, async db => {
  for (const duration of [5, 12, 60, 120, 180, 250]) {
    for (const field of ['kills', 'eggs']) {
      const cap = field === 'kills' ? S.killCap(duration) : S.eggCap(duration);
      const m = quickMatch({duration, [field]: cap});
      const accepted = await submit(db, {path: '/api/match', method: 'POST', email: 'alice@example.test', json: m});
      assert.equal(accepted.response.status, 200);
      const rejected = await api(db, {path: '/api/match', method: 'POST', email: 'alice@example.test',
        json: {...m, [field]: cap + 1}});
      assert.equal(rejected.response.status, 400);
      assert.ok(rejected.data.fields.includes(field));
    }
  }
}));

test('curated callsigns accept optional 2-99 and generated names, reject free text', async t => usingDb(t, async db => {
  for (const callsign of ['Swift Falcon', 'Swift Falcon 2', 'Swift Falcon 99', 'Pilot-012345abcd']) {
    const r = await api(db, {path: '/api/profile', method: 'POST', email: 'alice@example.test', json: {callsign}});
    assert.equal(r.response.status, 200);
  }
  for (const callsign of ['Falcon-7', 'Swift Falcon 1', 'Swift Falcon 100', 'Swift Falcon 02',
    'swift Falcon', 'Swift  Falcon', 'Swift Falcon ', 'Pilot-012345abcg', 'Anything Else']) {
    const r = await api(db, {path: '/api/profile', method: 'POST', email: 'alice@example.test', json: {callsign}});
    assert.equal(r.response.status, 400);
    assert.equal(r.data.error, 'invalid_callsign');
  }
}));

test('event ids are required and retries deduplicate by anon id, including concurrent batches', async t => usingDb(t, async db => {
  const e = eventRecord();
  for (const id of [undefined, null, 123, 'short', 'a'.repeat(65), 'invalid.id']) {
    assert.equal((await postEvents(db, [{...e, id}])).response.status, 400);
  }
  let r = await postEvents(db, [e, e]);
  assert.deepEqual(r.data, {accepted: 1, duplicates: 1});
  const results = await Promise.all(Array.from({length: 4}, () => postEvents(db, [e])));
  for (const result of results) assert.deepEqual(result.data, {accepted: 0, duplicates: 1});
  r = await postEvents(db, [{...e, anonId: 'anon_0002'}]);
  assert.deepEqual(r.data, {accepted: 1, duplicates: 0});
  const count = await db.prepare('SELECT SUM(n) AS n FROM quotas').first();
  assert.equal(count.n, 2);
}));

test('anon quota is 300 per receipt day, retries are free, and quota failures roll back a batch', async t => usingDb(t, async db => {
  for (let i = 0; i < 5; i++) {
    const r = await postEvents(db, Array.from({length: 50}, () => eventRecord()));
    assert.equal(r.data.accepted, 50);
  }
  let r = await postEvents(db, Array.from({length: 49}, () => eventRecord()));
  assert.equal(r.data.accepted, 49);
  r = await postEvents(db, [eventRecord(), eventRecord()]);
  assert.equal(r.response.status, 429);
  assert.deepEqual(r.data, {error: 'quota'});
  assert.equal((await db.prepare('SELECT COUNT(*) AS n FROM events').first()).n, 299);
  const last = eventRecord();
  assert.equal((await postEvents(db, [last])).data.accepted, 1);
  assert.deepEqual((await postEvents(db, [last])).data, {accepted: 0, duplicates: 1});
  r = await postEvents(db, [eventRecord({ts: NOW - DAY})]);
  assert.equal(r.response.status, 429);
  r = await postEvents(db, [eventRecord()], {now: NOW + DAY});
  assert.equal(r.data.accepted, 1);
}));

test('session match-start quota is 60 across days; other event types and sessions remain allowed', async t => usingDb(t, async db => {
  for (const n of [50, 10]) {
    assert.equal((await postEvents(db, Array.from({length: n}, () => eventRecord({type: 'match_start'})))).data.accepted, n);
  }
  let r = await postEvents(db, [eventRecord({type: 'match_start'})], {now: NOW + DAY});
  assert.equal(r.response.status, 429);
  assert.deepEqual(r.data, {error: 'quota'});
  assert.equal((await postEvents(db, [eventRecord()])).data.accepted, 1);
  assert.equal((await postEvents(db, [eventRecord({type: 'match_start', sessionId: 'session_02'})])).data.accepted, 1);
}));

test('network quota hashes preferred IP plus receipt day, allows 5000 and never stores raw IP', async t => usingDb(t, async db => {
  const ip = '192.0.2.1', proxy = '198.51.100.2';
  const extraHeaders = {'cf-connecting-ip': ip, 'x-forwarded-for': proxy + ', 203.0.113.3'};
  for (let i = 0; i < 100; i++) {
    const r = await postEvents(db, Array.from({length: 50}, () => eventRecord({anonId: `network_${i}`})), {extraHeaders});
    assert.equal(r.data.accepted, 50);
  }
  const key = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',
    new TextEncoder().encode(ip + dateAt()))), b => b.toString(16).padStart(2, '0')).join('');
  assert.equal((await db.prepare('SELECT n FROM quotas WHERE key = ?').bind('network:' + key).first()).n, 5000);
  let r = await postEvents(db, [eventRecord({anonId: 'new_anon'})], {extraHeaders});
  assert.equal(r.response.status, 429);
  assert.deepEqual(r.data, {error: 'quota'});
  // The first forwarded hop resolves to the same network, irrespective of later hops.
  r = await postEvents(db, [eventRecord({anonId: 'new_anon'})], {extraHeaders: {'x-forwarded-for': ip + ', ' + proxy}});
  assert.equal(r.response.status, 429);
  assert.equal((await postEvents(db, [eventRecord({anonId: 'new_anon'})])).data.accepted, 1);
  assert.equal((await postEvents(db, [eventRecord()], {extraHeaders, now: NOW + DAY})).data.accepted, 1);
  const stored = JSON.stringify({events: (await db.prepare('SELECT * FROM events').all()).results,
    quotas: (await db.prepare('SELECT * FROM quotas').all()).results});
  for (const raw of [ip, proxy, '203.0.113.3']) assert.equal(stored.includes(raw), false);
}));

test('concurrent events cannot overshoot a quota and rejected batches leave no counters', async t => usingDb(t, async db => {
  await db.prepare('INSERT INTO quotas(key,day,n) VALUES (?,?,299)').bind('anon:anon_0001', dateAt()).run();
  const results = await Promise.all(Array.from({length: 10}, () => postEvents(db, [eventRecord()])));
  assert.equal(results.filter(r => r.response.status === 200).length, 1);
  assert.equal(results.filter(r => r.response.status === 429).length, 9);
  assert.equal((await db.prepare('SELECT n FROM quotas').first()).n, 300);
}));

test('legacy event migration preserves history, backfills quotas and supports idempotent schema application', async t => usingDb(t, async db => {
  db._native.exec(`DROP TABLE events; DROP TABLE quotas;
    CREATE TABLE events (id TEXT PRIMARY KEY,type TEXT NOT NULL,ts INTEGER NOT NULL,day TEXT NOT NULL,
      session_id TEXT NOT NULL,anon_id TEXT NOT NULL,player_id TEXT,props TEXT,received_at INTEGER NOT NULL);`);
  for (let i = 0; i < 60; i++) {
    await db.prepare(`INSERT INTO events VALUES (?,'match_start',?,?,'session_01','anon_0001',NULL,'{}',?)`)
      .bind(`legacy_${i}`, NOW, dateAt(), NOW).run();
  }
  db._native.exec(readFileSync(new URL('../server/migrations/001-public-hardening.sql', import.meta.url), 'utf8'));
  const schema = readFileSync(new URL('../server/schema.sql', import.meta.url), 'utf8');
  db._native.exec(schema);
  db._native.exec(schema);
  assert.equal((await db.prepare('SELECT COUNT(*) AS n FROM events WHERE id = event_id').first()).n, 60);
  assert.equal((await db.prepare("SELECT n FROM quotas WHERE key = 'session:session_01'").first()).n, 60);
  assert.equal((await postEvents(db, [eventRecord({type: 'match_start'})])).response.status, 429);
  assert.deepEqual((await postEvents(db, [eventRecord({id: 'legacy_0', type: 'match_start'})])).data,
    {accepted: 0, duplicates: 1});
  assert.equal((await postEvents(db, [eventRecord()])).data.accepted, 1);
}));

test('daily scores from before the attempt upgrade remain reserved', async t => usingDb(t, async db => {
  const email = 'alice@example.test';
  const first = await submit(db, {path: '/api/match', method: 'POST', email, json: dailyMatch()});
  assert.equal(first.response.status, 200);
  // Previous installations have matches and scores but no recorded starts.
  await db.prepare('DELETE FROM attempts').run();
  const replay = await submit(db, {path: '/api/match', method: 'POST', email, json: dailyMatch(NOW, {eggs: 5})});
  assert.equal(replay.response.status, 200);
  assert.equal(replay.data.counted, false);
  assert.equal((await db.prepare('SELECT score FROM daily_scores').first()).score, first.data.score);
}));

test('friend-room configuration works without D1 and fails closed for unsafe endpoints', async () => {
  const config = async (value, base = 'https://skyclutch.test') => {
    const r = await handle(new Request(base + '/api/rooms/config'), {ROOMS_URL: value});
    assert.equal(r.status, 200); return r.json();
  };
  for (const value of [undefined, '', 'http://example.test', 'https://user:pass@example.test',
    'https://example.test/path', 'https://example.test/?token=bad', 'javascript:bad', 'http://127.0.0.1:8788']) {
    assert.deepEqual(await config(value), {enabled: false, endpoint: null});
  }
  assert.deepEqual(await config('https://rooms.example.test/'), {enabled: true, endpoint: 'https://rooms.example.test'});
  assert.deepEqual(await config('http://127.0.0.1:8788', 'http://127.0.0.1:8787'), {enabled: true, endpoint: 'http://127.0.0.1:8788'});
});

after(() => {
  for (const body of responseBodies) assert.equal(body.includes('@'), false, `response leaked an email-shaped value: ${body}`);
});
