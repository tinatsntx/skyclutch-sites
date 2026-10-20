"""Phase 1 checks: music and sound, settings panel, pause, game feel. Run: python tests/phase1.py
Saves screenshots as tests/out/phase1_*.png and short music renders as tests/out/phase1_music_*.wav."""
import base64, json, wave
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
def gt(pg): return pg.evaluate('SKY.view.g.t')
SEEN="try{localStorage.setItem('skyclutch.story','1')}catch(e){}"  # the first-launch storybook is covered by tests/phase2.py
def shot(pg,name): pg.screenshot(path=str(OUT/f'phase1_{name}.png'))

with sync_playwright() as pw:
    b=pw.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
    errs=[]; reqs=[]

    # ---------- desktop ----------
    pg=b.new_page(viewport={'width':1280,'height':800}); pg.add_init_script(SEEN); watch(pg,'desk',errs,reqs)
    pg.goto(URL); pg.wait_for_timeout(1200)
    st=pg.evaluate('SKY.audio.state()')
    check('audio waits for a gesture',st['ctx']=='none',st)
    pg.mouse.click(640,30); pg.wait_for_timeout(900)
    st=pg.evaluate('SKY.audio.state()')
    check('first tap starts the menu lullaby',st['ctx']=='running' and st['song']=='menu',st)
    check('menu gear visible',pg.is_visible('#btnMenuSet'))
    shot(pg,'menu_desktop')
    pg.click('#btnMenuSet'); pg.wait_for_timeout(250)
    check('settings opens from the menu',pg.is_visible('#settings'))
    check('settings has four switches',all(pg.get_attribute(f'#{i}','role')=='switch' for i in ['sMusic','sSfx','sCalm','sVibe']))
    shot(pg,'settings_desktop')
    pg.click('#sCalm'); pg.fill('#vMusic','40'); pg.dispatch_event('#vMusic','change'); pg.click('#sSfx')
    s1=pg.evaluate("JSON.parse(localStorage.getItem('skyclutch.settings'))")
    check('settings saved to localStorage',s1['calm'] is True and abs(s1['musicVol']-0.4)<1e-6 and s1['sfx'] is False,s1)
    check('reduced motion sets body.calm',pg.evaluate("document.body.classList.contains('calm')"))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(150)
    check('Esc closes settings',not pg.is_visible('#settings'))
    pg.reload(); pg.wait_for_timeout(1000)
    s2=pg.evaluate('SKY.audio.state().settings')
    check('settings persist across reloads',s2['calm'] is True and abs(s2['musicVol']-0.4)<1e-6 and s2['sfx'] is False,s2)
    check('switch state restored in the panel',pg.get_attribute('#sCalm','aria-checked')=='true' and pg.get_attribute('#sSfx','aria-checked')=='false')
    pg.evaluate("localStorage.removeItem('skyclutch.settings')"); pg.reload(); pg.wait_for_timeout(1000)
    # sound toggle maps to the settings
    pg.click('#hero-guardian'); pg.click('#btnPlay'); pg.wait_for_timeout(700)
    check('pause button shown in a human match',pg.is_visible('#btnPause'))
    pg.keyboard.press('KeyM'); s3=pg.evaluate('SKY.audio.state().settings')
    check('M mutes music and effects',s3['music'] is False and s3['sfx'] is False,s3)
    check('sound button shows off',pg.get_attribute('#btnMute','aria-pressed')=='false')
    pg.click('#btnMute'); s4=pg.evaluate('SKY.audio.state().settings')
    check('sound button turns both back on',s4['music'] and s4['sfx'],s4)
    pg.wait_for_timeout(1800)
    check('match music plays in a match',pg.evaluate('SKY.audio.state().song')=='match')
    # pause
    pg.keyboard.press('Escape'); pg.wait_for_timeout(200); t0=gt(pg); pg.wait_for_timeout(700); t1=gt(pg)
    check('Esc pauses: match clock frozen',pg.is_visible('#pause') and t0==t1,(t0,t1))
    check('pause card lists match status',len(pg.query_selector_all('#pInfo li')) in (3,4))  # a 4th chip names gentler bots (phase 3)
    shot(pg,'pause_desktop')
    pg.keyboard.down('KeyD'); pg.wait_for_timeout(200); pg.keyboard.up('KeyD')
    check('game keys ignored while paused',gt(pg)==t1)
    pg.click('#pSet'); pg.wait_for_timeout(200)
    check('settings opens over the pause card',pg.is_visible('#settings') and pg.evaluate('SKY.view.paused'))
    pg.click('#setDone'); pg.wait_for_timeout(150)
    check('closing settings returns to the pause card',pg.is_visible('#pause') and not pg.is_visible('#settings'))
    pg.click('#pResume'); pg.wait_for_timeout(500)
    check('Resume continues the match',not pg.is_visible('#pause') and gt(pg)>t1)
    # HUD gear pauses quietly and resumes on close
    pg.click('#btnSet'); pg.wait_for_timeout(200); ta=gt(pg); pg.wait_for_timeout(400)
    check('HUD gear pauses while settings are open',pg.is_visible('#settings') and gt(pg)==ta and not pg.is_visible('#pause'))
    pg.click('#setClose'); pg.wait_for_timeout(400)
    check('closing HUD settings resumes',gt(pg)>ta and not pg.evaluate('SKY.view.paused'))
    # music layers follow the island
    pg.evaluate('SKY.view.g.t=SKY.C.grace+2'); pg.wait_for_timeout(300)
    check('percussion layer with the crumble',pg.evaluate('SKY.audio.state().lvl')==1)
    pg.evaluate('SKY.view.g.t=SKY.C.grace+SKY.view.g.phaseDur*(SKY.PHASES.length-2)+1'); pg.wait_for_timeout(300)
    check('tension layer in the last phases',pg.evaluate('SKY.audio.state().lvl')==2)
    pg.evaluate("SKY.start('playing',4)"); pg.wait_for_timeout(2500); shot(pg,'play_desktop')  # the time jump above ends that match
    # Leave needs a second tap
    pg.click('#btnPause'); pg.wait_for_timeout(150); pg.click('#pLeave'); pg.wait_for_timeout(100)
    check('Leave asks for a second tap',pg.is_visible('#pause') and 'again' in pg.inner_text('#pLeave'))
    shot(pg,'pause_leave_desktop')
    pg.click('#pLeave'); pg.wait_for_timeout(1500)
    check('Leave returns to the menu',pg.is_visible('#menu') and pg.evaluate('SKY.view.mode')=='attract' and not pg.evaluate('SKY.view.paused'))
    check('menu music back after leaving',pg.evaluate('SKY.audio.state().song')=='menu')
    # spectate: no pause
    pg.click('#btnWatch'); pg.wait_for_timeout(400)
    check('no pause button when watching bots',not pg.is_visible('#btnPause'))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(100)
    check('Esc does not pause bot matches',not pg.evaluate('SKY.view.paused'))
    pg.click('#specExit'); pg.wait_for_timeout(300)
    # results jingle then lullaby
    pg.click('#btnPlay'); pg.wait_for_timeout(500); pg.evaluate('SKY.endMatch()')
    pg.wait_for_selector('#results:not([hidden])',timeout=5000); pg.wait_for_timeout(300)
    check('jingle plays on results (match music stops)',pg.evaluate('SKY.audio.state().song')=='')
    pg.wait_for_timeout(4800)
    check('lullaby returns after the jingle',pg.evaluate('SKY.audio.state().song')=='menu')
    check('Esc does nothing on results',(pg.keyboard.press('Escape'),not pg.evaluate('SKY.view.paused'))[1])
    # feel: an egg-bank burst and a pop with hit-stop
    pg.click('#rAgain'); pg.wait_for_timeout(600)
    pg.evaluate("""()=>{const g=SKY.view.g,me=g.players[0],n=g.teams[me.team].nest;me.x=n.tx+0.5;me.y=n.ty+0.5;me.carry=1;}""")
    pg.wait_for_timeout(120); shot(pg,'feel_eggbank_desktop')
    check('egg-bank burst made particles',pg.evaluate('SKY.view.parts.length')>10)
    check('HUD egg counter bumped',pg.evaluate("document.getElementById('hLives').classList.contains('bump')"))
    pg.evaluate("""()=>{const g=SKY.view.g,me=g.players[0],q=g.players.find(p=>p.team!==me.team&&p.st===0);q.x=me.x+1.2;q.y=me.y;q.lastHitBy=0;q.lastHitT=g.t;q.st=1;q.respawnT=3;}""")
    pg.wait_for_timeout(40); stop=pg.evaluate('SKY.view.stopT'); shot(pg,'feel_pop_desktop')
    check('popping a rival triggers hit-stop',stop>0,stop)
    # offline renders: no clipping, sensible loudness; save short WAVs to listen to
    lv={}
    for name,sec,l in [('menu',36,0),('match',18,0),('match',18,1),('match',18,2),('win',4,0),('loss',4.5,0)]:
        r=pg.evaluate(f"SKY.audio.render('{name}',{sec},{l},true)")
        key=f'{name}{l if name=="match" else ""}'; lv[key]=(r['peak'],r['rms'])
        with wave.open(str(OUT/f'phase1_music_{key}.wav'),'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(r['sr']); w.writeframes(base64.b64decode(r['pcm']))
    print('levels (peak, rms):',json.dumps(lv))
    check('music never clips',all(p<0.99 for p,_ in lv.values()),lv)
    check('music is audible but gentle',all(0.01<r<0.25 for _,r in lv.values()),lv)
    check('match builds: louder with each layer',lv['match0'][1]<lv['match1'][1]<lv['match2'][1],lv)
    fx={}
    for name in ['shot','pop','popYou','bank','loot','roost','caravan','click','sk_guardian','sk_ranger','sk_striker','sk_mender','ul_guardian','ul_mender','warn','crumble']:
        r=pg.evaluate(f"SKY.audio.render('{name}',{4 if name in ('caravan','warn','roost') else 1.5},0,false)"); fx[name]=r['peak']
    check('every effect renders without clipping',all(0.002<p<0.99 for p in fx.values()),fx)
    pg.close()

    # ---------- phone ----------
    m=b.new_page(viewport={'width':390,'height':844},device_scale_factor=2,is_mobile=True,has_touch=True); m.add_init_script(SEEN); watch(m,'mob',errs,reqs)
    m.add_init_script("window.__vib=[];navigator.vibrate=p=>{window.__vib.push(p);return true;};")
    m.goto(URL); m.wait_for_timeout(1200)
    m.tap('#btnMenuSet'); m.wait_for_timeout(300)
    check('phone: settings opens with a tap',m.is_visible('#settings'))
    ov=m.evaluate("({sw:document.documentElement.scrollWidth,cw:document.documentElement.clientWidth})")
    check('phone: settings fit 390 px with no sideways scroll',ov['sw']<=ov['cw'],ov)
    shot(m,'settings_mobile')
    m.tap('#sVibe'); v1=m.evaluate('SKY.audio.state().settings.vibe'); m.tap('#sVibe')
    check('phone: switches toggle with a tap',v1 is False and m.evaluate('SKY.audio.state().settings.vibe') is True)
    m.tap('#setDone'); m.wait_for_timeout(200)
    shot(m,'menu_mobile')
    m.tap('#hero-mender'); m.tap('#btnPlay'); m.wait_for_timeout(1200)
    check('phone: sound and settings are tucked into Pause',m.is_hidden('#btnMute') and m.is_hidden('#btnSet'))
    for bt in ['#btnPause']:
        bb=m.query_selector(bt).bounding_box(); check(f'phone: {bt} on screen and at least 40 px',bb and bb['x']>=0 and bb['x']+bb['width']<=390 and bb['width']>=40,bb)
    shot(m,'play_mobile')
    m.evaluate("SKY.audio.play('bank');SKY.audio.play('hurt')")
    check('phone: vibration pulses on hit and egg bank',len(m.evaluate('window.__vib'))>=1,m.evaluate('window.__vib'))
    m.tap('#btnPause'); m.wait_for_timeout(300)
    t0=gt(m); m.wait_for_timeout(500)
    check('phone: pause button freezes the match',m.is_visible('#pause') and gt(m)==t0)
    ov=m.evaluate("({sw:document.documentElement.scrollWidth,cw:document.documentElement.clientWidth})")
    check('phone: pause card fits 390 px',ov['sw']<=ov['cw'],ov)
    shot(m,'pause_mobile')
    m.tap('#pResume'); m.wait_for_timeout(400)
    check('phone: resume with a tap',gt(m)>t0)
    m.evaluate("localStorage.setItem('skyclutch.settings',JSON.stringify({vibe:false}))"); m.reload(); m.wait_for_timeout(900)
    m.tap('#btnPlay'); m.wait_for_timeout(600); m.evaluate("window.__vib=[];SKY.audio.play('bank')")
    check('phone: vibration off means no buzz',m.evaluate('window.__vib.length')==0)
    m.close()
    b.close()

check('no page or console errors',not errs,errs[:5])
check('file:// makes zero network requests',not reqs,reqs[:5])
print('phase1', 'OK' if not fails else f'FAILED {len(fails)}: {fails}')
