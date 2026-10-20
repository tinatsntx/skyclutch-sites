"""Phase 4 checks: reasons to come back (daily quests, streak flame, hats, next-unlock teaser, share card). Run: python tests/phase4.py
Guest play runs on file:// (zero network); the signed-in part serves game/ over http and mocks /api/* like tests/client_net.py.
Saves screenshots as tests/out/phase4_*.png (desktop and phone), including close-ups of every hat on every bird."""
import json, re, sys, threading, functools
from datetime import date, timedelta
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]; GAME=ROOT/'game'
URL=(GAME/'index.html').as_uri(); OUT=ROOT/'tests'/'out'; OUT.mkdir(exist_ok=True)
EGG='\U0001F95A'; FIRE='\U0001F525'
fails=[]
def check(name,ok,info=''):
    print(('PASS ' if ok else 'FAIL ')+name+(f'  [{info}]' if info and not ok else '')); ok or fails.append(name)
def watch(pg,tag,errs,reqs=None):
    pg.on('pageerror',lambda e: errs.append(f'{tag} pageerror: {e}'))
    pg.on('console',lambda m: errs.append(f'{tag} console: {m.text}') if m.type=='error' else None)
    if reqs is not None: pg.on('request',lambda r: reqs.append(r.url) if not r.url.startswith(('file:','data:','blob:')) else None)
