"""Client net layer checks: guest offline, signed-in mock, daily submit, event batching, file:// isolation.
Serves game/ over a local http.server and mocks /api/* with page.route. Run: python tests/client_net.py"""
import json, re, sys, threading, functools
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]; GAME=ROOT/'game'
ID=re.compile(r'^[A-Za-z0-9_-]{8,64}$'); TYPES={'session_start','match_start','match_end'}
fails=[]
def check(name,ok,info=''):
    print(('PASS ' if ok else 'FAIL ')+name+(f'  [{info}]' if info and not ok else '')); ok or fails.append(name)

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*a): pass
srv=ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Quiet,directory=str(GAME)))
threading.Thread(target=srv.serve_forever,daemon=True).start()
BASE=f'http://127.0.0.1:{srv.server_address[1]}'

def watch(pg,tag):
    errs=[]
    pg.on('pageerror',lambda e: errs.append(f'{tag} pageerror: {e}'))
    pg.on('console',lambda m: errs.append(f'{tag} console: {m.text}') if m.type=='error' else None)
    return errs
def play_and_end(pg,btn):
    pg.click(btn); pg.wait_for_timeout(300); pg.evaluate('SKY.view.speed=6'); pg.wait_for_timeout(2200)
    pg.evaluate('SKY.endMatch()'); pg.wait_for_selector('#results:not([hidden])',timeout=5000); pg.wait_for_timeout(400)
def text(pg,sel): return pg.eval_on_selector(sel,'e=>e.innerText')
def visible(pg,sel): return pg.eval_on_selector(sel,'e=>!e.hidden&&e.offsetParent!==null')

