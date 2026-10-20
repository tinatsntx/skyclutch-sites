"""iPhone checks: no page zoom, twin-stick touch aiming, and a phone menu where the bird picker is never covered. Run: python tests/mobile_ios.py
Chromium in an iPhone-like context (393x852 @3x, mobile, touch, iPhone user agent) runs everything, with real multitouch through CDP
(Input.dispatchTouchEvent). If Playwright's WebKit is installed, the core phone flow runs again in WebKit with the iPhone 15 Pro descriptor,
using synthetic pointer events (WebKit has no CDP multitouch).
1. Zoom: the viewport meta, touch-action on the canvas and buttons, 16px inputs and selects, iOS gesture events and dblclick cancelled,
   a page that got zoomed is snapped back by re-applying the viewport meta, no sideways scroll.
2. Aiming: two fingers move and aim at once; the right stick turns ctl.aim toward the drag and fires while held; release stops firing;
   SKILL follows the stick for a moment after release; FIRE still auto-aims; touchcancel and backgrounding clear both sticks;
   the aim line and the auto-aim marker are drawn (SKY.aim()).
3. Menu: on 393x852 all four bird cards and the pinned Play/Daily row are visible together without scrolling and never overlap;
   on 375x667 the bar never covers a card's tap target at any scroll; after the first-launch storybook (Skip or the last page)
   the menu is at the top with the picker visible and nothing else on top of it.
Screenshots: tests/out/ios_*.png"""
import math
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
URL=(ROOT/'game'/'index.html').as_uri()
OUT=ROOT/'tests'/'out'; OUT.mkdir(parents=True,exist_ok=True)
UA='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/130.0.6723.90 Mobile/15E148 Safari/604.1'
VIEWPORT='width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover'
SEEN="try{localStorage.setItem('skyclutch.story','1')}catch(e){}"
fails=[]; tag=['']
def check(name,ok,info=''):
    name=tag[0]+name
    print(('PASS ' if ok else 'FAIL ')+name+(f'  [{info}]' if info and not ok else '')); ok or fails.append(name)
def watch(pg,errs):
    pg.on('pageerror',lambda e: errs.append(f'pageerror: {e}'))
    pg.on('console',lambda m: errs.append(f'console: {m.text}') if m.type=='error' else None)
RIVAL="""(()=>{const g=SKY.view.g,p=g.players[g.humanId],S=g.S,q=window.__rival!=null?g.players[window.__rival]:g.players.find(o=>o.team!==p.team&&o.st===0);
  const ok=(x,y)=>{const i=Math.floor(y)*S+Math.floor(x);return i>=0&&g.ground[i]&&!g.block[i]&&g.fallAt[i]-g.t>5;};
  for(const [dx,dy] of [[1.6,0],[-1.6,0],[0,1.6],[0,-1.6],[1.2,1.2],[-1.2,-1.2],[1.2,-1.2],[-1.2,1.2]]){const x=p.x+dx,y=p.y+dy;
    if(ok(x,y)&&ok(p.x+dx/2,p.y+dy/2)){q.x=x;q.y=y;break;}}
  q.hp=q.maxHp;q.stunT=3;q.fallT=0;q.st=0;window.__rival=q.id;return q.id;})()"""
def adiff(a,b): return abs((a-b+math.pi)%(2*math.pi)-math.pi)
def aim(pg): return pg.evaluate('SKY.aim()')
def ctx_iphone(b,w=393,h=852):
    return b.new_context(viewport={'width':w,'height':h},device_scale_factor=3,is_mobile=True,has_touch=True,user_agent=UA)
def no_hscroll(pg): return pg.evaluate("()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth&&document.body.scrollWidth<=document.documentElement.clientWidth")
BOXES="""()=>{const r=e=>{const b=e.getBoundingClientRect();return{t:b.top,b:b.bottom,l:b.left,r:b.right}};
  return{bar:r(document.getElementById('mBar')),cards:[...document.querySelectorAll('#heroPick .hero')].map(r),vw:innerWidth,vh:innerHeight}}"""
