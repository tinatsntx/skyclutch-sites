"""Review fixes: keyboard focus in dialogs, storage that fails soft, and the music scheduler on hidden tabs. Run: python tests/fixes.py
1. Tab and Shift+Tab cycle inside Pause, Settings and the storybook, never reaching the game; Enter/Space press the focused button; Esc closes and focus goes back.
2. With localStorage.setItem throwing (full or private storage): quests still show as done on results, progress builds over the session, no console errors.
3. Hiding and showing the page (emulated document.visibilityState) leaves exactly one music interval, and none while hidden."""
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
URL=(ROOT/'game'/'index.html').as_uri()
fails=[]
def check(name,ok,info=''):
    print(('PASS ' if ok else 'FAIL ')+name+(f'  [{info}]' if info and not ok else '')); ok or fails.append(name)
def watch(pg,tag,errs,reqs):
    pg.on('pageerror',lambda e: errs.append(f'{tag} pageerror: {e}'))
    pg.on('console',lambda m: errs.append(f'{tag} console: {m.text}') if m.type=='error' else None)
    pg.on('request',lambda r: reqs.append(r.url) if not r.url.startswith(('file:','data:','blob:')) else None)
SEEN="try{localStorage.setItem('skyclutch.story','1')}catch(e){}"
def gt(pg): return pg.evaluate('SKY.view.g.t')
def ae(pg): return pg.evaluate("(()=>{const a=document.activeElement;return a?(a.id||a.tagName):null})()")
def inside(pg,sel): return pg.evaluate("s=>document.querySelector(s).contains(document.activeElement)",sel)
def tabs(pg,n,sel,shift=False):
    seen=[]; ok=True
    for _ in range(n):
        pg.keyboard.press('Shift+Tab' if shift else 'Tab'); seen.append(ae(pg)); ok=ok and inside(pg,sel)
    return seen,ok
FINISH="""o=>{const g=SKY.view.g,me=g.players[g.humanId];me.banked=o.eggs;me.kills=o.kills;me.steals=o.steals;me.towerDmg=o.towerDmg;if(o.t)g.t=o.t;
  for(const t of g.teams)t.nest.eggs=o.win?(t.id===me.team?4:0):(t.id===me.team?0:4);SKY.endMatch();}"""
def finish(pg,win,eggs=0,kills=0,steals=0,towerDmg=0,t=0): pg.evaluate(FINISH,{'win':win,'eggs':eggs,'kills':kills,'steals':steals,'towerDmg':towerDmg,'t':t})
def results(pg): pg.wait_for_selector('#results:not([hidden])',timeout=6000)

