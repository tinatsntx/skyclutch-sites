import '../game/shared.js';
const S = globalThis.SkyShared;
const TEN_MINUTES = 600_000;
// A match can sit paused (the tab hidden by a phone call) for a long time; keep its attempt valid.
const ATTEMPT_TTL = 12 * 60 * 60_000;
const DAY = 86_400_000;
const BODY_LIMIT = 64 * 1024;
const encoder = new TextEncoder();

class ApiError extends Error {
  constructor(status, code, extra = {}) { super(code); Object.assign(this, {status, code, extra}); }
}
const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status, headers: {'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store'},
});
const fail = (status, code, extra) => { throw new ApiError(status, code, extra); };
const dateAt = ms => S.utcDate(new Date(ms));
function validDate(value) { try { return S.validDate(value); } catch { return false; } }
const statement = (db, sql, ...args) => db.prepare(sql).bind(...args);
async function all(db, sql, ...args) { return (await statement(db, sql, ...args).all()).results; }

async function body(request) {
  if (Number(request.headers.get('content-length')) > BODY_LIMIT) fail(413, 'body_too_large');
  const reader = request.body?.getReader();
  const chunks = []; let size = 0;
  if (reader) {
    try {
      for (;;) {
        const {done, value} = await reader.read();
        if (done) break;
        size += value.byteLength;
        if (size > BODY_LIMIT) { await reader.cancel(); fail(413, 'body_too_large'); }
        chunks.push(value);
      }
    } finally { reader.releaseLock(); }
  }
  const bytes = new Uint8Array(size); let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }
  try { return JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(bytes)); }
  catch { fail(400, 'invalid_json'); }
}

async function identity(request) {
  const normalized = (request.headers.get('oai-authenticated-user-email') || '').trim().toLowerCase();
  if (!normalized) return null;
  const hash = await crypto.subtle.digest('SHA-256', encoder.encode(normalized));
  return Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, '0')).join('');
}
function isOwner(request, env) {
  const owner = typeof env.OWNER_EMAIL === 'string' ? env.OWNER_EMAIL.trim().toLowerCase() : '';
  return !!owner && owner === (request.headers.get('oai-authenticated-user-email') || '').trim().toLowerCase();
}
async function playerFor(db, hash, now) {
  let player = await statement(db, 'SELECT * FROM players WHERE email_hash = ?', hash).first();
  if (!player) {
    // UUID suffixes provide ample space; database uniqueness handles collisions and concurrent sign-ins.
    for (let attempt = 0; attempt < 8 && !player; attempt++) {
      const id = crypto.randomUUID();
      const callsign = `Pilot-${id.replaceAll('-', '').slice(0, 10)}`;
      await statement(db, `INSERT OR IGNORE INTO players
        (id,email_hash,callsign,callsign_lc,xp,equipped,created_at,last_seen) VALUES (?,?,?,?,0,?,?,?)`,
      id, hash, callsign, callsign.toLowerCase(), JSON.stringify(S.normalizeEquip(S.DEFAULT_EQUIPPED)), now, now).run();
      player = await statement(db, 'SELECT * FROM players WHERE email_hash = ?', hash).first();
    }
    if (!player) fail(503, 'try_again');
  }
  await statement(db, 'UPDATE players SET last_seen = ? WHERE id = ?', now, player.id).run();
  return player;
}
const dailyDates = (db, player) => statement(db, 'SELECT date FROM daily_scores WHERE player_id = ?', player.id);
async function statsFor(db, player, now) {
  const counts = await statement(db, `SELECT COUNT(*) AS matches,
    COALESCE(SUM(CASE WHEN placement = 1 THEN 1 ELSE 0 END),0) AS wins
    FROM matches WHERE player_id = ?`, player.id).first();
  const days = (await dailyDates(db, player).all()).results.map(row => row.date);
  return {matches: counts.matches, wins: counts.wins, dailyDays: days.length,
    streak: S.streakFor(days, dateAt(now)), level: S.levelForXp(player.xp)};
}
async function dailyRank(db, date, playerId) {
  const row = await statement(db, `SELECT 1 + (SELECT COUNT(*) FROM daily_scores d
    WHERE d.date = s.date AND (d.score > s.score OR (d.score = s.score AND
    (d.created_at < s.created_at OR (d.created_at = s.created_at AND d.match_id < s.match_id))))) AS rank,
    s.score FROM daily_scores s WHERE s.date = ? AND s.player_id = ?`, date, playerId).first();
  return row;
}
async function me(db, player, now) {
  const stats = await statsFor(db, player, now);
  const date = dateAt(now), daily = await dailyRank(db, date, player.id);
  return {signedIn: true, callsign: player.callsign, xp: player.xp, level: stats.level,
    cosmetics: S.unlocksFor(stats), equipped: S.normalizeEquip(JSON.parse(player.equipped)),
    stats: {matches: stats.matches, wins: stats.wins, dailyDays: stats.dailyDays, streak: stats.streak},
    daily: {date, played: !!daily, score: daily?.score ?? null, rank: daily?.rank ?? null}};
}