with sync_playwright() as pw:
    b=pw.chromium.launch()
    SEEN="try{localStorage.setItem('skyclutch.story','1')}catch(e){}"  # the first-launch storybook is covered by tests/phase2.py

    # 1) guest, backend down: every /api/* aborts
    ctx=b.new_context(viewport={'width':1280,'height':800}); ctx.add_init_script(SEEN); pg=ctx.new_page(); errs=watch(pg,'down'); api_hits=[]
    def abort(route): api_hits.append(route.request.url); route.abort()
    pg.route('**/api/**',abort)
    pg.goto(BASE+'/index.html'); pg.wait_for_timeout(1200)
    check('down: shows Guest',text(pg,'#pName')=='Guest')
    check('down: no sign-in link',not visible(pg,'#lnkSign'))
    check('down: eyebrow shows shared VERSION',pg.eval_on_selector('#mVer','e=>e.textContent')=='v'+pg.evaluate('SkyShared.VERSION'))
    pg.click('#btnBoard'); pg.wait_for_timeout(200)
    check('down: leaderboard says it needs a connection',text(pg,'#boardMsg')=='Leaderboards need a connection.')
    play_and_end(pg,'#btnDaily')
    g=pg.evaluate('({seed:SKY.view.g.seed,mode:SKY.view.g.mode,date:SKY.view.g.date,d:SKY.daily()})')
    check('down: daily button starts the daily seed',g['seed']==g['d']['seed'] and g['mode']=='daily' and g['date']==g['d']['date'],g)
    rp=text(pg,'#rProg')
    check('down: results show score and XP',('Score' in rp) and ('XP' in rp),rp)
    check('down: no sign-in prompt on results',not visible(pg,'#rSign'))
    rec=pg.evaluate("JSON.parse(localStorage.getItem('skyclutch.daily'))")
    check('down: local daily record kept',rec and rec['date']==g['d']['date'] and rec['attempts']==1,rec)
    car=pg.evaluate("JSON.parse(localStorage.getItem('skyclutch.career'))")
    check('down: guest career gains xp/matches/dailyDays, keeps played',car['xp']>0 and car['matches']==1 and car['dailyDays']==[g['d']['date']] and car['played']==1,car)
    check('down: only the one /api/me probe was attempted',len(api_hits)==1 and api_hits[0].endswith('/api/me'),api_hits)
    # Chromium itself logs "Failed to load resource" for the aborted probe; page JS can't suppress that, so it is excluded.
    js_errs=[e for e in errs if 'Failed to load resource' not in e]
    check('down: no console/page errors from the page',not js_errs,js_errs)
    ctx.close()

    # 2) signed in (mock): attempt flow, daily submit, replay not counted, callsign selects, event queue semantics
    ctx=b.new_context(viewport={'width':1280,'height':800}); ctx.add_init_script(SEEN); pg=ctx.new_page(); errs=watch(pg,'signed')
    posts={'match':[],'start':[],'events':[],'beacons':[],'profile':[]}; st={'counted':True,'start_fail':False,'hold':False,'held':[],'ev_status':None,'n':0}
    CS='Pilot-0a1b2c3d4e'
    # Shapes follow server/api.mjs: equipped has the hat slot, stats carry the streak, cosmetics include the rule-free defaults.
    me={'signedIn':True,'callsign':CS,'xp':120,'level':2,'cosmetics':['nest_classic','nest_moss','trail_none','hat_none'],
        'equipped':{'nest':'nest_moss','trail':'trail_none','hat':'hat_none'},'stats':{'matches':3,'wins':0,'dailyDays':0,'streak':0},
        'daily':{'date':'2000-01-01','played':False,'score':None,'rank':None},'email':'alice@example.test'}  # extra field must never render
    def mock(route):
        req=route.request; path=req.url.split('?')[0][len(BASE):]; body=json.loads(req.post_data) if req.post_data else None
        if path=='/api/me': out=me
        elif path=='/api/events':
            if req.resource_type in ('ping','beacon'): posts['beacons'].append(body); return route.fulfill(status=200,content_type='application/json',body='{"accepted":0,"duplicates":0}')
            posts['events'].append(body)
            if st['hold']: st['hold']=False; st['held'].append((route,len(body))); return
            if st['ev_status']: s_=st['ev_status']; st['ev_status']=None; return route.fulfill(status=s_,content_type='application/json',body='{"error":"quota"}')
            out={'accepted':len(body),'duplicates':0}
        elif path=='/api/match/start':
            posts['start'].append(body)
            if st['start_fail']: return route.abort()
            st['n']+=1; out={'attemptId':f'attempt_{st["n"]:04d}'}
        elif path=='/api/match':
            posts['match'].append(body); sc={1:100,2:60,3:35,4:15}.get(body.get('placement'),0)+15*body.get('eggs',0)+10*body.get('kills',0)
            un=['trail_sky'] if st['counted'] else []
            out={'xpGained':42,'xp':162,'level':2,'unlocked':un,'cosmetics':me['cosmetics']+['trail_sky'],'streak':1,'counted':st['counted'],'rank':3,'score':sc}; st['counted']=False
        elif path=='/api/profile':
            posts['profile'].append(body)
            if body.get('callsign')=='Swift Falcon': return route.fulfill(status=409,content_type='application/json',body='{"error":"callsign_taken"}')
            out=dict(me,**({'callsign':body['callsign']} if 'callsign' in body else {}),**({'equipped':body['equipped']} if 'equipped' in body else {}))
        elif path=='/api/leaderboard':
            daily='board=daily' in req.url
            out={'board':'daily' if daily else 'all','rows':[{'rank':i+1,'callsign':f'Brave Otter {i+2}','level':3,('score' if daily else 'xp'):300-i*10} for i in range(5)],
                 'me':{'rank':9,'callsign':CS,'level':2,('score' if daily else 'xp'):120}}
        else: return route.fulfill(status=404,content_type='application/json',body='{"error":"not_found"}')
        route.fulfill(status=200,content_type='application/json',body=json.dumps(out))
    pg.route('**/api/**',mock)
    pg.goto(BASE+'/index.html'); pg.wait_for_timeout(1200)
    check('signed: shows callsign',text(pg,'#pName')==CS)
    check('signed: no @ anywhere on the menu','@' not in pg.evaluate('document.body.innerText'))
    check('signed: sign-out link shown',visible(pg,'#lnkSign') and text(pg,'#lnkSign')=='Sign out' and pg.get_attribute('#lnkSign','href')=='/signout-with-chatgpt')
    check('signed: daily wording',"Only the first daily run you start each day counts." in text(pg,'#dailyLine'),text(pg,'#dailyLine'))
    pg.click('#btnProfile'); pg.wait_for_timeout(100)
    check('signed: equipped nest marked, locked items show rule',pg.get_attribute('#cos-nest_moss','aria-pressed')=='true' and pg.is_disabled('#cos-nest_gold') and '5 wins' in text(pg,'#cos-nest_gold'))
    n_adj,n_noun=pg.evaluate('[SkyShared.CALL_ADJ.length,SkyShared.CALL_NOUN.length]')
    cnt=pg.evaluate("['pAdj','pNoun','pNum'].map(i=>document.getElementById(i).options.length)")
    check('signed: callsign is selects from the shared word lists (no text field)',cnt==[n_adj+1,n_noun+1,99] and pg.evaluate("!document.querySelector('#pForm input')"),cnt)
    pg.click('#pForm button'); pg.wait_for_timeout(100)
    check('signed: incomplete callsign not sent',not posts['profile'] and text(pg,'#pMsg')!='')
    pg.select_option('#pAdj','Swift'); pg.select_option('#pNoun','Falcon'); pg.click('#pForm button'); pg.wait_for_timeout(300)
    check('signed: 409 suggests adding a number',text(pg,'#pMsg')=='That callsign is taken. Try adding a number.',text(pg,'#pMsg'))
    pg.select_option('#pNum','7'); pg.click('#pForm button'); pg.wait_for_timeout(300)
    check('signed: callsign saved with number',posts['profile'][-1:]==[{'callsign':'Swift Falcon 7'}] and text(pg,'#pName')=='Swift Falcon 7' and pg.evaluate("SkyShared.validCallsign('Swift Falcon 7')"),posts['profile'])
    me['callsign']=CS
    pg.click('#btnBoard'); pg.wait_for_timeout(300)
    check('signed: daily leaderboard rows + own row',pg.eval_on_selector_all('#boardList li','l=>l.length')==6 and CS in text(pg,'#boardList li.me'))
    pg.click('#tabAll'); pg.wait_for_timeout(300)
    check('signed: all-time tab',pg.get_attribute('#tabAll','aria-pressed')=='true' and 'XP' in text(pg,'#boardList'))
    pg.set_viewport_size({'width':390,'height':844}); pg.wait_for_timeout(200)
    ov=pg.evaluate('({sw:document.documentElement.scrollWidth,cw:document.documentElement.clientWidth})')
    check('signed: menu with panels open fits phone width',ov['sw']==ov['cw'],ov)
    pg.set_viewport_size({'width':1280,'height':800})
    play_and_end(pg,'#btnDaily'); pg.wait_for_timeout(400)
    d=pg.evaluate('SKY.daily()'); sb=posts['start'][0] if posts['start'] else {}
    check('signed: /api/match/start sent at match start',len(posts['start'])==1 and sb.get('mode')=='daily' and sb.get('date')==d['date'] and sb.get('seed')==d['seed'] and sb.get('hero') in ('guardian','ranger','striker','mender'),posts['start'])
    check('signed: one /api/match post',len(posts['match'])==1,posts['match'])
    mb=posts['match'][0] if posts['match'] else {}
    v=pg.evaluate('b=>SkyShared.validateMatch(b)',mb)
    check('signed: match body passes SkyShared.validateMatch',v['ok'],v)
    check('signed: match body is the daily and carries the attemptId',mb.get('attemptId')=='attempt_0001' and mb.get('mode')=='daily' and mb.get('date')==d['date'] and mb.get('seed')==d['seed'] and mb.get('hero')==sb.get('hero') and mb.get('version')==pg.evaluate('SkyShared.VERSION'),mb)
    rp=text(pg,'#rProg')
    check('signed: results show score, server XP, rank, unlock',('Score' in rp) and ('+42 XP' in rp) and ('#3' in rp) and ('Sky trail' in rp),rp)
    check('signed: no sign-in prompt',not visible(pg,'#rSign'))
    pg.click('#rAgain'); pg.wait_for_timeout(300); pg.evaluate('SKY.view.speed=6'); pg.wait_for_timeout(2200)
    pg.evaluate('SKY.endMatch()'); pg.wait_for_selector('#results:not([hidden])',timeout=5000); pg.wait_for_timeout(500)
    check('signed: replay says it does not count',"Only the first daily run you start each day counts." in text(pg,'#rDaily'),text(pg,'#rDaily'))
    check('signed: replay used a fresh attempt',len(posts['match'])==2 and posts['match'][1].get('attemptId')=='attempt_0002')
    st['start_fail']=True
    pg.click('#rAgain'); pg.wait_for_timeout(300); pg.evaluate('SKY.view.speed=6'); pg.wait_for_timeout(2200)
    check('signed: match still plays when /api/match/start fails',pg.evaluate("SKY.view.mode==='playing'&&SKY.view.g.t>5"))
    pg.evaluate('SKY.endMatch()'); pg.wait_for_selector('#results:not([hidden])',timeout=5000); pg.wait_for_timeout(500)
    check('signed: no attempt -> says not on the leaderboard, no /api/match',text(pg,'#rDaily')=="Couldn't reach the server, so this run isn't on the leaderboard." and len(posts['match'])==2,text(pg,'#rDaily'))
    st['start_fail']=False
    check('signed: no @ on results',"@" not in pg.evaluate('document.body.innerText'))
    evs=[e for batch in posts['events'] for e in batch]
    check('events: batches of 1..50',posts['events'] and all(isinstance(x,list) and 1<=len(x)<=50 for x in posts['events']),[len(x) for x in posts['events']])
    check('events: valid event ids, session/anon ids, types, ts',evs and all(e['type'] in TYPES and ID.match(e.get('id','')) and ID.match(e['sessionId']) and ID.match(e['anonId']) and isinstance(e['ts'],int) for e in evs))
    check('events: event ids unique',len({e['id'] for e in evs})==len(evs))
    types=[e['type'] for e in evs]
    check('events: session_start, 3 match_start, 3 match_end',types.count('session_start')==1 and types.count('match_start')==3 and types.count('match_end')==3,types)
    me_end=[e for e in evs if e['type']=='match_end']
    check('events: match_end props',me_end and set(me_end[0]['props'])=={'mode','hero','placement','eggs','kills','duration'},me_end[:1])
    qlen=lambda: pg.evaluate("JSON.parse(localStorage.getItem('skyclutch.events')||'[]').length")
    qids=lambda: pg.evaluate("JSON.parse(localStorage.getItem('skyclutch.events')||'[]').map(e=>e.id)")
    push=lambda i: pg.evaluate("id=>{const q=JSON.parse(localStorage.getItem('skyclutch.events')||'[]');q.push({id,type:'match_start',ts:Date.now(),sessionId:'tab2session',anonId:'tab2anonid',props:{}});localStorage.setItem('skyclutch.events',JSON.stringify(q));}",i)
    check('events: queue drained',qlen()==0)
    # a 2xx removes only the acknowledged ids; an event another tab adds mid-flight survives and is sent next
    push('tabA_event_1'); st['hold']=True; pg.evaluate('()=>{SKY.flushEvents();}')
    for _ in range(50):
        if st['held']: break
        pg.wait_for_timeout(50)
    push('tabB_event_1')
    route_,nb=st['held'].pop(); route_.fulfill(status=200,content_type='application/json',body=json.dumps({'accepted':nb,'duplicates':0})); pg.wait_for_timeout(500)
    sent=[e['id'] for batch in posts['events'] for e in batch]
    check('events: only acknowledged ids removed, mid-flight event kept and sent',sent.count('tabA_event_1')==1 and sent.count('tabB_event_1')==1 and qlen()==0,(sent[-3:],qids()))
    # beacon on hide sends but deletes nothing
    push('tabC_event_1')
    pg.evaluate("Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>'hidden'});document.dispatchEvent(new Event('visibilitychange'));Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>'visible'})")
    pg.wait_for_timeout(400)
    check('events: beacon deletes nothing',qids()==['tabC_event_1'],qids())
    check('events: beacon sent the queued event',any(e.get('id')=='tabC_event_1' for bb in posts['beacons'] for e in (bb or [])),len(posts['beacons']))
    # 429 drops that batch so the queue can't get stuck
    st['ev_status']=429; pg.evaluate('SKY.flushEvents()'); pg.wait_for_timeout(200)
    check('events: 429 drops the batch',qlen()==0,qids())
    push('tabD_event_1'); st['ev_status']=400; pg.evaluate('SKY.flushEvents()'); pg.wait_for_timeout(200)
    check('events: 400 drops the batch',qlen()==0,qids())
    # The mocked 409 and the aborted /api/match/start make Chromium log "Failed to load resource" (browser network log, not page JS).
    js_errs=[e for e in errs if 'Failed to load resource' not in e]
    check('signed: no console/page errors',not js_errs,js_errs)
    ctx.close()

    # 3) guest with a reachable backend: local progression + sign-in prompt, no match post
    ctx=b.new_context(viewport={'width':1280,'height':800}); ctx.add_init_script(SEEN); pg=ctx.new_page(); errs=watch(pg,'guest'); gp=[]
    def gmock(route):
        path=route.request.url.split('?')[0][len(BASE):]
        if path=='/api/match': gp.append(1)
        out={'signedIn':False} if path=='/api/me' else {'accepted':len(json.loads(route.request.post_data))} if path=='/api/events' else {'board':'all','rows':[],'me':None}
        route.fulfill(status=200,content_type='application/json',body=json.dumps(out))
    pg.route('**/api/**',gmock)
    pg.goto(BASE+'/index.html'); pg.wait_for_timeout(1000)
    check('guest-up: fonts injected over http',pg.evaluate("!!document.querySelector('link[rel=stylesheet][href*=\"fonts.googleapis.com\"]')"))
    check('guest-up: Guest + sign-in link',text(pg,'#pName')=='Guest' and visible(pg,'#lnkSign') and pg.get_attribute('#lnkSign','href')=='/signin-with-chatgpt')
    play_and_end(pg,'#btnPlay')
    check('guest-up: results invite sign-in',visible(pg,'#rSign') and text(pg,'#rSign')=="Sign in to join today's leaderboard" and pg.get_attribute('#rSign','href')=='/signin-with-chatgpt')
    check('guest-up: no /api/match from a guest',not gp)
    check('guest-up: no console/page errors',not errs,errs)
    ctx.close()

    # 4) file://: zero network requests (fonts are only injected over http); queue still fills (capped)
    ctx=b.new_context(viewport={'width':1280,'height':800}); ctx.add_init_script(SEEN); pg=ctx.new_page(); errs=watch(pg,'file'); out=[]
    pg.on('request',lambda r: out.append(r.url) if not r.url.startswith('file:') else None)
    pg.goto((GAME/'index.html').as_uri()); pg.wait_for_timeout(1000)
    play_and_end(pg,'#btnDaily')
    pg.evaluate("Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>'hidden'});document.dispatchEvent(new Event('visibilitychange'))")
    pg.click('#rMenu'); pg.click('#btnBoard'); pg.wait_for_timeout(500)
    q=pg.evaluate("JSON.parse(localStorage.getItem('skyclutch.events')||'[]').map(e=>e.type)")
    check('file: zero network requests',not out,out)
    check('file: no font links injected',pg.evaluate("!document.querySelector('link[href*=\"fonts.g\"]')"))
    check('file: event queue filled',q[:1]==['session_start'] and 'match_end' in q,q)
    pg.evaluate("()=>{const q=[];for(let i=0;i<600;i++)q.push({type:'match_start',ts:Date.now(),sessionId:'abcdefgh',anonId:'abcdefgh',props:{}});localStorage.setItem('skyclutch.events',JSON.stringify(q));}")
    pg.click('#rMenu') if visible(pg,'#rMenu') else None
    pg.click('#btnPlay'); pg.wait_for_timeout(200)
    check('file: queue capped at 500',pg.evaluate("JSON.parse(localStorage.getItem('skyclutch.events')).length")==500)
    check('file: no sign-in link, offline leaderboard text',not visible(pg,'#lnkSign') and text(pg,'#boardMsg')=='Leaderboards need a connection.')
    check('file: no console/page errors',not errs,errs)
    ctx.close()
    b.close()
srv.shutdown()
print('client_net', 'OK' if not fails else f'FAILED {len(fails)}: {fails}')
sys.exit(1 if fails else 0)
