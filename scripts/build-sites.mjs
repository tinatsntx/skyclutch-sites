// Build the dependency-free Worker ESM artifact expected by Sites.
// Embed the existing assets because this starter has no automatic ASSETS binding.
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const root = new URL('../', import.meta.url);
const read = path => readFileSync(new URL(path, root), 'utf8');
const hosting = JSON.parse(read('.openai/hosting.json'));
assert.ok(hosting.project_id, 'Register a Site before building');
assert.equal(hosting.d1, 'DB');
assert.equal(hosting.static, undefined, 'D1 requires Worker output');

const shared = read('game/shared.js');
const api = read('server/api.mjs');
const worker = read('server/worker.mjs');
assert.ok(api.startsWith("import '../game/shared.js';"), 'Review changed API imports');
assert.ok(worker.startsWith("import { handle } from './api.mjs';"), 'Review changed Worker imports');
assert.equal((worker.match(/export default/g) || []).length, 1);

const assets = {};
for (const [name, mime] of [
  ['index.html', 'text/html; charset=utf-8'],
  ['admin.html', 'text/html; charset=utf-8'],
  ['shared.js', 'text/javascript; charset=utf-8'],
  ['room-wire.js', 'text/javascript; charset=utf-8'],
  ['rooms-client.js', 'text/javascript; charset=utf-8'],
]) assets['/' + name] = {body: read('game/' + name), mime};

const output = `${shared}\n${api.replace("import '../game/shared.js';", '')}\n` +
  worker.replace("import { handle } from './api.mjs';", '').replace('export default', 'const skyWorker =') +
  `\nconst skyAssets = new Map(Object.entries(${JSON.stringify(assets)}));
const embeddedAssets = {
  async fetch(request) {
    if (!['GET', 'HEAD'].includes(request.method)) {
      return new Response(null, {status: 405, headers: {allow: 'GET, HEAD'}});
    }
    const path = new URL(request.url).pathname;
    const asset = skyAssets.get(path === '/' ? '/index.html' : path);
    if (!asset) return new Response('Not found', {status: 404});
    return new Response(request.method === 'HEAD' ? null : asset.body, {
      headers: {'content-type': asset.mime, 'cache-control': 'no-store', 'x-content-type-options': 'nosniff'},
    });
  },
};
export default {
  fetch(request, env, ctx) {
    return skyWorker.fetch(request, {...env, ASSETS: embeddedAssets}, ctx);
  },
};
`;

// The data URL also verifies that the artifact has no unresolved file imports.
const built = await import('data:text/javascript;base64,' + Buffer.from(output).toString('base64'));
assert.equal(typeof built.default?.fetch, 'function');
for (const folder of ['dist/server/', 'dist/.openai/']) {
  mkdirSync(new URL(folder, root), {recursive: true});
}
writeFileSync(new URL('dist/server/index.js', root), output);
writeFileSync(new URL('dist/.openai/hosting.json', root), JSON.stringify(hosting, null, 2) + '\n');
console.log(`Built ${fileURLToPath(new URL('dist/server/index.js', root))} (${Buffer.byteLength(output)} bytes)`);