with sync_playwright() as pw:
    b=pw.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
    errs=[]; reqs=[]

    # ---------- 1. keyboard focus in dialogs ----------
    pg=b.new_page(viewport={'width':1280,'height':800}); pg.add_init_script(SEEN); watch(pg,'keys',errs,reqs)
    pg.goto(URL); pg.wait_for_timeout(1000)
    for d in ('pause','settings','story'):
        a=pg.evaluate("d=>{const e=document.getElementById(d),l=document.getElementById(e.getAttribute('aria-labelledby')||'');return{role:e.getAttribute('role'),modal:e.getAttribute('aria-modal'),label:l?l.textContent.trim():''}}",d)
        check(f'{d}: role=dialog, aria-modal and a label',a['role']=='dialog' and a['modal']=='true' and bool(a['label']),a)
    pg.keyboard.press('Tab')
    check('menu: Tab moves focus onto the menu (not cancelled)',inside(pg,'#menu'),ae(pg))
    # settings from the menu
    pg.focus('#btnMenuSet'); pg.keyboard.press('Enter'); pg.wait_for_timeout(150)
    check('menu: Enter on the gear opens settings with focus inside',pg.is_visible('#settings') and ae(pg)=='setClose',ae(pg))
    seq,ok=tabs(pg,8,'#settings')
    want=['sMusic','vMusic','sSfx','vSfx','sCalm','sVibe','setDone','setClose']
    check('settings (menu): Tab cycles every control and wraps, staying inside',ok and seq==want,seq)
    seq,ok=tabs(pg,2,'#settings',shift=True)
    check('settings (menu): Shift+Tab wraps backwards',ok and seq==['setDone','sVibe'],seq)
    pg.keyboard.press('Escape'); pg.wait_for_timeout(150)
    check('settings (menu): Esc closes and focus returns to the gear',not pg.is_visible('#settings') and ae(pg)=='btnMenuSet',ae(pg))
    # storybook
    pg.click('#btnStory'); pg.wait_for_timeout(200)
    check('story: opens with focus on Next',pg.is_visible('#story') and ae(pg)=='storyNext',ae(pg))
    seq,ok=tabs(pg,4,'#story')
    check('story: Tab cycles Skip and Next (hidden Back skipped), staying inside',ok and seq==['storySkip','storyNext','storySkip','storyNext'],seq)
    pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
    check('story: Esc closes and focus goes to Play',not pg.is_visible('#story') and ae(pg)=='btnPlay',ae(pg))
    # pause in a human match
    pg.click('#hero-guardian'); pg.click('#btnPlay'); pg.wait_for_timeout(700)
    pg.keyboard.press('Escape'); pg.wait_for_timeout(150); t0=gt(pg)
    check('pause: Esc pauses with focus on Resume',pg.is_visible('#pause') and ae(pg)=='pResume',ae(pg))
    seq,ok=tabs(pg,6,'#pause')
    check('pause: Tab cycles Settings, Leave, Resume and wraps, staying inside',ok and seq==['pSet','pLeave','pResume']*2,seq)
    seq,ok=tabs(pg,1,'#pause',shift=True)
    check('pause: Shift+Tab from Resume wraps to Leave',ok and seq==['pLeave'],seq)
    pg.keyboard.press('Space'); pg.keyboard.press('KeyF'); pg.keyboard.press('KeyH'); pg.wait_for_timeout(100)
    check('pause: Space presses the focused button (Leave arms) and no game key fires',pg.is_visible('#pause') and 'again' in pg.inner_text('#pLeave') and pg.evaluate('SKY.view.g.players[0].ctl.skill')!=True,pg.inner_text('#pLeave'))
    pg.keyboard.press('Shift+Tab')  # Leave -> Settings
    check('pause: back on Settings',ae(pg)=='pSet',ae(pg))
    pg.keyboard.press('Enter'); pg.wait_for_timeout(150)
    check('pause: Enter on Settings opens settings with focus inside',pg.is_visible('#settings') and ae(pg)=='setClose',ae(pg))
    seq,ok=tabs(pg,16,'#settings')
    check('settings (pause): Tab cycles twice round and never reaches the game',ok and seq==want*2 and pg.evaluate('SKY.view.paused') and gt(pg)==t0,seq)
    for _ in range(10):
        if ae(pg)=='sCalm': break
        pg.keyboard.press('Tab')
    c0=pg.get_attribute('#sCalm','aria-checked'); pg.keyboard.press('Space'); c1=pg.get_attribute('#sCalm','aria-checked'); pg.keyboard.press('Enter'); c2=pg.get_attribute('#sCalm','aria-checked')
    check('settings: Space and Enter flip the focused switch',c0!=c1 and c2==c0,(c0,c1,c2))
    pg.keyboard.down('KeyD'); pg.wait_for_timeout(200); pg.keyboard.up('KeyD')
    check('settings: the match stays frozen while it is open',gt(pg)==t0 and pg.evaluate('SKY.view.paused'))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(150)
    check('settings (pause): Esc returns to the pause card with focus on Settings',pg.is_visible('#pause') and not pg.is_visible('#settings') and ae(pg)=='pSet',ae(pg))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(500)
    check('pause: Esc resumes, focus leaves the hidden card',not pg.is_visible('#pause') and gt(pg)>t0 and ae(pg)=='BODY',ae(pg))
    # pause button by keyboard: focus comes back to it
    pg.focus('#btnPause'); pg.keyboard.press('Enter'); pg.wait_for_timeout(150)
    check('pause button: Enter pauses with focus on Resume',pg.is_visible('#pause') and ae(pg)=='pResume',ae(pg))
    pg.keyboard.press('Enter'); pg.wait_for_timeout(150)
    check('pause button: Enter on Resume resumes, focus back on the pause button',not pg.is_visible('#pause') and not pg.evaluate('SKY.view.paused') and ae(pg)=='btnPause',ae(pg))
    pg.close()

    # ---------- 2. storage writes fail (quota or private mode) ----------
    ctx=b.new_context(viewport={'width':1280,'height':800})
    ctx.add_init_script(SEEN+";Storage.prototype.setItem=function(){throw new DOMException('The quota has been exceeded.','QuotaExceededError');};")
    pg=ctx.new_page(); watch(pg,'quota',errs,reqs)
    pg.goto(URL); pg.wait_for_timeout(1000)
    check('quota: page boots with setItem throwing',pg.evaluate('typeof SKY.quests')=='function' and pg.is_visible('#menu'))
    q=pg.evaluate('SKY.quests()'); ids=[x['id'] for x in q['list']]
    hero_q=[k for k in ids if k in ('puffin','owl','swift','dove')]
    hero={'puffin':'guardian','owl':'ranger','swift':'striker','dove':'mender'}.get(hero_q[0] if hero_q else '','ranger')
    # match 1: partway (lose, 2 eggs, 2 pops)
    pg.click(f'#hero-{hero}'); pg.click('#btnPlay'); pg.wait_for_timeout(600)
    finish(pg,False,eggs=2,kills=2,towerDmg=60,t=70); results(pg); pg.wait_for_timeout(300)
    q1=pg.evaluate('SKY.quests()'); shown1=pg.eval_on_selector_all('#rQList li.done','l=>l.map(e=>e.id.slice(7))')
    check('quota: results match the session quest state after match 1',sorted(shown1)==sorted(q1['done']),(shown1,q1))
    best1=dict(q1['best'])
    # match 2: the daily, finishing every quest
    pg.click('#rMenu'); pg.wait_for_timeout(400); pg.click(f'#hero-{hero}'); pg.click('#btnDaily'); pg.wait_for_timeout(600)
    finish(pg,True,eggs=3,kills=4,steals=1,towerDmg=160,t=125); results(pg); pg.wait_for_timeout(300)
    q2=pg.evaluate('SKY.quests()'); shown2=pg.eval_on_selector_all('#rQList li.done','l=>l.map(e=>e.id.slice(7))')
    check('quota: all three quests show as completed on results',sorted(shown2)==sorted(ids) and len(shown2)==3,(shown2,ids))
    check('quota: newly finished quests pop on results',pg.eval_on_selector_all('#rQList li.new','l=>l.length')==3-len(q1['done']))
    check('quota: progress builds up across the session',sorted(q2['done'])==sorted(ids) and all((q2['best'].get(k) or 0)>=v for k,v in best1.items()),(q1,q2))
    check('quota: Perfect day badge on results',pg.is_visible('#rPerfect'))
    check('quota: nothing reached storage (writes really fail)',pg.evaluate("localStorage.getItem('skyclutch.quests')") is None)
    pg.click('#rMenu'); pg.wait_for_timeout(400)
    check('quota: menu strip shows 3/3',pg.inner_text('#qCount')=='3/3',pg.inner_text('#qCount'))
    check('quota: the daily attempt is remembered for the session',pg.inner_text('#dailyLine').startswith("Today's daily: first score"),pg.inner_text('#dailyLine'))
    pg.close(); ctx.close()

    # ---------- 3. music scheduler on hidden tabs ----------
    VIS="""(()=>{let vis='visible';
      Object.defineProperty(Document.prototype,'visibilityState',{configurable:true,get(){return vis;}});
      Object.defineProperty(Document.prototype,'hidden',{configurable:true,get(){return vis==='hidden';}});
      window.__setVis=v=>{vis=v;document.dispatchEvent(new Event('visibilitychange'));};
      const live=new Map(),si=window.setInterval,ci=window.clearInterval;
      window.setInterval=function(f,ms,...a){const id=si.call(window,f,ms,...a);live.set(id,f&&f.name||'');return id;};
      window.clearInterval=function(id){live.delete(id);return ci.call(window,id);};
      window.__musIntervals=()=>[...live.values()].filter(n=>n==='musTick').length;})();"""
    pg=b.new_page(viewport={'width':1280,'height':800}); pg.add_init_script(SEEN); pg.add_init_script(VIS); watch(pg,'vis',errs,reqs)
    pg.goto(URL); pg.wait_for_timeout(800)
    check('music: no scheduler before the first gesture',pg.evaluate('__musIntervals()')==0)
    pg.mouse.click(640,30); pg.wait_for_timeout(700)
    st=pg.evaluate('SKY.audio.state()')
    check('music: one scheduler once audio starts',pg.evaluate('__musIntervals()')==1 and st['timer']==1 and st['ctx']=='running',st)
    counts=[]
    for _ in range(5):
        pg.evaluate("__setVis('hidden')"); pg.wait_for_timeout(120); h=pg.evaluate('[__musIntervals(),SKY.audio.state().timer,SKY.audio.state().ctx]')
        pg.evaluate("__setVis('visible')"); pg.wait_for_timeout(120); v=pg.evaluate('[__musIntervals(),SKY.audio.state().timer]')
        counts.append((h,v))
    check('music: hidden tab clears the interval and suspends audio',all(h[0]==0 and h[1]==0 and h[2]=='suspended' for h,_ in counts),counts)
    check('music: showing restarts exactly one interval each time',all(v==[1,1] for _,v in counts),counts)
    pg.evaluate("__setVis('visible');__setVis('visible');__setVis('hidden');__setVis('hidden');__setVis('visible')"); pg.wait_for_timeout(300)
    st=pg.evaluate('SKY.audio.state()')
    check('music: repeated hide/show events never stack intervals',pg.evaluate('__musIntervals()')==1 and st['timer']==1,(pg.evaluate('__musIntervals()'),st))
    pg.wait_for_timeout(600)
    check('music: audio running and the lullaby still playing after showing',pg.evaluate('SKY.audio.state()')['ctx']=='running' and pg.evaluate('SKY.audio.state()')['song']=='menu',pg.evaluate('SKY.audio.state()'))
    pg.close()
    b.close()

check('no page or console errors',not errs,errs[:5])
check('file:// makes zero network requests',not reqs,reqs[:5])
print('fixes', 'OK' if not fails else f'FAILED {len(fails)}: {fails}')