async function profile(db, player, input, now) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) fail(400, 'invalid');
  const callsign = input.callsign === undefined ? player.callsign : input.callsign;
  if (!S.validCallsign(callsign)) fail(400, 'invalid_callsign');
  const equipped = input.equipped === undefined ? JSON.parse(player.equipped) : input.equipped;
  // Missing slots in old saves get defaults; explicitly malformed updates still fail validation.
  if (input.equipped !== undefined && (!equipped || typeof equipped !== 'object' || Array.isArray(equipped) ||
      S.EQUIP_KINDS.some(kind => Object.hasOwn(equipped, kind) && typeof equipped[kind] !== 'string'))) {
    fail(400, 'invalid_equipped');
  }
  const cleanEquip = S.normalizeEquip(equipped);
  if (!S.validEquip(cleanEquip, S.unlocksFor(await statsFor(db, player, now)))) fail(400, 'invalid_equipped');
  // Normalization keeps only the validated slots, never arbitrary extra properties supplied by a caller.
  try {
    await statement(db, 'UPDATE players SET callsign = ?, callsign_lc = ?, equipped = ? WHERE id = ?',
      callsign, callsign.toLowerCase(), JSON.stringify(cleanEquip), player.id).run();
  } catch (error) {
    const taken = await statement(db, 'SELECT id FROM players WHERE callsign_lc = ?', callsign.toLowerCase()).first();
    if (taken && taken.id !== player.id) fail(409, 'callsign_taken');
    throw error;
  }
  return me(db, {...player, callsign, equipped: JSON.stringify(cleanEquip)}, now);
}

async function startMatch(db, player, m, now) {
  const fields = [];
  if (!m || typeof m !== 'object' || Array.isArray(m)) fail(400, 'invalid', {fields: ['body']});
  if (!S.MODES.includes(m.mode)) fields.push('mode');
  if (!S.HERO_KEYS.includes(m.hero)) fields.push('hero');
  if (!Number.isInteger(m.seed) || m.seed < 1 || m.seed > 0xffffffff) fields.push('seed');
  if (m.mode === 'daily') {
    if (!validDate(m.date) || ![dateAt(now), dateAt(now - DAY)].includes(m.date)) fields.push('date');
    if (validDate(m.date) && m.seed !== S.dailySeed(m.date) && !fields.includes('seed')) fields.push('seed');
  }
  if (fields.length) fail(400, 'invalid', {fields});
  const id = crypto.randomUUID(), date = m.mode === 'daily' ? m.date : null;
  const result = await statement(db, `INSERT INTO attempts
    (id,player_id,mode,date,seed,hero,started_at,used_at,first_daily)
    SELECT ?,?,?,?,?,?,?,NULL,CASE WHEN ? = 'daily' AND NOT EXISTS
    (SELECT 1 FROM attempts WHERE player_id = ? AND mode = 'daily' AND date = ?)
    AND NOT EXISTS (SELECT 1 FROM daily_scores WHERE player_id = ? AND date = ?) THEN 1 ELSE 0 END
    WHERE (SELECT COUNT(*) FROM attempts WHERE player_id = ? AND started_at > ?) < 20`,
  id, player.id, m.mode, date, m.seed, m.hero, now, m.mode, player.id, date, player.id, date, player.id, now - TEN_MINUTES).run();
  if (!result.meta.changes) fail(429, 'rate_limited');
  return {attemptId: id};
}

