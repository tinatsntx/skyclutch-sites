"""End-to-end: real dev server + in-memory D1 shim, sign-in simulated with the identity header.
Run: python tests/e2e.py   (needs Node 24+, Playwright + Chromium)"""
import json, os, socket, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'tests' / 'out'; OUT.mkdir(exist_ok=True)
H = 'oai-authenticated-user-email'
OWNER, ALICE, BOB = 'owner@example.test', 'alice@example.test', 'bob@example.test'
fails, errs, bodies = [], [], []
# Deliberate bad requests: alice opens the admin page, bob sends a free-text name and a forged result.
EXPECTED = {('alice', '403'), ('bob', '400')}

def check(ok, what):
    print(('ok   ' if ok else 'FAIL ') + what)
    if not ok: fails.append(what)

def free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p

port = free_port(); BASE = f'http://localhost:{port}'
env = dict(os.environ, PORT=str(port), DB_PATH=':memory:', OWNER_EMAIL=OWNER)
srv = subprocess.Popen(['node', 'server/dev.mjs'], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
for _ in range(100):
    try: urllib.request.urlopen(BASE + '/api/daily', timeout=1); break
    except Exception: time.sleep(0.1)
else:
    srv.kill(); sys.exit('dev server did not start')

def watch(page, tag):
    page.on('pageerror', lambda e: errs.append(f'{tag} pageerror: {e}'))
    page.on('console', lambda m: errs.append(f'{tag} console: {m.text}') if m.type == 'error' and not (tag, m.text.split('status of ')[-1][:3]) in EXPECTED else None)
    def on_resp(r):
        if '/api/' in r.url:
            try: bodies.append((tag, r.url, r.text()))
            except Exception: pass
    page.on('response', on_resp)

def signed_in(ctx, email):
    """Add the identity header to same-origin requests only, like the Sites edge would."""
    ctx.route(BASE + '/**', lambda route: route.continue_(headers={**route.request.headers, H: email}))
    return ctx

def api(page, path):
    return page.evaluate("p=>fetch(p).then(r=>r.json())", path)

def play_daily(page, wait_ms=7000, again=False):
    """Start the daily from the menu (or Retry on results), play in real time (the server checks
    wall-clock time against the reported duration), force the end, wait for results."""
    page.click('#rAgain' if again else '#btnDaily'); page.wait_for_timeout(wait_ms)
    page.evaluate("()=>window.SKY.endMatch()")
    page.wait_for_selector('#results:not([hidden])', timeout=8000)
    page.wait_for_timeout(1200)

try:
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        def new_ctx(**kw):  # the first-launch storybook is covered by tests/phase2.py
            c = b.new_context(**kw); c.add_init_script("try{localStorage.setItem('skyclutch.story','1')}catch(e){}"); return c
        today = json.loads(urllib.request.urlopen(BASE + '/api/daily').read())

        # Guest: full play works, sign-in offered, nothing posted to /api/match, events reach the server.
        g = new_ctx(viewport={'width': 1280, 'height': 800}).new_page(); watch(g, 'guest')
        g.goto(BASE + '/'); g.wait_for_timeout(1500)
        check(g.text_content('#pName').strip() == 'Guest', 'guest: menu shows Guest')
        check(g.is_visible('#lnkSign'), 'guest: sign-in link visible when backend answers')
        check(g.evaluate('()=>window.SKY.daily().seed') == today['seed'], 'guest: client daily seed equals server seed')
        with g.expect_response(lambda r: '/api/events' in r.url and r.request.method == 'POST', timeout=10000) as ev:
            play_daily(g)
        check(ev.value.status == 200, 'guest: events batch accepted (200)')
        check(g.is_visible('#rSign'), 'guest: results offer sign-in for the leaderboard')
        check(not any(t == 'guest' and u.endswith('/api/match') for t, u, _ in bodies), 'guest: no /api/match post')
        g.screenshot(path=str(OUT / 'e2e_guest_results.png'))

        # Alice: signed in, first daily counts and ranks, replay does not count.
        a = signed_in(new_ctx(viewport={'width': 1280, 'height': 800}), ALICE).new_page(); watch(a, 'alice')
        a.goto(BASE + '/'); a.wait_for_timeout(1500)
        call_a = a.text_content('#pName').strip()
        check(call_a.startswith('Pilot-') and '@' not in call_a, f'alice: generated callsign shown ({call_a})')
        with a.expect_response(lambda r: r.url.endswith('/api/match'), timeout=10000) as mr:
            play_daily(a)
        m1 = mr.value.json()
        check(mr.value.status == 200 and m1.get('counted') is True and m1.get('rank') == 1, f'alice: first daily counted, rank 1 ({m1})')
        rtext = a.text_content('#results')
        check('@' not in rtext and str(m1['xpGained']) in rtext, 'alice: results show server XP, no @')
        a.screenshot(path=str(OUT / 'e2e_alice_results.png'))
        with a.expect_response(lambda r: r.url.endswith('/api/match'), timeout=10000) as mr2:
            play_daily(a, again=True)
        m2 = mr2.value.json()
        check(m2.get('counted') is False, 'alice: daily replay not counted')
        check('count' in a.text_content('#results').lower(), 'alice: results say the replay does not count')

        # Bob: second player on the board; rename works and shows on the leaderboard.
        bc = signed_in(new_ctx(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True), BOB)
        bp = bc.new_page(); watch(bp, 'bob')
        bp.goto(BASE + '/'); bp.wait_for_timeout(1500)
        r = bp.evaluate("()=>fetch('/api/profile',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({callsign:'Swift Falcon 42'})}).then(r=>r.status)")
        check(r == 200, 'bob: callsign change accepted')
        with bp.expect_response(lambda r: r.url.endswith('/api/match'), timeout=10000) as mb:
            play_daily(bp)
        check(mb.value.json().get('counted') is True, 'bob: first daily counted')
        bad = bp.evaluate("()=>fetch('/api/profile',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({callsign:'Free Text Name'})}).then(r=>r.status)")
        check(bad == 400, 'bob: free-text callsign rejected')
        forged = bp.evaluate("""async()=>{const d=window.SKY.daily(),j=(u,b)=>fetch(u,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(b)}).then(r=>r.json().then(x=>[r.status,x]));
          const [,s]=await j('/api/match/start',{mode:'quick',seed:777,hero:'striker'});
          return j('/api/match',{mode:'quick',seed:777,hero:'striker',placement:1,eggs:8,kills:20,duration:120,version:window.SkyShared.VERSION,attemptId:s.attemptId});}""")
        check(forged[0] == 400 and 'duration' in forged[1].get('fields', []), f'bob: forged 120 s result seconds after start rejected ({forged})')
        board = api(bp, f"/api/leaderboard?board=daily&date={today['date']}")
        names = [x['callsign'] for x in board['rows']]
        check(len(names) == 2 and call_a in names and 'Swift Falcon 42' in names, f'daily board has both players ({names})')
        allb = api(bp, '/api/leaderboard?board=all')
        check(len(allb['rows']) >= 2 and allb['me'] is not None, 'all-time board lists players and me row')
        check(bp.evaluate('()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth'), 'bob (phone): no horizontal scroll')

        # Admin page: owner sees the stop-rule numbers, others see "Owner only."
        o = signed_in(new_ctx(), OWNER).new_page(); watch(o, 'owner')
        ret = None
        o.goto(BASE + '/admin.html'); o.wait_for_timeout(1200)
        ret = api(o, '/api/admin/retention')
        check(ret.get('newPlayers', 0) >= 3, f"owner: retention counts new players ({ret.get('newPlayers')})")
        check(ret.get('secondMatch', {}).get('hit', 0) >= 1, 'owner: alice counted as starting a second match in first session')
        otext = o.inner_text('body'); print('   admin page:', ' '.join(otext.split())[:300])
        check('Owner only' not in otext and '@' not in otext, 'owner: admin page renders numbers, no @')
        o.screenshot(path=str(OUT / 'e2e_admin.png'), full_page=True)
        a.goto(BASE + '/admin.html'); a.wait_for_timeout(1000)
        check('Owner only' in a.text_content('body'), 'alice: admin page says Owner only')
        st = a.evaluate("()=>fetch('/api/admin/retention').then(r=>r.status)")
        check(st == 403, 'alice: retention API 403')
        b.close()
finally:
    srv.terminate()
    try: srv.wait(timeout=5)
    except Exception: srv.kill()

leaks = [(t, u) for t, u, body in bodies if '@' in body]
check(not leaks, f'no API response body contains @ ({len(bodies)} responses checked)')
check(not errs, 'no page or console errors')
for e in errs[:10]: print('  ', e)
print('e2e', 'OK' if not fails else f'FAILED {len(fails)}')
sys.exit(1 if fails else 0)
