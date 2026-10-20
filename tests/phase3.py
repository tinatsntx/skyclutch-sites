"""Phase 3 checks: bots with personality (speech bubbles, emotes) and a fair first match (difficulty). Run: python tests/phase3.py
Saves screenshots as tests/out/phase3_*.png (desktop and phone)."""
import json, re, statistics as stt
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
URL=(ROOT/'game'/'index.html').as_uri(); OUT=ROOT/'tests'/'out'; OUT.mkdir(exist_ok=True)
fails=[]
def check(name,ok,info=''):
    print(('PASS ' if ok else 'FAIL ')+name+(f'  [{info}]' if info and not ok else '')); ok or fails.append(name)
def watch(pg,tag,errs,reqs):
    pg.on('pageerror',lambda e: errs.append(f'{tag} pageerror: {e}'))
    pg.on('console',lambda m: errs.append(f'{tag} console: {m.text}') if m.type=='error' else None)
    pg.on('request',lambda r: reqs.append(r.url) if not r.url.startswith(('file:','data:','blob:')) else None)
def shot(pg,name): pg.screenshot(path=str(OUT/f'phase3_{name}.png'))
def until(pg,js,ms=6000):
    for _ in range(ms//100):
        if pg.evaluate(js): return True
        pg.wait_for_timeout(100)
    return False
def box(pg,sel): return pg.eval_on_selector(sel,'e=>{const r=e.getBoundingClientRect();return{x:r.left,y:r.top,w:r.width,h:r.height,vw:innerWidth,vh:innerHeight}}')
def overlap(a,b): return not (a['x']+a['w']<=b['x'] or b['x']+b['w']<=a['x'] or a['y']+a['h']<=b['y'] or b['y']+b['h']<=a['y'])
def apart(a,b): return ((a['x']+a['w']/2-b['x']-b['w']/2)**2+(a['y']+a['h']/2-b['y']-b['h']/2)**2)**0.5>=min(a['w'],b['w'])-0.5  # round buttons don't touch
def inside(b): return b['x']>=0 and b['y']>=0 and b['x']+b['w']<=b['vw'] and b['y']+b['h']<=b['vh']
def noscroll(pg): return pg.evaluate('document.documentElement.scrollWidth<=document.documentElement.clientWidth')
def boxes(pg,sel): return pg.eval_on_selector_all(sel,'es=>es.map(e=>{const r=e.getBoundingClientRect();return{x:r.left,y:r.top,w:r.width,h:r.height,vw:innerWidth,vh:innerHeight}})')
def strip(x): x=dict(x); x.pop('ms',None); x.pop('msPerStep',None); return x
def career(pg,c): pg.evaluate(f"localStorage.setItem('skyclutch.career',JSON.stringify({json.dumps(c)}))"); pg.reload(); pg.wait_for_timeout(700)
def win(pg): pg.evaluate("()=>{const g=SKY.view.g;for(const t of g.teams)t.nest.eggs=t.id===g.players[0].team?4:0;SKY.endMatch();}")
def results(pg): pg.wait_for_selector('#results:not([hidden])',timeout=6000)
STAGE="""()=>{const g=SKY.view.g,me=g.players[0],S=g.S;  // two rival bots step up next to you for a chat
  const spot=(dx,dy)=>{for(let r=0;r<6;r++)for(const [ax,ay] of [[dx,dy],[dx,-dy],[-dx,dy],[-dx,-dy]]){const x=Math.floor(me.x+ax*(1+r*0.3)),y=Math.floor(me.y+ay*(1+r*0.3)),i=y*S+x;if(i>=0&&g.ground[i]&&!g.block[i])return[x+0.5,y+0.5];}return[me.x+dx,me.y+dy];};
  const riv=g.players.filter(p=>p.isBot&&p.team!==me.team&&p.st===0).slice(0,2);[[2.6,-0.6],[-2.4,0.8]].forEach((d,i)=>{const q=riv[i];if(!q)return;const s=spot(d[0],d[1]);q.x=s[0];q.y=s[1];q.ai.path=null;q.ai.goal=null;});
  return riv.map(q=>q.id);}"""

with sync_playwright() as pw:
    b=pw.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
    errs=[]; reqs=[]
    pg=b.new_page(viewport={'width':1280,'height':800}); watch(pg,'desk',errs,reqs)
    pg.add_init_script("localStorage.setItem('skyclutch.story','1')")
    pg.goto(URL); pg.wait_for_timeout(1000)

    # ---------- difficulty: the sim ----------
    seeds=[s*104729 for s in range(1,41)]
    base=pg.evaluate(f"()=>{json.dumps(seeds)}.map(s=>SKY.simulate({{teams:4,seed:s}}))")
    norm=pg.evaluate(f"()=>{json.dumps(seeds)}.map(s=>SKY.simulate({{teams:4,seed:s,difficulty:'normal'}}))")
    check('no-human sims: difficulty "normal" is exactly today\'s bots',[strip(x) for x in base]==[strip(x) for x in norm])
    idle=pg.evaluate(f"()=>{json.dumps(seeds)}.map(s=>SKY.simulate({{teams:4,seed:s,idleHuman:true}}))")
    idle1=pg.evaluate(f"()=>{json.dumps(seeds)}.map(s=>SKY.simulate({{teams:4,seed:s,idleHuman:true,difficulty:1}}))")
    gent=pg.evaluate(f"()=>{json.dumps(seeds)}.map(s=>SKY.simulate({{teams:4,seed:s,idleHuman:true,difficulty:'gentle'}}))")
    check('idle human: difficulty 1 is exactly today\'s bots',[strip(x) for x in idle]==[strip(x) for x in idle1])
    med=lambda L,k:stt.median([x[k] if x[k] is not None else 240 for x in L])
    fd0,fd1,out0,out1=med(idle,'humanFirstDeath'),med(gent,'humanFirstDeath'),med(idle,'humanOutAt'),med(gent,'humanOutAt')
    print(f'  idle human first death median: today {fd0} s, gentle {fd1} s; out median {out0} s -> {out1} s')
    check('gentle bots: an idle new player survives much longer',fd1>=fd0*1.4 and out1>out0,(fd0,fd1,out0,out1))
    check('gentle bots: no invalid states',sum(x['invalid'] for x in gent)==0)
    check('gentle sims are deterministic',[strip(x) for x in gent[:6]]==[strip(x) for x in pg.evaluate(f"()=>{json.dumps(seeds[:6])}.map(s=>SKY.simulate({{teams:4,seed:s,idleHuman:true,difficulty:'gentle'}}))")])

    # ---------- difficulty: first matches, adapting, the daily ----------
    d=pg.evaluate('SKY.difficulty()')
    check('first match ever: gentle bots next',d['next']==0 and d['played']==0,d)
    pg.click('#btnPlay'); pg.wait_for_timeout(500)
    g=pg.evaluate("()=>{const g=SKY.view.g,me=g.players[0],al=g.players[1];return{diff:g.diff,allyTuned:'tm' in al.ai,rivals:g.players.filter(p=>p.team!==me.team).map(p=>({tm:p.ai.tm,react:p.ai.react,spread:p.ai.spread}))};}")
    check('quick match 1 uses gentle bots',g['diff']==0,g)
    check('only rival bots are softened; your flockmate is at full strength',not g['allyTuned'] and all(r['tm'] and r['tm']>1 and r['react']>0 for r in g['rivals']),g)
    pg.keyboard.press('Escape'); pg.wait_for_timeout(250)
    check('pause shows the bot mood','Gentle bots' in pg.inner_text('#pInfo'),pg.inner_text('#pInfo'))
    shot(pg,'pause_gentle_desktop')
    pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
    win(pg); results(pg); pg.wait_for_timeout(300)
    d=pg.evaluate('SKY.difficulty()')
    check('finishing a match records the placement',d['places']==[1] and d['played']==1 and d['next']==0.2,d)
    career(pg,{'played':2,'wins':0,'best':3,'xp':0,'matches':2,'dailyDays':[],'places':[3,4],'bots':0.2})
    check('match 3: still a gentle ramp',pg.evaluate('SKY.difficulty().next')==0.4)
    career(pg,{'played':8,'wins':5,'best':1,'xp':0,'matches':8,'dailyDays':[],'places':[1,1,2,1,1],'bots':0.8})
    check('winning a lot: bots step back up to today\'s level, one small step at a time',pg.evaluate('SKY.difficulty().next')==0.95)
    career(pg,{'played':8,'wins':5,'best':1,'xp':0,'matches':8,'dailyDays':[],'places':[1,1,1,1,1],'bots':0.95})
    check('winning a lot: today\'s bots at most, never harder',pg.evaluate('SKY.difficulty().next')==1)
    career(pg,{'played':9,'wins':0,'best':3,'xp':0,'matches':9,'dailyDays':[],'places':[4,4,3,4,4],'bots':0.8})
    check('struggling: bots ease off gently',pg.evaluate('SKY.difficulty().next')==0.65)
    pg.click('#btnPlay'); pg.wait_for_timeout(400)
    check('the chosen level is used for the quick match',pg.evaluate('SKY.view.g.diff')==0.65)
    pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
    check('pause names the gentler bots','Friendly bots' in pg.inner_text('#pInfo'),pg.inner_text('#pInfo'))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(100)
    pg.evaluate("SKY.start('attract',4)"); pg.wait_for_timeout(200)
    career(pg,{'played':0,'wins':0,'best':0,'xp':0,'matches':0,'dailyDays':[]})
    pg.click('#btnDaily'); pg.wait_for_timeout(400)
    dd=pg.evaluate("()=>{const g=SKY.view.g;return{mode:g.mode,diff:g.diff,tuned:g.players.some(p=>p.ai&&'tm' in p.ai)}}")
    check('the daily challenge always uses today\'s bots, even on a first match',dd=={'mode':'daily','diff':None,'tuned':False},dd)
    pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
    check('daily pause shows no bot mood',not any(w in pg.inner_text('#pInfo') for w in ('Gentle','Friendly','Lively')))
    pg.keyboard.press('Escape')

    # ---------- talk and emotes never touch the sim ----------
    a=pg.evaluate("SKY.trace({seed:4242,frames:2400,talk:true})"); bb=pg.evaluate("SKY.trace({seed:4242,frames:2400,talk:false})")
    check('bot match: bubbles on or off, the match plays out identically',a['sig']==bb['sig'] and a['said']>3 and bb['said']==0,(a['said'],bb['said'],a['sig'][:80],bb['sig'][:80]))
    a=pg.evaluate("SKY.trace({seed:777,frames:2000,talk:true,human:true,emote:true})"); bb=pg.evaluate("SKY.trace({seed:777,frames:2000,talk:false,human:true})")
    check('your match: bubbles and emotes on or off, identical',a['sig']==bb['sig'] and a['said']>0,(a['said'],a['sig'][:80],bb['sig'][:80]))
    pg.evaluate('SKY.resume()')

    # ---------- speech bubbles ----------
    L=pg.evaluate('SKY.talk().lines')
    allL=[x for v in L.values() for x in v]
    bad=re.compile(r'\b(stupid|idiot|dumb|loser|hate|kill|die|dead|noob|suck|shut up|ugly|trash)\b',re.I)
    check('bubble lines are short and friendly',len(allL)>=60 and all(len(x)<=22 and not bad.search(x) and '@' not in x and 'http' not in x for x in allL),[x for x in allL if len(x)>22 or bad.search(x)])
    check('the brief\'s chirps are all there',all(any(w in x for x in allL) for w in ['Mine!','Eep!','Not my eggs!','Roost down!','Shiny!','Hehe','Nooo…']))
    career(pg,{'played':4,'wins':1,'best':1,'xp':0,'matches':4,'dailyDays':[],'places':[2,3,1,2],'bots':0.6})
    pg.click('#btnPlay')
    check('flocks say hello as they land',until(pg,"SKY.talk().said>0",6000),pg.evaluate('SKY.talk()')['said'])
    shot(pg,'hello_desktop')
    ids=pg.evaluate(STAGE); pg.wait_for_timeout(1200)
    pg.evaluate(f"()=>{{const g=SKY.view.g,q=g.players[{ids[0]}];q.steals++;q.carry=1;}}")
    check('a steal gets a "Hehe"',until(pg,f"SKY.talk().bubbles.some(b=>b.id==={ids[0]}&&/Hehe|Yoink|borrowing/.test(b.text))",2000),pg.evaluate('SKY.talk().bubbles'))
    pg.evaluate(f"()=>{{const g=SKY.view.g,q=g.players[{ids[1]}];q.lastHitBy=0;q.lastHitT=g.t;q.st=1;q.respawnT=3;}}")
    check('a pop gets a "Nooo..."',until(pg,f"SKY.talk().bubbles.some(b=>b.id==={ids[1]}&&SKY.talk().lines.pop.includes(b.text))",2000),pg.evaluate('SKY.talk().bubbles'))
    pg.keyboard.press('Digit4'); pg.wait_for_timeout(450)
    shot(pg,'bubbles_desktop')
    tk=pg.evaluate('SKY.talk()')
    check('bubbles are rate-limited (three at most)',len(tk['bubbles'])<=3,tk['bubbles'])
    # a busy bot match at 3x: count bubbles, never more than three at once
    pg.evaluate("SKY.start('spectate',4,31337)"); pg.evaluate("SKY.view.speed=3"); mx=0; seen=set()
    # watch at least 9 s, and up to 21 s until three different lines have shown (the camera follows one bird, so chatter comes in bursts)
    for i in range(140):
        t=pg.evaluate('SKY.talk()'); mx=max(mx,len(t['bubbles'])); seen.update((x['id'],x['text']) for x in t['bubbles']); pg.wait_for_timeout(150)
        if i>=60 and len(seen)>=3: break
    check('a busy match chatters but never piles up',mx<=3 and len(seen)>=3,(mx,len(seen)))
    pg.evaluate("SKY.start('attract',4)")

    # ---------- emotes: keys 1-4, the wheel ----------
    pg.click('#btnPlay'); pg.wait_for_timeout(1500)
    got=[]
    for i,k in enumerate(['wave','laugh','cry','heart']):
        pg.keyboard.press(f'Digit{i+1}'); pg.wait_for_timeout(120)
        e=[x for x in pg.evaluate('SKY.talk().emotes') if x['id']==0]; got.append(e[0]['k'] if e else None); pg.wait_for_timeout(700)
    check('keys 1-4: wave, laugh, cry, heart above your bird',got==['wave','laugh','cry','heart'],got)
    pg.keyboard.press('Digit1'); pg.wait_for_timeout(60); pg.keyboard.press('Digit2'); pg.wait_for_timeout(60)
    check('emotes have a short cooldown',[x['k'] for x in pg.evaluate('SKY.talk().emotes') if x['id']==0]==['wave'])
    pg.wait_for_timeout(800)
    check('the Emote button is in the action bar',pg.is_visible('#abEmote') and 'Emote' in pg.inner_text('#abEmote'))
    pg.click('#abEmote'); pg.wait_for_timeout(400)
    wb=boxes(pg,'#emoWheel .emb')
    check('the emote wheel opens with four choices',pg.is_visible('#emoWheel') and len(wb)==4 and pg.get_attribute('#abEmote','aria-expanded')=='true')
    check('wheel buttons are on screen and do not overlap',all(inside(x) for x in wb) and all(apart(wb[i],wb[j]) for i in range(4) for j in range(i+1,4)),wb)
    ab=box(pg,'#abar')
    check('the wheel sits above the action bar',all(x['y']+x['h']<=ab['y']+2 for x in wb),(wb,ab))
    shot(pg,'emote_wheel_desktop')
    pg.click('#emoWheel .emb[data-e="heart"]'); pg.wait_for_timeout(350)
    check('picking from the wheel emotes and closes it',pg.is_hidden('#emoWheel') and any(x['id']==0 and x['k']=='heart' for x in pg.evaluate('SKY.talk().emotes')))
    shot(pg,'emote_heart_desktop')
    pg.wait_for_timeout(800); pg.click('#abEmote'); pg.wait_for_timeout(200); pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
    check('Esc closes the wheel without pausing',pg.is_hidden('#emoWheel') and pg.is_hidden('#pause'))
    pg.click('#abEmote'); pg.wait_for_timeout(200); pg.keyboard.press('Escape'); pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
    check('the next Esc pauses as usual',pg.is_visible('#pause')); pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
    pg.click('#abEmote'); pg.wait_for_timeout(200); pg.mouse.click(300,300); pg.wait_for_timeout(200)
    check('clicking elsewhere closes the wheel',pg.is_hidden('#emoWheel'))
    # your flockmate answers a wave
    pg.evaluate("()=>{const g=SKY.view.g,me=g.players[0],al=g.players[1];if(al.st===0){al.x=me.x+1.6;al.y=me.y+0.5;al.ai.path=null;al.ai.goal=null;al.ai.tx=-1;al.ai.think=4;}}"); pg.wait_for_timeout(1200)  # hold still for the photo
    pg.keyboard.press('Digit1')
    check('your flockmate waves or says hi back',until(pg,"SKY.talk().emotes.some(e=>e.id===1)||SKY.talk().bubbles.some(b=>b.id===1)",2500),pg.evaluate('SKY.talk()'))
    pg.wait_for_timeout(350); shot(pg,'ally_reply_desktop')
    win(pg); results(pg)
    check('no emotes once the results show',pg.is_hidden('#emoWheel'))
    pg.close()

    # ---------- phone ----------
    m=b.new_page(viewport={'width':390,'height':844},device_scale_factor=2,is_mobile=True,has_touch=True); watch(m,'mob',errs,reqs)
    m.add_init_script("localStorage.setItem('skyclutch.story','1')")
    m.goto(URL); m.wait_for_timeout(1000)
    m.tap('#btnPlay'); m.wait_for_timeout(1500)
    check('phone: first match has gentle bots',m.evaluate('SKY.view.g.diff')==0)
    check('phone: emote button shows in touch mode',m.is_visible('#tbEmote') and m.is_hidden('#abEmote'))
    te=box(m,'#tbEmote')
    check('phone: emote button clear of the other buttons, minimap and phase',all(not overlap(te,box(m,s)) for s in ['#tbFire','#tbSkill','#tbUlt','#tbMed','#tbNest','#mini','#hPhase']) and inside(te))
    check('phone: emote button is a comfortable tap target',te['w']>=44 and te['h']>=44,te)
    ids=m.evaluate(STAGE); m.wait_for_timeout(1000)
    m.evaluate(f"()=>{{const g=SKY.view.g,q=g.players[{ids[0]}];q.steals++;q.carry=1;}}")
    check('phone: bubbles show',until(m,"SKY.talk().bubbles.length>0",2500))
    m.wait_for_timeout(250); shot(m,'bubbles_mobile')
    m.tap('#tbEmote'); m.wait_for_timeout(400)
    wb=boxes(m,'#emoWheel .emb')
    check('phone: the wheel fans out on screen, buttons apart',m.is_visible('#emoWheel') and all(inside(x) for x in wb) and all(apart(wb[i],wb[j]) for i in range(4) for j in range(i+1,4)),wb)
    check('phone: wheel buttons are big enough to tap',all(x['w']>=48 for x in wb))
    check('phone: wheel does not cover FIRE',not any(overlap(x,box(m,'#tbFire')) for x in wb))
    check('phone: no key hints on touch',not m.is_visible('#emoWheel kbd'))
    check('phone: no sideways scroll with the wheel open',noscroll(m))
    shot(m,'emote_wheel_mobile')
    m.tap('#emoWheel .emb[data-e="laugh"]'); m.wait_for_timeout(350)
    check('phone: tap an emote to send it',m.is_hidden('#emoWheel') and any(x['id']==0 and x['k']=='laugh' for x in m.evaluate('SKY.talk().emotes')))
    shot(m,'emote_laugh_mobile')
    m.tap('#tbEmote'); m.wait_for_timeout(250); m.tap('#tbEmote'); m.wait_for_timeout(250)
    check('phone: tapping the button again closes the wheel',m.is_hidden('#emoWheel'))
    m.close(); b.close()

check('no page or console errors',not errs,errs[:5])
check('file:// makes zero network requests',not reqs,reqs[:5])
print('phase3', 'OK' if not fails else f'FAILED {len(fails)}: {fails}')