HITS="""()=>[...document.querySelectorAll('#heroPick .hero')].map(c=>{const b=c.getBoundingClientRect(),x=b.left+b.width/2,y=b.top+b.height/2;
  if(y<0||y>innerHeight)return null;const e=document.elementFromPoint(x,y);return !!(e&&e.closest('.hero')===c);})"""
def overlap(a,b): return a['l']<b['r'] and b['l']<a['r'] and a['t']<b['b'] and b['t']<a['b']
def menu_layout(pg,label):
    m=pg.evaluate(BOXES); bar=m['bar']
    inside=all(c['t']>=0 and c['b']<=m['vh'] and c['l']>=0 and c['r']<=m['vw'] for c in m['cards'])
    check(f'{label}: all four bird cards inside the viewport without scrolling',len(m['cards'])==4 and inside,m)
    check(f'{label}: pinned Play/Daily row visible',bar['t']>=0 and bar['b']<=m['vh']+0.5 and pg.is_visible('#btnPlay') and pg.is_visible('#btnDaily'),bar)
    check(f'{label}: pinned row overlaps no bird card',not any(overlap(bar,c) for c in m['cards']),m)
    check(f'{label}: every card centre is the card itself (nothing on top)',all(pg.evaluate(HITS)),pg.evaluate(HITS))
    return m

