import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import test from 'node:test';
import { createDB } from '../server/d1-shim.mjs';

const read = path => readFileSync(new URL('../' + path, import.meta.url), 'utf8');
const source = read('dist/server/index.js');
const {default: worker} = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const request = (path, options) => new Request('https://local.invalid' + path, options);

test('packaged assets preserve the game, admin page, and shared rules byte for byte', async () => {
  for (const [path, file] of [['/', 'index.html'], ['/index.html', 'index.html'], ['/admin.html', 'admin.html'], ['/shared.js', 'shared.js']]) {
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
