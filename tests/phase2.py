"""Phase 2 checks: storybook intro, first-match coach, Elder Gull narrator, the hatch, hero portraits. Run: python tests/phase2.py
Saves screenshots as tests/out/phase2_*.png (desktop and phone)."""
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
def shot(pg,name): pg.screenshot(path=str(OUT/f'phase2_{name}.png'))
PIX="""s=>{const c=typeof s==='string'?document.querySelector(s):s,d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;let n=0,mn=1e9,mx=-1,h=0;
  for(let i=0;i<d.length;i+=4*61){if(d[i+3]<8)continue;const v=d[i]+d[i+1]+d[i+2];n++;if(v<mn)mn=v;if(v>mx)mx=v;h=(h*31+v)|0;}return{w:c.width,h:c.height,n,range:n?mx-mn:0,sig:h};}"""
def pix(pg,sel): return pg.evaluate(PIX,sel)
def until(pg,js,ms=6000):
    for _ in range(ms//100):
        if pg.evaluate(js): return True
        pg.wait_for_timeout(100)
    return False
def box(pg,sel): return pg.eval_on_selector(sel,'e=>{const r=e.getBoundingClientRect();return{x:r.left,y:r.top,w:r.width,h:r.height,vw:innerWidth,vh:innerHeight}}')
def off_centre(b):  # the banner never covers the middle of the screen
    cx,cy=b['vw']/2,b['vh']/2; return not (b['x']<=cx<=b['x']+b['w'] and b['y']<=cy<=b['y']+b['h'])
def overlap(a,b): return not (a['x']+a['w']<=b['x'] or b['x']+b['w']<=a['x'] or a['y']+a['h']<=b['y'] or b['y']+b['h']<=a['y'])
def noscroll(pg): return pg.evaluate('document.documentElement.scrollWidth<=document.documentElement.clientWidth')
def coach_cur(pg): return pg.evaluate('SKY.coach().cur')
def win(pg,eggs): pg.evaluate(f"()=>{{const g=SKY.view.g;for(const t of g.teams)t.nest.eggs=t.id===g.players[0].team?{eggs}:0;SKY.endMatch();}}")
def lose(pg): pg.evaluate("()=>{const g=SKY.view.g;for(const t of g.teams)t.nest.eggs=t.id===g.players[0].team?0:4;SKY.endMatch();}")
def results(pg): pg.wait_for_selector('#results:not([hidden])',timeout=6000)

with sync_playwright() as pw:
    b=pw.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
    errs=[]; reqs=[]

    # ---------- desktop ----------
    pg=b.new_page(viewport={'width':1280,'height':800}); watch(pg,'desk',errs,reqs)
    pg.goto(URL); pg.wait_for_timeout(1300)
    st=pg.evaluate('SKY.story()')
    check('storybook opens on first launch',st['open'] and st['page']==0 and st['pages']==4 and pg.is_visible('#story') and not pg.is_visible('#menu'),st)
    check('page 1 tells of the Sky Isles and the Updraft','Sky Isles' in pg.inner_text('#storyTxt') and 'Updraft' in pg.inner_text('#storyTxt'))
    p1=pix(pg,'#storyCv'); pg.wait_for_timeout(350); p2=pix(pg,'#storyCv')
    check('page 1 is painted on the canvas',p1['range']>150 and p1['w']>600,p1)
    check('page 1 is animated',p1['sig']!=p2['sig'])
    check('story waits for a gesture before music',pg.evaluate('SKY.audio.state().ctx')=='none')
    shot(pg,'story1_desktop')
    pg.click('#storyCv'); pg.wait_for_timeout(250)
    check('tapping the picture turns the page',pg.evaluate('SKY.story().page')==1 and 'Clutch' in pg.inner_text('#storyTxt'))
    pg.wait_for_timeout(1400)
    check('soft story music plays',pg.evaluate('SKY.audio.state()')['song']=='story',pg.evaluate('SKY.audio.state()'))
    shot(pg,'story2_desktop')
    pg.evaluate('document.activeElement&&document.activeElement.blur()'); pg.keyboard.press('Enter'); pg.wait_for_timeout(250)
    check('Enter turns the page',pg.evaluate('SKY.story().page')==2 and 'four flocks' in pg.inner_text('#storyTxt'))
    pg.keyboard.press('ArrowLeft'); pg.wait_for_timeout(150); back=pg.evaluate('SKY.story().page'); pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(2600)
    check('arrow keys page back and forward',back==1 and pg.evaluate('SKY.story().page')==2)
    shot(pg,'story3_desktop')
    pg.click('#storyNext'); pg.wait_for_timeout(1600)
    check('last page: your nest under its Beacon Roost, with the tagline','Beacon Roost' in pg.inner_text('#storyTxt') and 'Guard your eggs. Outlast the crumble.' in pg.inner_text('#storyTxt'))
    check('last button says let\'s go',"Let's go" in pg.inner_text('#storyNext'))
    shot(pg,'story4_desktop')
    pg.keyboard.press('Enter'); pg.wait_for_timeout(400)
    check('finishing the book shows the menu',not pg.evaluate('SKY.story().open') and pg.is_visible('#menu'))
    check('seen flag saved',pg.evaluate("localStorage.getItem('skyclutch.story')")=='1')
    check('menu lullaby after the story',pg.evaluate('SKY.audio.state().song')=='menu')
    pg.reload(); pg.wait_for_timeout(1000)
    check('story does not reopen after it was seen',not pg.evaluate('SKY.story().open') and pg.is_visible('#menu'))
    check('Story button in the menu',pg.is_visible('#btnStory') and pg.inner_text('#btnStory').strip()=='Story')
    pg.click('#btnStory'); pg.wait_for_timeout(300)
    check('Story button replays from page 1',pg.evaluate('SKY.story()')['open'] and pg.evaluate('SKY.story().page')==0)
    pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
    check('Esc skips the story',not pg.evaluate('SKY.story().open') and pg.is_visible('#menu'))
    pg.click('#btnStory'); pg.wait_for_timeout(200); pg.click('#storySkip'); pg.wait_for_timeout(200)
    check('Skip story closes it',not pg.evaluate('SKY.story().open') and pg.is_visible('#menu'))
    # sound: the story song and the new effects render without clipping
    r=pg.evaluate("SKY.audio.render('story',24,0,false)")
    check('story music is gentle and never clips',r['peak']<0.99 and 0.008<r['rms']<0.2,r)
    fx={n:pg.evaluate(f"SKY.audio.render('{n}',{3 if n=='snore' else 1.5},0,false)")['peak'] for n in ['page','gull','cheep','shell','snore','tip']}
    check('new effects render without clipping',all(0.002<p<0.99 for p in fx.values()),fx)
    # hero picker portraits
    cs=pg.query_selector_all('#heroPick .hero canvas.hpor')
    check('every hero card has a portrait canvas',len(cs)==4)
    pg.evaluate("document.getElementById('heroPick').scrollIntoView({block:'center'})"); pg.click('#hero-mender'); pg.wait_for_timeout(300)
    ps=[pix(pg,c) for c in cs]
    check('portraits are drawn by the bird renderer',all(p['range']>120 and p['n']>50 for p in ps),ps)
    a=pix(pg,cs[3]); pg.wait_for_timeout(300); c2=pix(pg,cs[3])
    check('portraits idle and bounce',a['sig']!=c2['sig'])
    check('picking a hero still works',pg.get_attribute('#hero-mender','aria-pressed')=='true')
    shot(pg,'heroes_desktop'); pg.locator('#heroPick').screenshot(path=str(OUT/'phase2_heroes_card_desktop.png'))
    pg.click('#hero-ranger')

    # coach: each situation once, keyboard wording
    pg.click('#btnPlay'); pg.wait_for_timeout(300)
    check('coach: move hint first',until(pg,"SKY.coach().cur==='move'",4000),pg.evaluate('SKY.coach()'))
    check('coach: keyboard wording',('arrow keys' in pg.inner_text('#coachTxt')) and pg.query_selector('#coach kbd') is not None,pg.inner_text('#coachTxt'))
    check('coach replaces the prompt while it talks',not pg.is_visible('#prompt'))
    shot(pg,'coach_desktop')
    for k in ['KeyD','KeyS','KeyA','KeyW','KeyD','KeyS']:
        pg.keyboard.down(k); pg.wait_for_timeout(500); pg.keyboard.up(k)
        if pg.evaluate("document.getElementById('coach').classList.contains('ok')"): break
    check('coach: walking ticks off the move hint',pg.evaluate("document.getElementById('coach').classList.contains('ok')"),pg.evaluate('SKY.coach()'))
    check('coach: aim and fire next',until(pg,"SKY.coach().cur==='aim'",4000),pg.evaluate('SKY.coach()'))
    pg.mouse.move(900,300); pg.mouse.down(); pg.wait_for_timeout(1500); pg.mouse.up()
    check('coach: firing ticks it off',until(pg,"document.getElementById('coach').classList.contains('ok')||SKY.coach().cur!=='aim'",3000))
    def case(id,setup,undo=None,ms=12000,name=None):
        if setup: pg.evaluate(setup)
        ok=False
        for _ in range(ms//100):
            c=pg.evaluate('SKY.coach()')
            if c['cur']==id: ok=True; break
            if c['cur'] and c['cur'] not in ('move','aim'): pg.evaluate("SKY.coach('next')")  # another situation came up first; move it along
            pg.wait_for_timeout(100)
        check(f'coach: {name or id} hint',ok,pg.evaluate('SKY.coach()'))
        return ok
    case('egg',"()=>{const g=SKY.view.g,me=g.players[0];g.eggs.push({x:me.x+1.6,y:me.y,bob:0});}",name='pick up a stray egg')
    check('coach: stray-egg wording','egg' in pg.inner_text('#coachTxt'))
    case('bank',"""()=>{const g=SKY.view.g,me=g.players[0],n=g.teams[me.team].nest;g.eggs.length=0;  // stand clear of the nest so the egg isn't banked at once
      for(const [dx,dy] of [[4,0],[-4,0],[0,4],[0,-4],[3,3],[-3,-3]]){const x=n.tx+dx,y=n.ty+dy,i=y*g.S+x;if(g.ground[i]&&!g.block[i]){me.x=x+0.5;me.y=y+0.5;break;}}me.carry=1;}""",name='bank it at your nest')
    shot(pg,'coach_bank_desktop')
    pg.evaluate("()=>{const g=SKY.view.g,me=g.players[0],n=g.teams[me.team].nest;me.x=n.tx+0.5;me.y=n.ty+0.5;}")
    case('crate',"()=>{const g=SKY.view.g,me=g.players[0];g.crates.push({id:9999,kind:'crate',x:me.x+2.5,y:me.y+1,landT:0});}",name='open a crate')
    pg.evaluate("()=>{const g=SKY.view.g;g.crates=g.crates.filter(c=>c.id!==9999);SKY.coach('next');}")
    case('roost',"SKY.view.g.t=27",name='your roost guards you')
    case('crumble',"SKY.coach('next');SKY.view.g.t=SKY.C.grace-6",name='crumble warning')
    # narrator: one line per turn of the Clutch, never over the middle
    check('narrator: "The Updraft is fading"',until(pg,"!document.getElementById('narr').hidden&&document.getElementById('narrTxt').textContent.includes('Updraft is fading')",6000),pg.evaluate('SKY.narr()'))
    pg.wait_for_timeout(600); nb=box(pg,'#narr')
    check('narrator banner stays off the centre of the screen',off_centre(nb) and nb['x']+nb['w']<nb['vw']*0.4,nb)
    check('narrator is the Elder Gull',pg.inner_text('#narr').startswith('Elder Gull'))
    shot(pg,'narr_desktop')
    pg.evaluate("()=>{const g=SKY.view.g,n=g.teams[g.players[0].team].nest;window.__fa=g.fallAt[n.ty*g.S+n.tx];g.fallAt[n.ty*g.S+n.tx]=g.t+20;}")
    case('nest',"SKY.coach('next')",name='moving your nest')
    check('coach: nest hint says hold R','hold' in pg.inner_text('#coachTxt') and 'R' in pg.inner_text('#coachTxt'),pg.inner_text('#coachTxt'))
    shot(pg,'coach_nest_desktop')
    pg.evaluate("()=>{const g=SKY.view.g,n=g.teams[g.players[0].team].nest;g.fallAt[n.ty*g.S+n.tx]=window.__fa;}")
    case('steal',"()=>{SKY.coach('next');const g=SKY.view.g,o=g.teams.find(t=>t.id!==g.players[0].team&&t.nest.alive);o.tower.hp=0;o.nest.eggs=3;}",name='steal from a fallen roost')
    seen=pg.evaluate("JSON.parse(localStorage.getItem('skyclutch.coach'))")
    check('coach: all nine situations covered and saved',set(seen)=={'move','aim','egg','bank','roost','crate','crumble','nest','steal'},seen)
    pg.evaluate("()=>{const g=SKY.view.g;g.t=SKY.C.grace+5*g.phaseDur+1;g.fallPtr=g.fallOrder.length;}")
    check('narrator: "Only the heartstone is left!"',until(pg,"document.getElementById('narrTxt').textContent.includes('heartstone')&&!document.getElementById('narr').hidden",7000),pg.evaluate('SKY.narr()'))
    pg.evaluate("SKY.start('playing',4)"); pg.wait_for_timeout(2600)
    check('coach: each hint shows only once',coach_cur(pg) is None)
    pg.reload(); pg.wait_for_timeout(900); pg.click('#btnPlay'); pg.wait_for_timeout(2500)
    check('coach: still quiet after a reload',coach_cur(pg) is None and pg.is_hidden('#coach'))

    # the hatch
    win(pg,5); results(pg); pg.wait_for_timeout(1500)
    h=pg.evaluate('({won:SKY.view.hatch.won,n:SKY.view.hatch.n})')
    check('win: the results play your clutch hatching',h=={'won':True,'n':5} and pg.is_visible('#rHatch'),h)
    shot(pg,'hatch_crack_desktop')
    check('win: every egg hatches a chick',until(pg,'SKY.view.hatch.hatched===5',4500),pg.evaluate('SKY.view.hatch.hatched'))
    pg.wait_for_timeout(900); p=pix(pg,'#rHatch')
    check('win: the hatch is drawn',p['range']>150,p)
    shot(pg,'hatch_desktop'); pg.locator('#rHatch').screenshot(path=str(OUT/'phase2_hatch_closeup_desktop.png'))
    pg.click('#rAgain'); pg.wait_for_timeout(700)
    check('hatch cleared for the next match',pg.is_hidden('#rHatch'))
    lose(pg); results(pg); pg.wait_for_timeout(2600)
    check('loss: the eggs snooze',pg.evaluate('SKY.view.hatch.won')==False and pg.is_visible('#rHatch') and pg.evaluate("SKY.view.hatch.parts.some(q=>q.k==='z')"))
    shot(pg,'snooze_desktop'); pg.locator('#rHatch').screenshot(path=str(OUT/'phase2_snooze_closeup_desktop.png'))
    pg.click('#rMenu'); pg.wait_for_timeout(300); pg.click('#btnWatch'); pg.wait_for_timeout(500); pg.evaluate('SKY.endMatch()'); results(pg); pg.wait_for_timeout(400)
    check('bot match: the winning flock hatches',pg.evaluate('SKY.view.hatch&&SKY.view.hatch.won')==True)
    pg.close()

    # ---------- phone ----------
    m=b.new_page(viewport={'width':390,'height':844},device_scale_factor=2,is_mobile=True,has_touch=True); watch(m,'mob',errs,reqs)
    m.goto(URL); m.wait_for_timeout(1300)
    check('phone: storybook opens on first launch',m.evaluate('SKY.story().open'))
    check('phone: story fits 390 px with no sideways scroll',noscroll(m))
    check('phone: touch wording on the page hint','Tap the picture' in m.inner_text('#storyHint'))
    shot(m,'story1_mobile')
    for i in range(2,5):
        m.tap('#storyCv'); m.wait_for_timeout(2600 if i==3 else 1300)
        check(f'phone: a tap turns to page {i}',m.evaluate('SKY.story().page')==i-1); shot(m,f'story{i}_mobile')
    m.tap('#storyNext'); m.wait_for_timeout(400)
    check('phone: the last tap closes the book',not m.evaluate('SKY.story().open') and m.is_visible('#menu'))
    m.evaluate("document.getElementById('heroPick').scrollIntoView({block:'center'})"); m.tap('#hero-striker'); m.wait_for_timeout(400)
    check('phone: portraits drawn',all(pix(m,c)['range']>120 for c in m.query_selector_all('#heroPick canvas.hpor')))
    check('phone: menu has no sideways scroll',noscroll(m))
    shot(m,'heroes_mobile')
    m.tap('#btnPlay')
    check('phone: coach move hint',until(m,"SKY.coach().cur==='move'",4000))
    check('phone: touch wording',('Drag' in m.inner_text('#coachTxt')) and m.query_selector('#coach kbd') is None,m.inner_text('#coachTxt'))
    check('phone: long coaching text stays out of the play area',m.is_hidden('#coach') and m.is_hidden('#touchHint'))
    shot(m,'coach_mobile')
    m.evaluate("SKY.view.g.t=SKY.C.grace-6")
    check('phone: narrator speaks',until(m,"document.getElementById('narrTxt').textContent.includes('Updraft is fading')&&!document.getElementById('narr').hidden",7000))
    check('phone: narration and minimap stay off the playing area',m.is_hidden('#narr') and m.is_hidden('#mini'))
    m.evaluate("()=>{const g=SKY.view.g,n=g.teams[g.players[0].team].nest;g.fallAt[n.ty*g.S+n.tx]=g.t+20;}")
    check('phone: urgent nest warning still appears despite coaching',until(m,"!document.getElementById('prompt').hidden&&document.getElementById('prompt').textContent.includes('hold NEST')",2000))
    shot(m,'narr_mobile')
    win(m,4); results(m)
    # the hatch is frame-driven, so a busy machine can take longer than the 4 s it normally needs
    check('phone: hatch plays and fits',until(m,'SKY.view.hatch&&SKY.view.hatch.hatched===4',10000) and noscroll(m),m.evaluate('SKY.view.hatch&&SKY.view.hatch.hatched'))
    shot(m,'hatch_mobile')
    m.tap('#rAgain'); m.wait_for_timeout(600); lose(m); results(m); m.wait_for_timeout(2500)
    check('phone: snooze on a loss',m.evaluate('SKY.view.hatch.won')==False)
    shot(m,'snooze_mobile')
    m.close(); b.close()

check('no page or console errors',not errs,errs[:5])
check('file:// makes zero network requests',not reqs,reqs[:5])
print('phase2', 'OK' if not fails else f'FAILED {len(fails)}: {fails}')