def core(pg,cdp,eng):
    """The phone flow shared by Chromium and WebKit. cdp: a CDP session (real multitouch) or None (synthetic pointer events)."""
    errs=[]; watch(pg,errs)
    pg.add_init_script(SEEN); pg.goto(URL); pg.wait_for_timeout(1200)
    check('viewport meta content',pg.get_attribute('meta[name=viewport]','content')==VIEWPORT,pg.get_attribute('meta[name=viewport]','content'))
    check('touch mode at boot (coarse pointer)',pg.evaluate("document.body.classList.contains('touchmode')"))
    check('menu controls text explains the aim stick','right thumb drags to aim and fire' in pg.inner_text('#ctlText') and 'auto-aim' in pg.inner_text('#ctlText'),pg.inner_text('#ctlText'))
    menu_layout(pg,'menu 393x852')
    check('menu: no sideways scroll',no_hscroll(pg))
    if eng=='chromium': pg.screenshot(path=str(OUT/'ios_menu.png'))
    ta=pg.evaluate("""()=>{const t=e=>getComputedStyle(e).touchAction;return{html:t(document.documentElement),body:t(document.body),cv:t(document.getElementById('cv')),
      play:t(document.getElementById('btnPlay')),gear:t(document.getElementById('btnMenuSet')),hero:t(document.querySelector('#heroPick .hero')),
      pause:t(document.getElementById('btnPause')),fire:t(document.getElementById('tbFire')),skill:t(document.getElementById('tbSkill')),touch:t(document.getElementById('touch'))}}""")
    check('touch-action: canvas none',ta['cv']=='none',ta)
    check('touch-action: html and body manipulation',ta['html']=='manipulation' and ta['body']=='manipulation',ta)
    check('touch-action: menu, hero and HUD buttons manipulation',all(ta[k]=='manipulation' for k in ('play','gear','hero','pause')),ta)
    check('touch-action: FIRE, SKILL and the touch layer none',ta['fire']=='none' and ta['skill']=='none' and ta['touch']=='none',ta)
    fs=pg.evaluate("()=>[...document.querySelectorAll('input,select,textarea')].map(e=>[e.id||e.tagName,parseFloat(getComputedStyle(e).fontSize)])")
    check('every input and select is at least 16px (no iOS focus zoom)',len(fs)>=6 and all(v>=16 for _,v in fs),fs)
    gp=pg.evaluate("""()=>['gesturestart','gesturechange','gestureend','dblclick'].map(t=>{const e=new Event(t,{bubbles:true,cancelable:true});document.getElementById('cv').dispatchEvent(e);return e.defaultPrevented;})""")
    check('gesturestart/change/end and dblclick are default-prevented',all(gp),gp)
    pinch=pg.evaluate("""()=>{try{const t=new Touch({identifier:1,target:document.body,clientX:10,clientY:10}),u=new Touch({identifier:2,target:document.body,clientX:60,clientY:60});
      const e=new TouchEvent('touchmove',{touches:[t,u],bubbles:true,cancelable:true});document.body.dispatchEvent(e);return e.defaultPrevented;}catch(err){return 'n/a';}}""")
    check('a two-finger touchmove (pinch) is default-prevented',pinch in (True,'n/a'),pinch)
    sel=pg.evaluate("()=>({cv:getComputedStyle(document.getElementById('cv')).webkitUserSelect||getComputedStyle(document.getElementById('cv')).userSelect,share:getComputedStyle(document.getElementById('rShareTxt')).userSelect,input:getComputedStyle(document.getElementById('roomInput')).userSelect})")
    check('no text selection on the play area; the share line and inputs stay selectable',sel['cv']=='none' and sel['share']=='text' and sel['input']=='text',sel)

    # ---------- play ----------
    pg.tap('#hero-ranger'); pg.tap('#btnPlay'); pg.wait_for_timeout(900)
    pg.wait_for_function('SKY.view.g&&SKY.view.g.t>0.6',timeout=8000)
    check('touch controls shown in a match',pg.is_visible('#tbFire') and pg.is_visible('#touch'))
    check('touch instructions are in Pause, clear of play',pg.is_hidden('#touchHint') and 'right thumb' in pg.text_content('#pDetails'))
    check('phone play hides map, narration and expanded status',all(pg.is_hidden(s) for s in ['#mini','#narr','#coach','.hud-tl .loot','#hLv','#btnSet','#btnMute']))
    layout=pg.evaluate("""()=>{const box=s=>{const r=document.querySelector(s).getBoundingClientRect();return{l:r.left,r:r.right,t:r.top,b:r.bottom}};return{status:box('.hud-tl'),phase:box('.hud-tc'),pause:box('#btnPause')}}""")
    check('phone status stays in the top 64px without overlapping Pause',max(layout[k]['b'] for k in layout)<=64 and layout['status']['r']<layout['phase']['l'] and layout['phase']['r']<layout['pause']['l'],layout)
    pg.tap('#btnPause'); pg.tap('#pDetails summary')
    check('Pause opens the map, equipment and help',pg.is_visible('#pMini') and 'health' in pg.inner_text('#pLoadout') and 'Left thumb' in pg.inner_text('#pDetails'))
    check('Pause map is drawn',pg.evaluate("(()=>{const c=document.getElementById('pMini'),d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;return d.some((v,i)=>i%4===3&&v>0)})()"))
    pg.tap('#pResume')
    check('play: no sideways scroll',no_hscroll(pg))
    vw,vh=pg.evaluate('[innerWidth,innerHeight]')
    L0=(90,vh*0.62); R0=(vw*0.74,vh*0.5)
    def send(kind,pts):
        if cdp: cdp.send('Input.dispatchTouchEvent',{'type':kind,'touchPoints':[{'x':x,'y':y,'id':i,'radiusX':6,'radiusY':6} for i,(x,y) in pts]})
    def ptr(kind,i,x,y):  # WebKit path: what a finger produces, as pointer events on the canvas
        pg.evaluate("""([k,i,x,y])=>{const t=k==='pointerdown'?document.getElementById('cv'):window;(k==='pointerdown'?t:window).dispatchEvent(new PointerEvent(k,{pointerId:i,pointerType:'touch',isPrimary:i===11,clientX:x,clientY:y,bubbles:true,cancelable:true,pressure:k==='pointerup'?0:0.5}));}""",[kind,i,x,y])
    def down(pts):
        if cdp: send('touchStart',pts)
        else:
            for i,(x,y) in pts: ptr('pointerdown',i,x,y)
    def move(pts):
        if cdp: send('touchMove',pts)
        else:
            for i,(x,y) in pts: ptr('pointermove',i,x,y)
    me0=pg.evaluate('(()=>{const g=SKY.view.g,p=g.players[g.humanId];return{x:p.x,y:p.y}})()')
    L,R=(11,L0),(12,R0)
    down([L,R]); pg.wait_for_timeout(60)
    for k in range(1,6):
        L=(11,(L0[0]+12*k,L0[1])); R=(12,(R0[0]-8*k,R0[1]-8*k)); move([L,R]); pg.wait_for_timeout(16)
    pg.wait_for_timeout(450)
    a=aim(pg); want=math.atan2(-40,-40)
    check('two fingers at once: both sticks active',a['move']['active'] and a['stick']['active'] and a['sticks']['move'] and a['sticks']['aim'],a)
    check('left thumb moves right (ctl.mx > 0.5)',a['ctl'] and a['ctl']['mx']>0.5,a)
    me1=pg.evaluate('(()=>{const g=SKY.view.g,p=g.players[g.humanId];return{x:p.x,y:p.y}})()')
    check('the bird actually moved while aiming',math.hypot(me1['x']-me0['x'],me1['y']-me0['y'])>0.2,[me0,me1])
    check('right thumb aims toward the drag (up-left)',a['ctl'] and adiff(a['ctl']['aim'],want)<0.05 and adiff(a['me']['aim'],want)<0.05,a)
    check('holding past the dead zone fires',a['stick']['fire'] and a['ctl']['fire'],a)
    check('aim indicator drawn as a line to the hero range',a['drawn'] and a['drawn']['kind']=='line' and adiff(a['drawn']['ang'],want)<0.05 and abs(a['drawn']['len']-a['me']['range'])<1e-6,a['drawn'])
    if eng=='chromium': pg.screenshot(path=str(OUT/'ios_aim_stick.png'))
    # swing the aim down-right
    R=(12,(R0[0]+30,R0[1]+30)); move([L,R]); pg.wait_for_timeout(200)
    a=aim(pg); check('the stick turns the aim as the thumb moves (down-right)',adiff(a['ctl']['aim'],math.pi/4)<0.05,a)
    if eng=='chromium': pg.screenshot(path=str(OUT/'ios_twin_stick.png'))
    # back inside the dead zone: still aiming, not firing
    R=(12,(R0[0]+4,R0[1]+4)); move([L,R]); pg.wait_for_timeout(150)
    a=aim(pg); check('inside the dead zone the stick stops firing',not a['stick']['fire'] and not a['ctl']['fire'],a)
    R=(12,(R0[0],R0[1]+40)); move([L,R]); pg.wait_for_timeout(150)   # aim straight down, then lift only the right thumb
    if cdp: send('touchEnd',[R])   # CDP: touchEnd lifts the listed points
    else: ptr('pointerup',12,R0[0],R0[1]+40)
    pg.wait_for_timeout(120)
    a=aim(pg)
    check('lifting the right thumb stops fire; the left stick keeps moving',not a['stick']['active'] and not a['ctl']['fire'] and a['move']['active'] and not a['sticks']['aim'],a)
    check('after release the last aim is kept briefly (for SKILL and ULT)',a['stick']['held'] and adiff(a['ctl']['aim'],math.pi/2)<0.05,a)
    pg.evaluate("(()=>{const g=SKY.view.g,p=g.players[g.humanId];p.cdSkill=0;p.stunT=0;})()")
    sb=pg.evaluate("(()=>{const b=document.getElementById('tbSkill').getBoundingClientRect();return[b.left+b.width/2,b.top+b.height/2]})()")
    if cdp: send('touchStart',[L,(5,sb)]); pg.wait_for_timeout(50); send('touchEnd',[(5,sb)])   # left thumb still down, right thumb taps SKILL
    else: pg.tap('#tbSkill')
    pg.wait_for_timeout(150)
    sk=pg.evaluate("(()=>{const g=SKY.view.g,p=g.players[g.humanId];return{cd:p.cdSkill,aim:p.aim}})()")
    check('SKILL fires along the stick aim',sk['cd']>1 and adiff(sk['aim'],math.pi/2)<0.05,sk)
    # touchcancel clears both sticks
    R=(12,R0); down([L,R]); pg.wait_for_timeout(40)
    move([L,(12,(R0[0]-30,R0[1]))]); pg.wait_for_timeout(100)
    a=aim(pg); ok_before=a['move']['active'] and a['stick']['active']
    if cdp: send('touchCancel',[])
    else: pg.evaluate("document.dispatchEvent(new Event('touchcancel',{bubbles:true}))")
    pg.wait_for_timeout(120); a=aim(pg)
    check('touchcancel clears both sticks and stops fire',ok_before and not a['move']['active'] and not a['stick']['active'] and not a['stick']['held'] and not a['ctl']['fire'] and a['ctl']['mx']==0 and not a['sticks']['move'] and not a['sticks']['aim'],a)
    if not cdp:  # pointers the cancelled touches leave behind must not resurrect anything
        ptr('pointerup',11,0,0); ptr('pointerup',12,0,0)
    # auto-aim marker: a rival right next to us, no stick
    pg.evaluate("window.__rival=null"); pg.evaluate(RIVAL); pg.wait_for_timeout(200); pg.evaluate(RIVAL); pg.wait_for_timeout(60)
    a=aim(pg); rid=pg.evaluate('window.__rival')
    check('without the stick a marker rings the auto-aim target',a['drawn'] and a['drawn']['kind']=='marker' and a['drawn']['target']==rid,a['drawn'])
    if eng=='chromium': pg.screenshot(path=str(OUT/'ios_auto_marker.png'))
    fb=pg.evaluate("(()=>{const b=document.getElementById('tbFire').getBoundingClientRect();return[b.left+b.width/2,b.top+b.height/2]})()")
    if cdp: send('touchStart',[(21,fb)])
    else: pg.evaluate("([x,y])=>document.getElementById('tbFire').dispatchEvent(new PointerEvent('pointerdown',{pointerId:21,pointerType:'touch',clientX:x,clientY:y,bubbles:true,cancelable:true}))",fb)
    pg.evaluate(RIVAL)
    pg.wait_for_timeout(120)
    a=aim(pg); tg=pg.evaluate("(()=>{const g=SKY.view.g,p=g.players[g.humanId],q=g.players[window.__rival];return Math.atan2(q.y-p.y,q.x-p.x)})()")
    check('FIRE held: fires and auto-aims at the ringed rival',a['fireBtn'] and a['ctl']['fire'] and adiff(a['ctl']['aim'],tg)<0.2,[a,tg])
    if cdp: send('touchEnd',[])
    else: pg.evaluate("document.getElementById('tbFire').dispatchEvent(new PointerEvent('pointerup',{pointerId:21,pointerType:'touch',bubbles:true}))")
    pg.wait_for_timeout(120); a=aim(pg)
    check('FIRE released: stops firing',not a['fireBtn'] and not a['ctl']['fire'],a)
    # the aim stick never starts on the buttons, emote, pause cluster or minimap
    spots=pg.evaluate("""()=>['tbSkill','tbEmote','btnPause','mini'].filter(id=>document.getElementById(id).getClientRects().length).map(id=>{const b=document.getElementById(id).getBoundingClientRect();return[id,b.left+b.width/2,b.top+b.height/2]})""")
    bad=[]
    for sid,x,y in spots:
        if sid in ('mini',):  # the minimap lets touches through to the canvas; the stick must refuse them
            if cdp: send('touchStart',[(31,(x,y))]);
            else: ptr('pointerdown',31,x,y)
            pg.wait_for_timeout(60); a=aim(pg)
            if a['stick']['active']: bad.append(sid)
            if cdp: send('touchEnd',[])
            else: ptr('pointerup',31,x,y)
        else:
            hit=pg.evaluate("([x,y])=>{const e=document.elementFromPoint(x,y);return e?e.closest('button')?.id||e.id||e.tagName:null}",[x,y])
            if hit=='cv': bad.append(sid)
    pg.wait_for_timeout(60)
    check('the aim stick stays off the action buttons, emote, pause/settings and the minimap',not bad and not aim(pg)['stick']['active'],bad)
    # reduced motion: the stick does not pop in
    pg.evaluate("document.body.classList.add('calm')")
    an=pg.evaluate("(()=>{const j=document.getElementById('aimJoy');j.hidden=false;j.classList.add('pop');const a=getComputedStyle(j).animationName;j.classList.remove('pop');j.hidden=true;return a})()")
    check('reduced motion: no pop-in animation on the stick',an=='none',an)
    pg.evaluate("document.body.classList.toggle('calm',!!SKY.audio.state().settings.calm)")
    # backgrounding with both thumbs down clears everything
    down([(41,L0),(42,R0)]); pg.wait_for_timeout(40); move([(41,(L0[0]+40,L0[1])),(42,(R0[0],R0[1]-40))]); pg.wait_for_timeout(80)
    held=aim(pg)
    pg.evaluate("Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>'hidden'});document.dispatchEvent(new Event('visibilitychange'))")
    pg.wait_for_timeout(80); a=aim(pg)
    check('backgrounding the app clears both sticks',held['move']['active'] and held['stick']['active'] and not a['move']['active'] and not a['stick']['active'] and not a['sticks']['move'] and not a['sticks']['aim'],[held,a])
    if cdp: send('touchEnd',[])
    else: ptr('pointerup',41,0,0); ptr('pointerup',42,0,0)
    pg.evaluate("Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>'visible'});document.dispatchEvent(new Event('visibilitychange'))")
    check('paused while hidden, nothing stuck after resume',pg.is_visible('#pause'))
    pg.tap('#pResume'); pg.wait_for_timeout(200); a=aim(pg)
    check('after resume: no stick, no fire',not a['move']['active'] and not a['stick']['active'] and not a['ctl']['fire'],a)
    check('no console errors',not errs,errs[:5])
    return errs

