import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import test, {after} from 'node:test';
import { createDB } from '../server/d1-shim.mjs';

const read = path => readFileSync(new URL('../' + path, import.meta.url), 'utf8');
const source = read('dist/server/index.js');
const {default: builtWorker} = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const responseBodies = [];
const worker = {
  async fetch(request, env) {
    const response = await builtWorker.fetch(request, env);
    if (new URL(request.url).pathname.startsWith('/api/')) responseBodies.push(await response.clone().text());
    return response;
  },
};
const request = (path, options) => new Request('https://local.invalid' + path, options);

test('packaged assets preserve the game, admin page, and shared rules byte for byte', async () => {
  for (const [path, file] of [['/', 'index.html'], ['/index.html', 'index.html'], ['/admin.html', 'admin.html'], ['/shared.js', 'shared.js'], ['/room-wire.js', 'room-wire.js'], ['/rooms-client.js', 'rooms-client.js']]) {
    const response = await worker.fetch(request(path), {});
    assert.equal(response.status, 200);
    assert.equal(await response.text(), read('game/' + file));
    assert.match(response.headers.get('content-type'), file.endsWith('.js') ? /javascript/ : /html/);
  }
});

test('asset HEAD, invalid methods, and unknown paths are bounded', async () => {
  const head = await worker.fetch(request('/', {method: 'HEAD'}), {});
  assert.equal(head.status, 200);
  assert.equal(await head.text(), '');
  assert.equal((await worker.fetch(request('/', {method: 'POST'}), {})).status, 405);
  for (const path of ['/.env', '/server/api.mjs', '/.openai/hosting.json', '/not-found']) {
    assert.equal((await worker.fetch(request(path), {})).status, 404);
  }
});

test('built Worker routes guest API requests and rejects unauthenticated writes', async () => {
  const env = {DB: createDB()};
  try {
    assert.deepEqual(await (await worker.fetch(request('/api/me'), env)).json(), {signedIn: false});
    const daily = await worker.fetch(request('/api/daily'), env);
    assert.equal(daily.status, 200);
    assert.equal(typeof (await daily.json()).seed, 'number');
    const write = await worker.fetch(request('/api/profile', {method: 'POST', body: '{}'}), env);
    assert.equal(write.status, 401);
  } finally { env.DB.close(); }
});

test('built Worker consumes simulated identity without exposing it; owner secret fails closed', async () => {
  const env = {DB: createDB()};
  const headers = {'oai-authenticated-user-email': 'worker@example.test'};
  try {
    // Local simulation only: this does not prove the Sites edge strips forged headers.
    const response = await worker.fetch(request('/api/me', {headers}), env);
    const text = await response.text();
    assert.equal(response.status, 200);
    assert.equal(JSON.parse(text).signedIn, true);
    assert.ok(!text.includes('@'));
    assert.equal((await worker.fetch(request('/api/admin/retention', {headers}), env)).status, 403);
  } finally { env.DB.close(); }
});

test('built Worker normalizes legacy equipment, validates hats and returns streaks and owned cosmetics', async () => {
  const env = {DB: createDB()};
  const headers = {'oai-authenticated-user-email': 'worker@example.test', 'content-type': 'application/json'};
  const call = async (path, json) => {
    const response = await worker.fetch(request(path, {
      headers, ...(json === undefined ? {} : {method: 'POST', body: JSON.stringify(json)}),
    }), env);
    return {status: response.status, data: await response.json()};
  };
  try {
    let result = await call('/api/me');
    assert.equal(result.data.stats.streak, 0);
    const defaults = {nest: 'nest_classic', trail: 'trail_none', hat: 'hat_none'};
    assert.deepEqual(result.data.equipped, defaults);
    await env.DB.prepare('UPDATE players SET xp = 300, equipped = ?')
      .bind(JSON.stringify({nest: 'nest_classic', trail: 'trail_none'})).run();
    assert.deepEqual((await call('/api/me')).data.equipped, defaults);
    result = await call('/api/profile', {callsign: 'Brave Puffin'});
    assert.equal(result.status, 200);
    assert.deepEqual(JSON.parse((await env.DB.prepare('SELECT equipped FROM players').first()).equipped), defaults);
    assert.equal((await call('/api/profile', {equipped: {...defaults, hat: 'hat_crown'}})).status, 400);
    assert.equal((await call('/api/profile', {equipped: {...defaults, hat: 'nest_classic'}})).status, 400);
    const equipped = {...defaults, hat: 'hat_beanie'};
    result = await call('/api/profile', {equipped});
    assert.equal(result.status, 200);
    assert.deepEqual(result.data.equipped, equipped);
    const {date: today} = (await call('/api/daily')).data;
    const yesterday = new Date(Date.parse(today + 'T00:00:00Z') - 86_400_000).toISOString().slice(0, 10);
    for (const [date, streak] of [[yesterday, 1], [today, 2]]) {
      const daily = (await call('/api/daily')).data;
      // Use the bundled shared rules for yesterday's seed, just as the client does.
      const S = globalThis.SkyShared;
      const m = {mode: 'daily', date, seed: date === today ? daily.seed : S.dailySeed(date),
        hero: 'guardian', placement: 2, eggs: 0, kills: 0, duration: 5, version: S.VERSION};
      const start = await call('/api/match/start', m);
      assert.equal(start.status, 200);
      // Advance the recorded start instead of waiting five seconds in a local smoke test.
      await env.DB.prepare('UPDATE attempts SET started_at = ? WHERE id = ?')
        .bind(Date.now() - 6000, start.data.attemptId).run();
      result = await call('/api/match', {...m, attemptId: start.data.attemptId});
      assert.equal(result.status, 200);
      assert.equal(result.data.streak, streak);
      const me = (await call('/api/me')).data;
      assert.equal(me.stats.streak, streak);
      assert.deepEqual(result.data.cosmetics, me.cosmetics);
      assert.ok(result.data.cosmetics.includes('hat_none'));
      assert.ok(result.data.cosmetics.includes('hat_beanie'));
      assert.deepEqual(me.equipped, equipped);
    }
    assert.ok(result.data.unlocked.includes('hat_flower'));
    assert.ok(result.data.cosmetics.includes('hat_flower'));
  } finally { env.DB.close(); }
});

test('Sites initial migration applies to a fresh database with the complete current schema', () => {
  const journal = JSON.parse(read('drizzle/meta/_journal.json'));
  assert.equal(journal.entries.length, 1);
  const sql = read('drizzle/' + journal.entries[0].tag + '.sql').replaceAll('\r\n', '\n');
  assert.equal(sql.replaceAll('--> statement-breakpoint\n', '').trim(), read('server/schema.sql').replaceAll('\r\n', '\n').trim());
  const db = new DatabaseSync(':memory:');
  const expected = new DatabaseSync(':memory:');
  try {
    db.exec('BEGIN');
    for (const statement of sql.split('--> statement-breakpoint')) db.exec(statement);
    db.exec('COMMIT');
    expected.exec(read('server/schema.sql').replaceAll('\r\n', '\n'));
    const inspect = database => database.prepare("SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name").all();
    assert.deepEqual(inspect(db), inspect(expected));
    assert.equal(db.prepare("SELECT COUNT(*) AS n FROM sqlite_master WHERE type='trigger'").get().n, 2);
  } finally { db.close(); expected.close(); }
});

after(() => {
  for (const body of responseBodies) assert.equal(body.includes('@'), false, `response leaked an email-shaped value: ${body}`);
});