def shot(pg,name,**kw): pg.screenshot(path=str(OUT/f'phase4_{name}.png'),**kw)
def text(pg,sel): return pg.eval_on_selector(sel,'e=>e.innerText')
def visible(pg,sel): return pg.eval_on_selector(sel,'e=>!e.hidden&&e.offsetParent!==null&&e.getBoundingClientRect().height>0')
def noscroll(pg): return pg.evaluate('document.documentElement.scrollWidth<=document.documentElement.clientWidth')
def box(pg,sel): return pg.eval_on_selector(sel,'e=>{const r=e.getBoundingClientRect();return{x:r.left,y:r.top,w:r.width,h:r.height,vw:innerWidth,vh:innerHeight}}')
def results(pg): pg.wait_for_selector('#results:not([hidden])',timeout=6000)
def career(pg,c): pg.evaluate(f"localStorage.setItem('skyclutch.career',JSON.stringify({json.dumps(c)}))"); pg.reload(); pg.wait_for_timeout(700)
def until(pg,js,ms=4000):
    for _ in range(ms//100):
        if pg.evaluate(js): return True
        pg.wait_for_timeout(100)
    return False
# End the match as you like it: win (your nest keeps the most eggs) or lose, with your own numbers for the quests.
FINISH="""o=>{const g=SKY.view.g,me=g.players[g.humanId];me.banked=o.eggs;me.kills=o.kills;me.steals=o.steals;me.towerDmg=o.towerDmg;if(o.t)g.t=o.t;
  for(const t of g.teams)t.nest.eggs=o.win?(t.id===me.team?4:0):(t.id===me.team?0:4);SKY.endMatch();}"""
def finish(pg,win,eggs=0,kills=0,steals=0,towerDmg=0,t=0): pg.evaluate(FINISH,{'win':win,'eggs':eggs,'kills':kills,'steals':steals,'towerDmg':towerDmg,'t':t})
# Every hat on every bird, drawn by the real renderer (the same drawBird the portraits use), facing right or left.
GRID="""o=>{const H=SKY.hats().ids,cols=[null].concat(H),K=['guardian','ranger','striker','mender'],cw=o.cw,ch=o.ch,c=document.createElement('canvas');
  const d=devicePixelRatio||1,W=cw*cols.length,Hh=ch*K.length+30;c.id='hatgrid';c.width=W*d;c.height=Hh*d;c.style.cssText=`position:fixed;left:0;top:0;z-index:99;width:${W}px;height:${Hh}px`;document.body.appendChild(c);
  const x=c.getContext('2d');x.scale(d,d);x.fillStyle='#1d3254';x.fillRect(0,0,c.width,c.height);x.font='700 13px sans-serif';x.fillStyle='#f4efe4';x.textAlign='center';
  cols.forEach((h,i)=>x.fillText(h?h.slice(4):'no hat',cw*i+cw/2,20));
  K.forEach((k,j)=>cols.forEach((h,i)=>{x.fillStyle=(i+j)%2?'rgba(255,255,255,.04)':'rgba(0,0,0,.08)';x.fillRect(cw*i,30+ch*j,cw,ch);
    SKY.drawBird(c,{k,color:o.colors[(i+j)%4],x:cw*i+cw/2,y:30+ch*j+ch*0.68,r:o.r,time:1+i*0.3,aim:o.aim,gear:true,id:j,hat:h});}));
  return [W,Hh];}"""
COLORS=['#4cc9f0','#ef476f','#06d6a0','#ff9e00']
# Line the flock up next to you for an in-game photo, each with a chosen hat.
LINEUP="""o=>{const g=SKY.view.g,me=g.players[g.humanId],S=g.S;let k=0;
  const ok=(x,y)=>{const i=Math.floor(y)*S+Math.floor(x);return i>=0&&g.ground[i]&&!g.block[i];};
  for(const q of g.players){if(q===me){continue;}if(q.st!==0)continue;k++;let x=me.x+(k%4-1.5)*1.25,y=me.y+(k<4?-1.4:1.4);
    for(let r=0;r<8&&!ok(x,y);r++){x+=0.3;}q.x=Math.floor(x)+0.5;q.y=Math.floor(y)+0.5;q.ai.path=null;q.ai.goal=null;q.ai.think=9;q.vx=0;q.vy=0;}
  SKY.view.hats=g.players.map((p,i)=>o.hats[i%o.hats.length]);return SKY.view.hats;}"""

srv=None
with sync_playwright() as pw:
    b=pw.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
    errs=[]; reqs=[]
    pg=b.new_page(viewport={'width':1280,'height':800},device_scale_factor=2); watch(pg,'desk',errs,reqs)  # 2x for crisp close-ups
    pg.add_init_script("localStorage.setItem('skyclutch.story','1')")
    pg.goto(URL); pg.wait_for_timeout(1000)
    today=pg.evaluate('SkyShared.utcDate()'); d0=date.fromisoformat(today)
    day=lambda n:(d0-timedelta(days=n)).isoformat()

    # ---------- the menu: today's quests and the streak flame ----------
    q=pg.evaluate('SKY.quests()'); want=pg.evaluate('d=>SkyShared.questsFor(d).map(x=>x.text)',today)
    check('menu: today strip shows the three shared quests for today',visible(pg,'#today') and [x['text'] for x in q['list']]==want and pg.eval_on_selector_all('#qList li','l=>l.map(e=>e.querySelector(".qt").textContent)')==want,(want,q))
    check('menu: progress starts at 0/3',text(pg,'#qCount')=='0/3' and pg.is_hidden('#qPerfect'))
    check('menu: a new player has no streak yet',pg.evaluate('SKY.streak()')==0 and 'No streak yet' in text(pg,'#tStreak') and 'cold' in pg.get_attribute('#tStreak','class'))
    check('menu: counting quests show a progress bar',all(pg.eval_on_selector_all('#qList li',"l=>l.map(e=>!!e.querySelector('.qb')===['bank3','pop4','tower','survive'].includes(e.id.slice(6)))")))
    pg.click('#qToggle'); pg.wait_for_timeout(150)
    check('menu: the quest strip folds and unfolds',pg.is_hidden('#qList') and pg.get_attribute('#qToggle','aria-expanded')=='false')
    pg.click('#qToggle'); pg.wait_for_timeout(150)
    check('menu: unfolded again',pg.is_visible('#qList') and pg.get_attribute('#qToggle','aria-expanded')=='true')

    # guest streak: the daily on the last two days, not yet today
    career(pg,{'played':2,'wins':2,'best':1,'xp':40,'matches':2,'dailyDays':[day(2),day(1)],'places':[3,3],'equipped':{'nest':'nest_classic','trail':'trail_none'}})
    check('streak: guests use streakFor(career.dailyDays, today)',pg.evaluate('SKY.streak()')==2==pg.evaluate('([d,t])=>SkyShared.streakFor(d,t)',[[day(2),day(1)],today]) and text(pg,'#tStreakN')=='2')
    check('streak: the menu nudges you to keep it',"keep your 2-day streak" in text(pg,'#tNote'),text(pg,'#tNote'))
    shot(pg,'menu_desktop')

    # ---------- hats: old saves, the Profile picker, locks ----------
    pg.click('#btnProfile'); pg.wait_for_timeout(150)
    hats=pg.eval_on_selector_all('#cosHat .cz','l=>l.map(e=>({id:e.id,dis:e.disabled,on:e.getAttribute("aria-pressed"),t:e.innerText,icon:!!e.querySelector("canvas")}))')
    check('profile: a hat row with all seven hats',[h['id'] for h in hats]==['cos-hat_none','cos-hat_party','cos-hat_flower','cos-hat_beanie','cos-hat_pirate','cos-hat_viking','cos-hat_crown'],hats)
    check('profile: an old two-slot save wears no hat',hats[0]['on']=='true' and not hats[0]['dis'])
    check('profile: hats have little hat icons',all(h['icon'] for h in hats[1:]))
    check('profile: locked hats show their unlock rule and progress',hats[1]['dis'] and '3 matches (2/3)' in hats[1]['t'] and hats[4]['dis'] and '3 wins (2/3)' in hats[4]['t'] and 'reach Lv 3' in hats[3]['t'] and 'dailies on 2 days (2/2)' not in hats[2]['t'],[h['t'] for h in hats])
    check('profile: flower crown already unlocked by two daily days',not hats[2]['dis'],hats[2])
    pg.click('#cos-hat_flower'); pg.wait_for_timeout(200)
    eq=pg.evaluate("JSON.parse(localStorage.getItem('skyclutch.career')).equipped")
    check('profile: equipping a hat saves all three slots',eq=={'nest':'nest_classic','trail':'trail_none','hat':'hat_flower'},eq)
    check('profile: the hero picker portraits wear your hat',pg.evaluate('SKY.hats().portrait')=='hat_flower')
    pg.wait_for_timeout(200)
    shot(pg,'profile_hats_desktop',full_page=False)
    pg.eval_on_selector('#cosHat','e=>e.scrollIntoView({block:"center"})'); pg.wait_for_timeout(250)
    shot(pg,'profile_hats_picker_desktop')
    pg.eval_on_selector('#heroPick','e=>e.scrollIntoView({block:"center"})'); pg.wait_for_timeout(400)
    shot(pg,'portraits_hat_desktop')

    # ---------- the sim never notices hats ----------
    a=pg.evaluate("SKY.trace({seed:4242,frames:1500,human:true})")
    pg.evaluate("()=>{const c=JSON.parse(localStorage.getItem('skyclutch.career'));c.equipped.hat='hat_none';localStorage.setItem('skyclutch.career',JSON.stringify(c));}"); pg.reload(); pg.wait_for_timeout(600)
    bb=pg.evaluate("SKY.trace({seed:4242,frames:1500,human:true})")
    check('your hat and the bots\' hats never change the match',a['sig']==bb['sig'],(a['sig'][:80],bb['sig'][:80]))
    pg.evaluate('SKY.resume()')
    base=[pg.evaluate(f'SKY.simulate({{teams:4,seed:{s}}})') for s in (7919,15838)]
    for x in base: x.pop('ms',None); x.pop('msPerStep',None)
    check('no-human sims are unchanged (guardian 23.3 etc. live in tests/stress.py)',base[0]['invalid']==0 and base[0]['winner'] is not None)
    pg.evaluate("()=>{const c=JSON.parse(localStorage.getItem('skyclutch.career'));c.equipped.hat='hat_flower';localStorage.setItem('skyclutch.career',JSON.stringify(c));}"); pg.reload(); pg.wait_for_timeout(600)

    # ---------- a quick match: your hat, bots in random hats ----------
    pg.click('#btnPlay'); pg.wait_for_timeout(700)
    w=pg.evaluate('SKY.hats()')
    check('match: you wear your equipped hat',w['worn'][0]=='hat_flower',w)
    check('match: bots get random hats (most of them)',len(w['worn'])==8 and sum(1 for h in w['worn'][1:] if h)>=3 and all(h is None or h in w['ids'] for h in w['worn']),w)
    pg.evaluate(LINEUP,{'hats':['hat_flower','hat_party','hat_beanie','hat_pirate','hat_viking','hat_crown','hat_party','hat_beanie']}); pg.wait_for_timeout(500)
    me=pg.evaluate("()=>{const g=SKY.view.g,p=g.players[g.humanId],v=SKY.view;return{x:(p.x-v.cam.x)*v.U/v.dpr+innerWidth/2,y:(p.y-v.cam.y)*v.U/v.dpr+innerHeight/2,U:v.U/v.dpr}}")
    cw,ch=me['U']*10,me['U']*7
    shot(pg,'hats_ingame_desktop',clip={'x':max(0,me['x']-cw/2),'y':max(0,me['y']-ch/2),'width':cw,'height':ch})
    # quests: first match, partway (bank 2 of 3 eggs, 2 pops, lose)
    finish(pg,False,eggs=2,kills=2,steals=0,towerDmg=60); results(pg); pg.wait_for_timeout(700)
    q=pg.evaluate('SKY.quests()'); ids=[x['id'] for x in q['list']]
    exp_best={'bank3':2,'pop4':2,'tower':60}
    check('quests: progress is kept for today on this device',q['date']==today and all(q['best'].get(k)==v for k,v in exp_best.items() if k in ids),q)
    check('results: today\'s quests are listed after every match',visible(pg,'#rQuest') and pg.eval_on_selector_all('#rQList li','l=>l.length')==3)
    check('results: the share card is daily-only',pg.is_hidden('#rShare'))
    # teaser: 3 matches now -> party hat unlocked; next is one more win for the pirate hat
    check('results: the party hat unlocks after 3 matches, with a Wear it button',visible(pg,'#rWear') and 'Party hat' in text(pg,'#rWear') and 'Party hat' in text(pg,'#rUnl'),(text(pg,'#rUnl'),))
    nx=text(pg,'#rNext')
    check('results: next-unlock teaser',nx=='Next: 1 more win for the Pirate hat' and pg.evaluate("document.querySelector('#rNext canvas')!==null"),nx)
    shot(pg,'results_teaser_desktop')
    pg.click('#rWear'); pg.wait_for_timeout(200)
    eq=pg.evaluate("JSON.parse(localStorage.getItem('skyclutch.career')).equipped")
    check('results: Wear it equips the new hat',eq['hat']=='hat_party' and 'Wearing' in text(pg,'#rWear') and pg.is_disabled('#rWear'),eq)
    pg.click('#rMenu'); pg.wait_for_timeout(400)
    n_done=len(pg.evaluate('SKY.quests()')['done'])
    check('menu: quest list and count follow the progress',text(pg,'#qCount')==f'{n_done}/3' and pg.eval_on_selector_all('#qList li.done','l=>l.length')==n_done)

    # ---------- the daily: finish every quest, grow the streak, share ----------
    hero_q=[k for k in ids if k in ('puffin','owl','swift','dove')]
    hero={'puffin':'guardian','owl':'ranger','swift':'striker','dove':'mender'}.get(hero_q[0] if hero_q else '', 'ranger')
    pg.click(f'#hero-{hero}'); pg.click('#btnDaily'); pg.wait_for_timeout(700)
    check('daily: you wear the hat you just won',pg.evaluate('SKY.hats().worn[0]')=='hat_party')
    shot(pg,'match_party_hat_desktop')
    finish(pg,True,eggs=3,kills=4,steals=1,towerDmg=160,t=125); results(pg); pg.wait_for_timeout(250)
    q=pg.evaluate('SKY.quests()')
    check('quests: a perfect day after the daily',sorted(q['done'])==sorted(ids),q)
    check('results: newly finished quests pop',pg.eval_on_selector_all('#rQList li.new','l=>l.length')==3-n_done and pg.eval_on_selector_all('#rQList li.done','l=>l.length')==3)
    check('results: Perfect day badge',visible(pg,'#rPerfect'))
    check('results: confetti celebrates',until(pg,'SKY.confetti()>40',2500),pg.evaluate('SKY.confetti()'))
    pg.wait_for_timeout(200); shot(pg,'results_quests_confetti_desktop')
    check('results: the streak grew to 3 and says so',visible(pg,'#rStreak') and '3-day streak' in text(pg,'#rStreak') and pg.evaluate('SKY.streak()')==3,text(pg,'#rStreak'))
    share=pg.evaluate('SKY.share()'); sc=int(pg.eval_on_selector('#rScore','e=>e.textContent'))
    check('share: the exact spoiler-free line',share==f'Skyclutch Daily {today} · #1 · {sc} pts · {EGG*3} · {FIRE}3',share)
    check('share: no callsign, email, link or hero name',not re.search(r'@|http|www\.|Guest|Pilot|Ranger|Guardian|Striker|Mender|Owl|Puffin|Swift|Dove',share,re.I),share)
    check('share: shown on daily results',visible(pg,'#rShare') and text(pg,'#rShareTxt')==share)
    pg.click('#rCopy'); pg.wait_for_timeout(300)
    check('share: Copy result works without network (clipboard or fallback)',text(pg,'#rCopyT')=='Copied!',text(pg,'#rCopyT'))
    pg.wait_for_timeout(1300); shot(pg,'results_streak_share_desktop')
    pg.eval_on_selector('#rQuest','e=>e.scrollIntoView({block:"center"})'); pg.wait_for_timeout(200)
    shot(pg,'results_perfect_desktop')
    pg.click('#rMenu'); pg.wait_for_timeout(500)
    check('menu: 3/3 with the Perfect day badge',text(pg,'#qCount')=='3/3' and visible(pg,'#qPerfect') and pg.eval_on_selector_all('#qDots i.on','l=>l.length')==3)
    check('menu: flame shows the new streak',text(pg,'#tStreakN')=='3' and 'Streak safe for today' in text(pg,'#tNote'),text(pg,'#tNote'))
    pg.eval_on_selector('#today','e=>e.scrollIntoView({block:"center"})'); pg.wait_for_timeout(300)
    shot(pg,'menu_perfect_desktop')
    # a second daily today: streak does not grow again, quests stay done, no new celebration
    pg.click('#btnDaily'); pg.wait_for_timeout(500); finish(pg,False); results(pg); pg.wait_for_timeout(900)
    check('replay: no streak celebration and no new quests',pg.is_hidden('#rStreak') and pg.eval_on_selector_all('#rQList li.new','l=>l.length')==0 and pg.evaluate('SKY.streak()')==3)
    check('replay share: no eggs is written as 0 eggs',pg.evaluate('SKY.share()').endswith(f'0 {EGG} · {FIRE}3'),pg.evaluate('SKY.share()'))
    # a new day: fresh quests, yesterday's progress doesn't carry over
    # (the clock moves on: quest state lives in memory for the session and is only re-read from storage on a date change)
    pg.evaluate("()=>{const d0=SkyShared.utcDate;window.__utc0=d0;SkyShared.utcDate=d=>d?d0(d):'2099-01-01';}")
    q=pg.evaluate('SKY.quests()')
    check('quests: a new date starts fresh',q['done']==[] and q['date']=='2099-01-01',q)
    pg.evaluate("()=>{SkyShared.utcDate=window.__utc0;}")

    # ---------- close-ups: every hat on every bird ----------
    for name,aim in (('right',0.45),('left',3.14159-0.45)):
        wh=pg.evaluate(GRID,{'cw':176,'ch':180,'r':44,'aim':aim,'colors':COLORS})
        shot(pg,f'hats_closeup_{name}',clip={'x':0,'y':0,'width':wh[0],'height':wh[1]})
        pg.evaluate("document.getElementById('hatgrid').remove()")
    pg.close()

    # ---------- phone ----------
    m=b.new_page(viewport={'width':390,'height':844},device_scale_factor=2,is_mobile=True,has_touch=True); watch(m,'mob',errs,reqs)
    m.add_init_script("localStorage.setItem('skyclutch.story','1')")
    m.goto(URL); m.wait_for_timeout(500)
    career(m,{'played':6,'wins':3,'best':1,'xp':400,'matches':6,'dailyDays':[day(3),day(2),day(1)],'places':[1,2,1,3,1,2],'equipped':{'nest':'nest_moss','trail':'trail_sky','hat':'hat_pirate'}})
    check('phone: the today strip starts folded to one line',m.is_visible('#today') and m.is_hidden('#qList') and m.get_attribute('#qToggle','aria-expanded')=='false')
    tb=box(m,'#today')
    check('phone: folded strip is compact',tb['h']<=70,tb)
    check('phone: no sideways scroll on the menu',noscroll(m))
    check('phone: quest toggle is a comfortable tap target',box(m,'#qToggle')['h']>=36,box(m,'#qToggle'))
    check('phone: streak 3 from yesterday',m.inner_text('#tStreakN')=='3')
    shot(m,'menu_mobile')
    m.tap('#qToggle'); m.wait_for_timeout(200)
    check('phone: tap unfolds the quests',m.is_visible('#qList') and noscroll(m))
    shot(m,'menu_mobile_quests_open')
    m.tap('#btnProfile'); m.wait_for_timeout(200); m.eval_on_selector('#cosHat','e=>e.scrollIntoView({block:"center"})'); m.wait_for_timeout(300)
    check('phone: hat picker fits without sideways scroll',noscroll(m) and m.is_visible('#cos-hat_pirate') and m.get_attribute('#cos-hat_pirate','aria-pressed')=='true')
    shot(m,'profile_hats_mobile')
    m.tap('#cos-hat_viking') if not m.is_disabled('#cos-hat_viking') else None
    m.eval_on_selector('#heroPick','e=>e.scrollIntoView({block:"center"})'); m.wait_for_timeout(400)
    shot(m,'portraits_hat_mobile')
    m.eval_on_selector('#btnDaily','e=>e.scrollIntoView({block:"center"})'); m.tap('#btnDaily'); m.wait_for_timeout(1300)
    pw_=m.evaluate('SKY.hats()')
    check('phone: your hat in the match',pw_['worn'][0] in ('hat_pirate','hat_viking'),pw_)
    m.evaluate(LINEUP,{'hats':[pw_['worn'][0],'hat_crown','hat_flower','hat_party','hat_beanie','hat_viking','hat_pirate','hat_crown']}); m.wait_for_timeout(500)
    shot(m,'hats_ingame_mobile')
    finish(m,True,eggs=2,kills=1,steals=0,towerDmg=20); results(m); m.wait_for_timeout(1500)
    check('phone: results with streak 4 and share, no sideways scroll',m.is_visible('#rStreak') and '4-day streak' in m.inner_text('#rStreak') and m.is_visible('#rShare') and noscroll(m))
    check('phone: share line',m.evaluate('SKY.share()').endswith(f'{EGG*2} · {FIRE}4'),m.evaluate('SKY.share()'))
    shot(m,'results_mobile')
    m.eval_on_selector('#rShare','e=>e.scrollIntoView({block:"center"})'); m.wait_for_timeout(300)
    m.tap('#rCopy'); m.wait_for_timeout(300)
    check('phone: Copy result answers the tap',m.inner_text('#rCopyT')=='Copied!',m.inner_text('#rCopyT'))
    shot(m,'results_share_mobile')
    m.close()
    check('file:// makes zero network requests',not reqs,reqs[:5])

    # ---------- signed in (http + mocked API): server streak, hat equip, share ----------
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self,*a): pass
    srv=ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Quiet,directory=str(GAME)))
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    BASE=f'http://127.0.0.1:{srv.server_address[1]}'
    CS='Brave Otter 7'
    me={'signedIn':True,'callsign':CS,'xp':260,'level':3,'cosmetics':['nest_classic','trail_none','hat_none','nest_moss','trail_sky','trail_coral','hat_party','hat_beanie'],
        'equipped':{'nest':'nest_moss','trail':'trail_sky'},'stats':{'matches':5,'wins':1,'dailyDays':4,'streak':4},
        'daily':{'date':today,'played':False,'score':None,'rank':None}}
    posts={'profile':[],'match':[]}
    def mock(route):
        req=route.request; path=req.url.split('?')[0][len(BASE):]; body=json.loads(req.post_data) if req.post_data else None
        if path=='/api/me': out=me
        elif path=='/api/events': out={'accepted':len(body),'duplicates':0}
        elif path=='/api/match/start': out={'attemptId':'attempt_0001'}
        elif path=='/api/match':
            posts['match'].append(body); sc={1:100,2:60,3:35,4:15}.get(body.get('placement'),0)+15*body.get('eggs',0)+10*body.get('kills',0)
            out={'xpGained':60,'xp':320,'level':3,'unlocked':['hat_pirate'],'cosmetics':me['cosmetics']+['hat_pirate'],'streak':5,'counted':True,'rank':2,'score':sc}
        elif path=='/api/profile':
            posts['profile'].append(body); out=dict(me,**({'equipped':body['equipped']} if 'equipped' in body else {}))
        elif path=='/api/leaderboard': out={'board':'daily','rows':[],'me':None}
        else: return route.fulfill(status=404,content_type='application/json',body='{"error":"not_found"}')
        route.fulfill(status=200,content_type='application/json',body=json.dumps(out))
    ctx=b.new_context(viewport={'width':1280,'height':800}); ctx.add_init_script("try{localStorage.setItem('skyclutch.story','1')}catch(e){}")
    ctx.grant_permissions(['clipboard-read','clipboard-write'],origin=BASE)
    s=ctx.new_page(); serrs=[]; watch(s,'signed',serrs); s.route('**/api/**',mock)
    s.goto(BASE+'/index.html'); s.wait_for_timeout(1200)
    check('signed: the menu flame shows the server streak',s.evaluate('SKY.streak()')==4 and s.inner_text('#tStreakN')=='4')
    s.click('#btnProfile'); s.wait_for_timeout(150)
    check('signed: an old two-slot equip from the server reads as no hat',s.get_attribute('#cos-hat_none','aria-pressed')=='true' and not s.is_disabled('#cos-hat_beanie') and s.is_disabled('#cos-hat_pirate'))
    s.click('#cos-hat_beanie'); s.wait_for_timeout(300)
    check('signed: equipping a hat posts all three slots',posts['profile'][-1:]==[{'equipped':{'nest':'nest_moss','trail':'trail_sky','hat':'hat_beanie'}}],posts['profile'])
    check('signed: the hat is worn after the save',s.get_attribute('#cos-hat_beanie','aria-pressed')=='true' and s.evaluate('SKY.hats().portrait')=='hat_beanie')
    s.click('#btnDaily'); s.wait_for_timeout(900)
    check('signed: your hat in the daily',s.evaluate('SKY.hats().worn[0]')=='hat_beanie')
    finish(s,True,eggs=3,kills=2,steals=0,towerDmg=40,t=30); results(s); s.wait_for_timeout(1500)
    check('signed: match body unchanged by quests (no extra fields)',posts['match'] and set(posts['match'][0])=={'mode','seed','hero','placement','eggs','kills','duration','version','date','attemptId'},posts['match'][:1])
    check('signed: results celebrate the server streak 4 -> 5','5-day streak' in s.inner_text('#rStreak'),s.inner_text('#rStreak') if s.is_visible('#rStreak') else 'hidden')
    check('signed: the new pirate hat can be worn from results',s.is_visible('#rWear') and 'Pirate hat' in s.inner_text('#rWear'))
    share=s.evaluate('SKY.share()')
    check('signed: share line has streak 5 and no callsign',share.endswith(f'{EGG*3} · {FIRE}5') and CS not in share and 'Otter' not in share and '@' not in share,share)
    s.click('#rCopy'); s.wait_for_timeout(300)
    clip=s.evaluate('navigator.clipboard.readText()')
    check('signed: Copy result puts exactly the share line on the clipboard',clip==share and s.inner_text('#rCopyT')=='Copied!',clip)
    check('signed: no @ anywhere',"@" not in s.evaluate('document.body.innerText'))
    s.click('#rWear'); s.wait_for_timeout(300)
    check('signed: Wear it posts the pirate hat',posts['profile'][-1]['equipped']['hat']=='hat_pirate',posts['profile'][-1:])
    nx=s.inner_text('#rNext') if s.is_visible('#rNext') else ''
    check('signed: teaser uses the server stats',nx.startswith('Next: ') and ('win' in nx or 'XP' in nx or 'daily' in nx),nx)
    shot(s,'results_signed_desktop')
    check('signed: no console/page errors',not serrs,serrs[:5])
    ctx.close()
    b.close()
if srv: srv.shutdown()
check('no page or console errors',not errs,errs[:5])
print('phase4', 'OK' if not fails else f'FAILED {len(fails)}: {fails}')
sys.exit(1 if fails else 0)