with sync_playwright() as pw:
    b=pw.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
    # ---------- Chromium, iPhone-like ----------
    tag[0]='chromium: '
    c=ctx_iphone(b); pg=c.new_page(); cdp=c.new_cdp_session(pg)
    core(pg,cdp,'chromium')
    # zoomed page snaps back: emulate a pinch-zoomed visual viewport
    pg.evaluate("window.__vp=[];new MutationObserver(()=>window.__vp.push(document.querySelector('meta[name=viewport]').content)).observe(document.querySelector('meta[name=viewport]'),{attributes:true})")
    # Chromium honours maximum-scale=1 and will not pinch-zoom, so stand in for iOS: report scale 2 and fire the visualViewport resize
    pg.wait_for_timeout(300)
    pg.evaluate("Object.defineProperty(visualViewport,'scale',{configurable:true,get:()=>2});visualViewport.dispatchEvent(new Event('resize'))"); pg.wait_for_timeout(100)
    z=pg.evaluate("({scale:visualViewport.scale,vp:window.__vp})")
    pg.evaluate("Object.defineProperty(visualViewport,'scale',{configurable:true,get:()=>1});window.__vp=[];visualViewport.dispatchEvent(new Event('resize'))"); pg.wait_for_timeout(300)
    check('at scale 1 the viewport meta is left alone',pg.evaluate('window.__vp')==[],pg.evaluate('window.__vp'))
    check('a zoomed page (visualViewport.scale > 1) re-applies the viewport meta',len(z['vp'])>=1 and all(v.startswith(VIEWPORT) and 'maximum-scale=1' in v for v in z['vp']),z)
    pg.evaluate("window.__vp=[];window.dispatchEvent(new Event('orientationchange'))"); pg.wait_for_timeout(100)
    check('orientationchange re-applies the viewport meta',len(pg.evaluate('window.__vp'))>=1,pg.evaluate('window.__vp'))
    # rooms dialog and profile panel: still no sideways scroll, 16px fields
    pg.evaluate("SKY.endMatch()"); pg.wait_for_selector('#results:not([hidden])',timeout=8000); pg.wait_for_timeout(300)
    check('results: no sideways scroll',no_hscroll(pg))
    pg.tap('#rMenu'); pg.wait_for_timeout(400)
    pg.evaluate("document.getElementById('btnProfile').scrollIntoView({block:'center'})"); pg.tap('#btnProfile'); pg.wait_for_timeout(200)
    check('profile open: no sideways scroll',no_hscroll(pg))
    pg.evaluate("document.getElementById('menu').scrollTop=0"); pg.tap('#btnFriends'); pg.wait_for_timeout(400)
    if pg.is_visible('#rooms'):
        f=pg.evaluate("()=>[...document.querySelectorAll('#rooms input,#rooms select')].map(e=>parseFloat(getComputedStyle(e).fontSize))")
        check('rooms dialog: code field and hero select are 16px or more',f and all(v>=16 for v in f),f)
        check('rooms dialog: no sideways scroll',no_hscroll(pg))
        pg.tap('#roomClose'); pg.wait_for_timeout(200)
    else: print('note: rooms dialog unavailable offline (file://), checked its fields from the stylesheet above')
    c.close()
    # ---------- first launch: the storybook, then the menu with the picker in view ----------
    for how in ('skip','last page'):
        c=ctx_iphone(b); pg=c.new_page(); errs=[]; watch(pg,errs); pg.goto(URL); pg.wait_for_timeout(1000)
        check(f'first launch ({how}): the storybook opens',pg.is_visible('#story'))
        if how=='skip': pg.tap('#storySkip')
        else:
            for _ in range(pg.evaluate('SKY.story().pages')): pg.tap('#storyNext'); pg.wait_for_timeout(250)
        pg.wait_for_timeout(500)
        st=pg.evaluate("(()=>({story:SKY.story().open,menu:!document.getElementById('menu').hidden,top:document.getElementById('menu').scrollTop,focus:document.activeElement&&document.activeElement.id,rooms:!document.getElementById('rooms').hidden,coach:!document.getElementById('coach').hidden,toast:!document.getElementById('toast').hidden,settings:!document.getElementById('settings').hidden}))()")
        check(f'first launch ({how}): story closed, menu at the top, focus on the chosen bird',not st['story'] and st['menu'] and st['top']==0 and str(st['focus']).startswith('hero-'),st)
        check(f'first launch ({how}): no rooms dialog, coach, toast or settings over the menu',not (st['rooms'] or st['coach'] or st['toast'] or st['settings']),st)
        menu_layout(pg,f'first launch ({how})')
        if how=='skip': pg.screenshot(path=str(OUT/'ios_menu_first_load.png'))
        check(f'first launch ({how}): no console errors',not errs,errs[:5])
        c.close()
    # ---------- iPhone SE: scrolling allowed, but the bar never covers a card ----------
    c=ctx_iphone(b,375,667); pg=c.new_page(); pg.add_init_script(SEEN); pg.goto(URL); pg.wait_for_timeout(1000)
    pg.screenshot(path=str(OUT/'ios_menu_se.png'))
    mx=pg.evaluate("document.getElementById('menu').scrollHeight-document.getElementById('menu').clientHeight"); bad=[]; seen=0
    for y in range(0,int(mx)+60,40):
        pg.evaluate(f"document.getElementById('menu').scrollTop={y}"); pg.wait_for_timeout(30)
        h=pg.evaluate(HITS); m=pg.evaluate(BOXES)
        for i,(hit,cb) in enumerate(zip(h,m['cards'])):
            cy=(cb['t']+cb['b'])/2
            if hit is None: continue
            if m['bar']['t']<=cy<=m['bar']['b'] or not hit: bad.append((y,i,hit))
            seen+=1
    check('375x667: at every scroll position the pinned bar never covers a card centre',not bad and seen>0,bad[:6])
    pg.evaluate("document.getElementById('menu').scrollTop=0")
    check('375x667: no sideways scroll',no_hscroll(pg))
    c.close()
    b.close()

    # ---------- WebKit, iPhone 15 Pro descriptor ----------
    tag[0]='webkit: '
    try:
        wk=pw.webkit.launch()
    except Exception as e:
        wk=None; print('SKIP webkit: not installed ('+str(e).splitlines()[0][:120]+')')
    if wk:
        d=dict(pw.devices['iPhone 15 Pro'])
        c=wk.new_context(**d); pg=c.new_page()
        print('webkit device:',d['viewport'],d.get('device_scale_factor'),d['user_agent'][:60])
        core(pg,None,'webkit')
        c.close(); wk.close()

print('\n'+('ALL PASS' if not fails else f'{len(fails)} FAIL: '+'; '.join(fails)))