async function match(db, player, m, now) {
  let validation;
  try { validation = S.validateMatch(m); } catch { validation = {ok: false, errors: ['date']}; }
  if (!validation.ok) fail(400, 'invalid', {fields: validation.errors});
  if (m.version.includes('@')) fail(400, 'invalid', {fields: ['version']});
  if (m.mode === 'daily' && ![dateAt(now), dateAt(now - DAY)].includes(m.date)) {
    fail(400, 'invalid', {fields: ['date']});
  }
  const invalidAttempt = () => fail(400, 'invalid', {fields: ['attemptId']});
  if (typeof m.attemptId !== 'string') invalidAttempt();
  const attempt = await statement(db, 'SELECT * FROM attempts WHERE id = ?', m.attemptId).first();
  const date = m.mode === 'daily' ? m.date : null;
  if (!attempt || attempt.player_id !== player.id || attempt.used_at !== null ||
      attempt.mode !== m.mode || attempt.date !== date || attempt.seed !== m.seed || attempt.hero !== m.hero ||
      attempt.started_at < now - ATTEMPT_TTL || attempt.started_at > now) invalidAttempt();
  if (now - attempt.started_at < (m.duration - 3) * 1000) fail(400, 'invalid', {fields: ['duration']});
  const id = crypto.randomUUID(), score = S.score(m);
  const baseXp = S.xpForMatch(m, false), bonusXp = S.xpForMatch(m, true) - baseXp;
  const snapshot = () => statement(db, `SELECT xp,
    (SELECT COUNT(*) FROM matches WHERE player_id = ?) AS matches,
    (SELECT COUNT(*) FROM matches WHERE player_id = ? AND placement = 1) AS wins,
    (SELECT COUNT(*) FROM daily_scores WHERE player_id = ?) AS dailyDays
    FROM players WHERE id = ?`, player.id, player.id, player.id, player.id);
  // The insert claims an unused attempt; consumption and all awards share one atomic batch.
  // Snapshot milestones inside that batch so concurrent matches report each unlock only once.
  const results = await db.batch([
    snapshot(),
    statement(db, `INSERT INTO matches
      (id,player_id,mode,date,seed,hero,placement,eggs,kills,duration,score,xp_gained,version,counted,created_at)
      SELECT ?,?,?,?,?,?,?,?,?,?,?,? + ? * first_daily,?,first_daily,? FROM attempts
      WHERE id = ? AND player_id = ? AND used_at IS NULL AND mode = ? AND seed = ? AND hero = ?
      AND date IS ? AND started_at >= ? AND started_at <= ?
      AND (SELECT COUNT(*) FROM matches WHERE player_id = ? AND created_at > ?) < 12`,
    id, player.id, m.mode, date, m.seed, m.hero, m.placement, m.eggs, m.kills, m.duration, score,
    baseXp, bonusXp, m.version, now, m.attemptId, player.id, m.mode, m.seed, m.hero, date,
    now - ATTEMPT_TTL, now - Math.max(0, (m.duration - 3) * 1000), player.id, now - TEN_MINUTES),
    statement(db, `INSERT INTO daily_scores (date,player_id,score,match_id,created_at)
      SELECT date,player_id,score,id,created_at FROM matches WHERE id = ? AND counted = 1`, id),
    statement(db, `UPDATE players SET xp = xp + COALESCE((SELECT xp_gained FROM matches WHERE id = ?),0)
      WHERE id = ?`, id, player.id),
    snapshot(),
    statement(db, 'SELECT xp_gained,counted FROM matches WHERE id = ?', id),
    statement(db, `UPDATE attempts SET used_at = ? WHERE id = ?
      AND EXISTS (SELECT 1 FROM matches WHERE id = ?)`, now, m.attemptId, id),
    statement(db, 'SELECT used_at FROM attempts WHERE id = ?', m.attemptId),
    dailyDates(db, player),
  ]);
  if (results[1].meta.changes === 0) {
    if (results[7].results[0]?.used_at !== null) invalidAttempt();
    fail(429, 'rate_limited');
  }
  const before = results[0].results[0], after = results[4].results[0], saved = results[5].results[0];
  before.level = S.levelForXp(before.xp);
  after.level = S.levelForXp(after.xp);
  const unlocked = S.newlyUnlocked(before, after);
  const owned = S.unlocksFor(after);
  await db.batch(owned.map(item => statement(db,
    'INSERT OR IGNORE INTO unlocks (player_id,item,at) VALUES (?,?,?)', player.id, item, now)));
  return {xpGained: saved.xp_gained, xp: after.xp, level: after.level, unlocked, cosmetics: owned,
    streak: S.streakFor(results[8].results.map(row => row.date), dateAt(now)),
    counted: !!saved.counted, rank: date ? (await dailyRank(db, date, player.id))?.rank ?? null : null, score};
}

