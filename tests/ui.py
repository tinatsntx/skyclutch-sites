from playwright.sync_api import sync_playwright
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
URL=(ROOT/'game'/'index.html').as_uri(); OUT=str(ROOT/'tests'/'out'); Path(OUT).mkdir(exist_ok=True); errs=[]
with sync_playwright() as pw:
    b=pw.chromium.launch()
    SEEN="try{localStorage.setItem('skyclutch.story','1')}catch(e){}"  # the first-launch storybook is covered by tests/phase2.py
    pg=b.new_page(viewport={'width':1280,'height':800}); pg.add_init_script(SEEN)
    pg.on('pageerror',lambda e: errs.append('desk: '+str(e)))
    pg.goto(URL); pg.wait_for_timeout(1500)
    pg.screenshot(path=f'{OUT}/ui_menu_desktop.png')
    pg.click('#hero-striker'); pg.click('#btnPlay'); pg.wait_for_timeout(600)
    pg.mouse.move(820,360)
    for k in range(14):
        key=['KeyW','KeyD','KeyS','KeyA'][k%4]; pg.keyboard.down(key); pg.wait_for_timeout(400); pg.keyboard.up(key)
        pg.mouse.down(); pg.wait_for_timeout(250); pg.mouse.up()
        pg.keyboard.press('Space'); pg.keyboard.press('KeyF'); pg.keyboard.press('KeyH')
        if k==5: pg.keyboard.down('KeyR'); pg.wait_for_timeout(700); pg.keyboard.up('KeyR')
        if k==8: pg.set_viewport_size({'width':900,'height':620})
        if k==11: pg.set_viewport_size({'width':1280,'height':800})
    st=pg.evaluate("()=>window.SKY.state()")
    pg.screenshot(path=f'{OUT}/ui_play_desktop.png')
    pg.evaluate("()=>{window.SKY.view.speed=6}"); pg.wait_for_timeout(6000)
    pg.screenshot(path=f'{OUT}/ui_mid.png')
    pg.wait_for_timeout(40000)
    res=pg.evaluate("()=>!document.getElementById('results').hidden")
    pg.screenshot(path=f'{OUT}/ui_results.png')
    m=b.new_page(viewport={'width':390,'height':844},device_scale_factor=2,is_mobile=True,has_touch=True); m.add_init_script(SEEN)
    m.on('pageerror',lambda e: errs.append('mob: '+str(e)))
    m.goto(URL); m.wait_for_timeout(1500)
    m.screenshot(path=f'{OUT}/ui_menu_mobile.png',full_page=False)
    m.tap('#hero-mender'); m.tap('#btnPlay'); m.wait_for_timeout(1500)
    for bt in ['#tbFire','#tbSkill','#tbUlt','#tbMed','#tbNest']: m.tap(bt)
    m.wait_for_timeout(800)
    m.screenshot(path=f'{OUT}/ui_play_mobile.png')
    ov=m.evaluate("()=>({sw:document.documentElement.scrollWidth,cw:document.documentElement.clientWidth,touch:!document.getElementById('touch').hidden})")
    b.close()
print('errors',errs); print('state',str(st)[:300]); print('results visible',res,'mobile',ov)
