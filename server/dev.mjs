import { createServer } from 'node:http';
import { mkdirSync, readFileSync, statSync, createReadStream } from 'node:fs';
import { dirname, extname, isAbsolute, relative, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { Readable } from 'node:stream';
import { createDB } from './d1-shim.mjs';
import { handle } from './api.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const projectRoot = resolve(here, '..');
const gameRoot = resolve(projectRoot, 'game');
const BODY_LIMIT = 64 * 1024;
const mime = {
  '.css': 'text/css; charset=utf-8', '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8', '.json': 'application/json; charset=utf-8',
  '.png': 'image/png', '.svg': 'image/svg+xml', '.webp': 'image/webp', '.woff2': 'font/woff2',
};

function readDotEnv(path) {
  try {
    const values = {};
    for (const line of readFileSync(path, 'utf8').split(/\r?\n/)) {
      const match = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$/);
      if (!match) continue;
      let value = match[2];
      if ((value.startsWith('"') && value.endsWith('"')) || (value.startsWith("'") && value.endsWith("'"))) {
        value = value.slice(1, -1);
      }
      values[match[1]] = value;
    }
    return values;
  } catch (error) {
    if (error?.code === 'ENOENT') return {};
    throw error;
  }
}

function databasePath(config) {
  const requested = config.DB_PATH ?? process.env.DB_PATH;
  if (requested === ':memory:') return requested;
  if (requested) {
    const candidate = resolve(projectRoot, requested);
    const outside = relative(projectRoot, candidate);
    if (outside.startsWith('..') || isAbsolute(outside)) throw new Error('DB_PATH must stay inside the project');
    mkdirSync(dirname(candidate), { recursive: true });
    return candidate;
  }
  const path = resolve(projectRoot, '.wrangler', 'dev.sqlite');
  mkdirSync(dirname(path), { recursive: true });
  return path;
}

function reply(response, res) {
  const headers = Object.fromEntries(response.headers);
  res.writeHead(response.status, headers);
  if (!response.body) return res.end();
  Readable.fromWeb(response.body).on('error', () => res.destroy()).pipe(res);
}

function safeAsset(pathname) {
  let decoded;
  try { decoded = decodeURIComponent(pathname); } catch { return null; }
  if (decoded.includes('\0')) return null;
  const requested = decoded === '/' ? 'index.html' : decoded.replace(/^\/+/, '');
  const path = resolve(gameRoot, requested);
  const outside = relative(gameRoot, path);
  if (outside.startsWith('..') || isAbsolute(outside)) return null;
  return path;
}

function serveAsset(request, res) {
  if (!['GET', 'HEAD'].includes(request.method)) {
    res.writeHead(405, { allow: 'GET, HEAD' });
    return res.end();
  }
  const path = safeAsset(new URL(request.url || '/', 'http://localhost').pathname);
  if (!path) { res.writeHead(404); return res.end('Not found'); }
  let info;
  try { info = statSync(path); } catch { res.writeHead(404); return res.end('Not found'); }
  if (!info.isFile()) { res.writeHead(404); return res.end('Not found'); }
  res.writeHead(200, { 'content-type': mime[extname(path).toLowerCase()] || 'application/octet-stream', 'content-length': info.size });
  if (request.method === 'HEAD') return res.end();
  createReadStream(path).on('error', () => res.destroy()).pipe(res);
}

function requestFromNode(req) {
  const url = `http://${req.headers.host || 'localhost'}${req.url || '/'}`;
  const hasBody = !['GET', 'HEAD'].includes(req.method || 'GET');
  if (Number(req.headers['content-length']) > BODY_LIMIT && new URL(url).pathname.startsWith('/api/')) {
    return null;
  }
  return new Request(url, { method: req.method, headers: req.headers, body: hasBody ? Readable.toWeb(req) : undefined, duplex: hasBody ? 'half' : undefined });
}

export function startServer({ port = Number(process.env.PORT || 8787), config = readDotEnv(resolve(projectRoot, '.env')) } = {}) {
  const env = { DB: createDB(databasePath(config)), OWNER_EMAIL: process.env.OWNER_EMAIL ?? config.OWNER_EMAIL ?? '',
    METRICS_SINCE: process.env.METRICS_SINCE ?? config.METRICS_SINCE ?? '',
    ROOMS_URL: process.env.ROOMS_URL ?? config.ROOMS_URL ?? '' };
  const server = createServer(async (req, res) => {
    try {
      const route = new URL(req.url || '/', `http://${req.headers.host || 'localhost'}`).pathname;
      if (route === '/signin-with-chatgpt' || route === '/signout-with-chatgpt') {
        if (req.method !== 'GET') { res.writeHead(405, { allow: 'GET' }); return res.end(); }
        res.writeHead(302, { location: '/' });
        return res.end();
      }
      if (route.startsWith('/api/')) {
        const request = requestFromNode(req);
        if (!request) return reply(new Response(JSON.stringify({ error: 'body_too_large' }), {
          status: 413, headers: { 'content-type': 'application/json; charset=utf-8' },
        }), res);
        return reply(await handle(request, env), res);
      }
      return serveAsset(req, res);
    } catch {
      return reply(new Response(JSON.stringify({ error: 'invalid_request' }), {
        status: 400, headers: { 'content-type': 'application/json; charset=utf-8' },
      }), res);
    }
  });
  server.once('close', () => env.DB.close());
  server.listen(port, '127.0.0.1');
  return server;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const server = startServer();
  server.once('listening', () => console.log(`Skyclutch dev server: http://localhost:${server.address().port}`));
}