async function leaderboard(db, url, player) {
  const board = url.searchParams.get('board');
  if (!['daily', 'all'].includes(board)) fail(400, 'invalid_board');
  const date = url.searchParams.get('date');
  let ranked;
  if (board === 'daily') {
    if (!validDate(date)) fail(400, 'invalid_date');
    ranked = `SELECT p.id,p.callsign,p.xp,d.score,ROW_NUMBER() OVER
      (ORDER BY d.score DESC,d.created_at ASC,d.match_id ASC) AS rank
      FROM daily_scores d JOIN players p ON p.id = d.player_id WHERE d.date = ?`;
  } else {
    ranked = `SELECT id,callsign,xp,ROW_NUMBER() OVER
      (ORDER BY xp DESC,created_at ASC,id ASC) AS rank FROM players`;
  }
  const args = board === 'daily' ? [date] : [];
  const rows = await all(db, `SELECT * FROM (${ranked}) WHERE rank <= 50 ORDER BY rank`, ...args);
  const own = player ? await statement(db, `SELECT * FROM (${ranked}) WHERE id = ?`, ...args, player.id).first() : null;
  const publicRow = row => ({rank: row.rank, callsign: row.callsign, level: S.levelForXp(row.xp),
    ...(board === 'daily' ? {score: row.score} : {xp: row.xp})});
  return {board, ...(board === 'daily' ? {date} : {}), rows: rows.map(publicRow), me: own ? publicRow(own) : null};
}

async function events(db, hash, input, now, request) {
  if (!Array.isArray(input) || input.length < 1 || input.length > 50) fail(400, 'invalid_events');
  const ids = /^[A-Za-z0-9_-]{8,64}$/;
  const prepared = input.map(event => {
    if (!event || !['session_start', 'match_start', 'match_end'].includes(event.type) ||
      typeof event.id !== 'string' || !ids.test(event.id) ||
      !Number.isFinite(event.ts) || !Number.isSafeInteger(event.ts) ||
      !ids.test(event.sessionId) || typeof event.sessionId !== 'string' ||
      !ids.test(event.anonId) || typeof event.anonId !== 'string') fail(400, 'invalid_events');
    const props = JSON.stringify(event.props ?? {});
    // Analytics cannot become a side channel for storing email addresses.
    if (encoder.encode(props).length > 1024 || props.includes('@')) fail(400, 'invalid_props');
    const ts = event.ts >= now - 7 * DAY && event.ts <= now + 300_000 ? event.ts : now;
    return {...event, ts, props, day: dateAt(ts)};
  });
  const player = hash ? await playerFor(db, hash, now) : null;
  const ip = request.headers.get('cf-connecting-ip')?.trim() ||
    request.headers.get('x-forwarded-for')?.split(',')[0].trim();
  const network = ip ? Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',
    encoder.encode(ip + dateAt(now)))), b => b.toString(16).padStart(2, '0')).join('') : null;
  const rowIds = prepared.map(() => crypto.randomUUID());
  let results;
  try {
    // Database triggers enforce quotas and increment counters only for new events.
    // A quota failure rolls back the entire batch, including its counters.
    results = await db.batch([
      ...prepared.map((event, i) => statement(db, `INSERT OR IGNORE INTO events
        (id,event_id,type,ts,day,session_id,anon_id,player_id,props,received_at,network_key)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)`, rowIds[i], event.id, event.type, event.ts, event.day,
      event.sessionId, event.anonId, player?.id ?? null, event.props, now, network)),
      // Count our inserted ids explicitly: driver change counts may include trigger writes.
      statement(db, `SELECT COUNT(*) AS n FROM events WHERE id IN (${rowIds.map(() => '?').join(',')})`, ...rowIds),
    ]);
  } catch (error) {
    if (String(error.message).includes('event_quota')) fail(429, 'quota');
    throw error;
  }
  const accepted = results.at(-1).results[0].n;
  return {accepted, duplicates: input.length - accepted};
}

// METRICS_SINCE: 'YYYY-MM-DD' (midnight UTC) or an ISO timestamp with Z or an offset.
// Players first seen before it are left out of retention; their data is kept.
function metricsSince(raw) {
  if (typeof raw !== 'string' || !raw.trim()) return {since: null};
  const value = raw.trim();
  const ms = /^\d{4}-\d{2}-\d{2}$/.test(value) ? (validDate(value) ? Date.parse(value + 'T00:00:00Z') : NaN)
    : /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/.test(value) ? Date.parse(value) : NaN;
  return Number.isFinite(ms) ? {since: ms} : {since: null, error: 'invalid'};
}

async function retention(db, now, env) {
  const cutoff = metricsSince(env.METRICS_SINCE);
  // Return only cohort aggregates, never the event history or individual visitors.
  const rows = await all(db, `WITH
    people AS (SELECT anon_id, MIN(day) AS first_day FROM events GROUP BY anon_id HAVING MIN(ts) >= ?),
    sessions AS (SELECT anon_id,session_id,ROW_NUMBER() OVER
      (PARTITION BY anon_id ORDER BY ts,received_at,id) AS rn FROM events WHERE type = 'session_start'),
    days AS (SELECT DISTINCT anon_id,day FROM events),
    starts AS (SELECT anon_id,session_id,COUNT(*) AS n FROM events
      WHERE type = 'match_start' GROUP BY anon_id,session_id),
    flags AS (SELECT p.first_day,
      CASE WHEN COALESCE(s.n,0) >= 2 THEN 1 ELSE 0 END AS second,
      CASE WHEN date(p.first_day,'+1 day') < ? THEN 1 ELSE 0 END AS eligible1,
      CASE WHEN date(p.first_day,'+7 day') < ? THEN 1 ELSE 0 END AS eligible7,
      CASE WHEN d1.day IS NOT NULL THEN 1 ELSE 0 END AS hit1,
      CASE WHEN d7.day IS NOT NULL THEN 1 ELSE 0 END AS hit7
      FROM people p LEFT JOIN sessions f ON f.anon_id = p.anon_id AND f.rn = 1
      LEFT JOIN starts s ON s.anon_id = p.anon_id AND s.session_id = f.session_id
      LEFT JOIN days d1 ON d1.anon_id = p.anon_id AND d1.day = date(p.first_day,'+1 day')
      LEFT JOIN days d7 ON d7.anon_id = p.anon_id AND d7.day = date(p.first_day,'+7 day'))
    SELECT first_day AS day,COUNT(*) AS n,SUM(second) AS second,
      SUM(eligible1) AS eligible1,SUM(eligible7) AS eligible7,
      SUM(eligible1 * hit1) AS hit1,SUM(eligible7 * hit7) AS hit7
    FROM flags GROUP BY first_day ORDER BY first_day`, cutoff.since ?? 0, dateAt(now), dateAt(now));
  const metric = (eligible, hit, target) => ({eligible, hit, rate: eligible ? hit / eligible : null,
    target, pass: eligible ? hit / eligible >= target : null});
  const metrics = row => ({newPlayers: row.n, secondMatch: metric(row.n, row.second, 0.6),
    d1: metric(row.eligible1, row.hit1, 0.3), d7: metric(row.eligible7, row.hit7, 0.07)});
  const totals = {n: 0, second: 0, eligible1: 0, eligible7: 0, hit1: 0, hit7: 0};
  for (const row of rows) for (const key of Object.keys(totals)) totals[key] += row[key];
  return {asOf: new Date(now).toISOString(),
    since: cutoff.since === null ? null : new Date(cutoff.since).toISOString(), ...(cutoff.error ? {sinceError: cutoff.error} : {}),
    ...metrics(totals),
    cohorts: rows.map(row => ({day: row.day, ...metrics(row)}))};
}

/** Portable Fetch/D1 handler. Identity header authenticity must be guaranteed by the host. */
export async function handle(request, env, opts = {}) {
  try {
    const now = opts.now ?? Date.now();
    const url = new URL(request.url), route = url.pathname;
    const methods = {'/api/me': 'GET', '/api/profile': 'POST', '/api/daily': 'GET', '/api/match': 'POST', '/api/match/start': 'POST',
      '/api/leaderboard': 'GET', '/api/events': 'POST', '/api/admin/retention': 'GET', '/api/rooms/config': 'GET'};
    if (!Object.hasOwn(methods, route)) fail(404, 'not_found');
    if (request.method !== methods[route]) return new Response(JSON.stringify({error: 'method_not_allowed'}), {
      status: 405, headers: {'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', allow: methods[route]},
    });
    // Simple cross-site POSTs can be sent without CORS preflight. Refuse them before any writes.
    const origin = request.headers.get('origin');
    if (request.method === 'POST' && origin !== null && origin !== url.origin) fail(403, 'cross_origin');
    if (route === '/api/daily') { const date = dateAt(now); return json({date, seed: S.dailySeed(date)}); }
    if (route === '/api/rooms/config') {
      let endpoint = null;
      try {
        const u = new URL(env.ROOMS_URL);
        const local = ['localhost', '127.0.0.1'].includes(url.hostname) && ['localhost', '127.0.0.1'].includes(u.hostname) && u.protocol === 'http:';
        if ((u.protocol === 'https:' || local) && !u.username && !u.password && !u.search && !u.hash && u.pathname === '/') endpoint = u.origin;
      } catch {}
      return json({enabled: endpoint !== null, endpoint});
    }
    if (route === '/api/admin/retention') {
      if (!isOwner(request, env)) fail(403, 'forbidden');
      return json(await retention(env.DB, now, env));
    }
    const hash = await identity(request);
    if (route === '/api/events') return json(await events(env.DB, hash, await body(request), now, request));
    if (route === '/api/me' && !hash) return json({signedIn: false});
    if (['/api/profile', '/api/match', '/api/match/start'].includes(route) && !hash) fail(401, 'unauthorized');
    const player = hash ? await playerFor(env.DB, hash, now) : null;
    if (route === '/api/me') return json(await me(env.DB, player, now));
    if (route === '/api/profile') return json(await profile(env.DB, player, await body(request), now));
    if (route === '/api/match/start') return json(await startMatch(env.DB, player, await body(request), now));
    if (route === '/api/match') return json(await match(env.DB, player, await body(request), now));
    return json(await leaderboard(env.DB, url, player));
  } catch (error) {
    if (error instanceof ApiError) return json({error: error.code, ...error.extra}, error.status);
    return json({error: 'internal'}, 500);
  }
}
