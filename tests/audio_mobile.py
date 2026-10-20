"""Phone audio regression checks where Web Audio is available, without an autoplay bypass.
Real taps and an analyser verify synthesized output. Instrumented platform states
cover iOS interruptions, rejected resume promises and optional AudioSession support.
This cannot verify a physical iPhone's speaker, volume or Silent Mode routing.
Run: python tests/audio_mobile.py
"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = (ROOT / 'game' / 'index.html').as_uri()
fails = []
INIT = """(() => {
  localStorage.setItem('skyclutch.story','1');
  const a = window.__audio = {c:null, resumes:0, event:'', type:'auto', reject:false, throws:false, signal:null};
  Object.defineProperty(navigator,'audioSession',{configurable:true,value:{
    get type(){return a.type;},set type(v){if(a.throws)throw Error('unsupported session');a.type=v;}
  }});
  for(const e of ['pointerdown','pointerup','touchend','click','keydown'])
    window.addEventListener(e,()=>a.event=e,true);
  const AC = window.AudioContext || window.webkitAudioContext;
  if(!AC){a.unavailable=true;return;}
  window.AudioContext = class extends AC {
    constructor(o){super(o);a.c=this;}
    get state(){return this.interrupted?'interrupted':super.state;}
    resume(){a.resumes++;a.resumeEvent=a.event;
      if(a.reject){a.reject=false;return Promise.reject(new DOMException('Try another gesture','NotAllowedError'));}
      this.interrupted=false;return super.resume();}
  };
  const connect=AudioNode.prototype.connect;
  AudioNode.prototype.connect=function(dst,...args){const r=connect.call(this,dst,...args);
    if(dst instanceof AudioDestinationNode){a.signal=this.context.createAnalyser();a.signal.fftSize=2048;connect.call(this,a.signal);}
    return r;};
  window.__peak=()=>{if(!a.signal)return 0;const d=new Float32Array(a.signal.fftSize);a.signal.getFloatTimeDomainData(d);return Math.max(...d.map(Math.abs));};
  let visibility='visible';
  Object.defineProperty(document,'visibilityState',{get:()=>visibility});
  window.__visible=v=>{visibility=v;document.dispatchEvent(new Event('visibilitychange'));};
})();"""

def check(tag, name, ok):
    label = f'{tag}: {name}'
    print(('PASS ' if ok else 'FAIL ') + label, flush=True)
    if not ok:
        fails.append(label)

def running(pg):
    try:
        pg.wait_for_function("SKY.audio.state().ctx==='running'", timeout=5000)
    except Exception:
        print(pg.evaluate("({audio:SKY.audio.state(),context:__audio.c?__audio.c.state:'none',resumes:__audio.resumes,event:__audio.event,type:__audio.type})"), flush=True)
        raise

with sync_playwright() as pw:
    for name in ('chromium', 'webkit'):
        browser = getattr(pw, name).launch()
        ctx = browser.new_context(**pw.devices['iPhone 15 Pro'])
        ctx.add_init_script(INIT)
        pg = ctx.new_page()
        errors = []
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
        pg.goto(URL)
        pg.wait_for_function('window.SKY && SKY.audio')
        if pg.evaluate('!!__audio.unavailable'):
            print(f'UNAVAILABLE {name}: this browser build has no AudioContext', flush=True)
            ctx.close()
            browser.close()
            continue
        check(name, 'no audio before first gesture', pg.evaluate("!__audio.c && __audio.type==='auto'"))
        pg.tap('#btnMenuSet')
        running(pg)
        check(name, 'first tap selects music playback mode', pg.evaluate("__audio.type==='playback'"))
        pg.wait_for_function('__peak()>0.003', timeout=6000)
        check(name, 'menu synthesizes nonzero output after a real tap', pg.evaluate("SKY.audio.state().song==='menu' && __peak()>0.001"))

        # Safari can report interrupted rather than suspended after a call/app switch.
        pg.evaluate("__audio.c.interrupted=true; __visible('visible')")
        pg.wait_for_timeout(150)
        check(name, 'foreground resumes an interrupted context', pg.evaluate("!__audio.c.interrupted && SKY.audio.state().ctx==='running'"))
        # A touch control can suppress the compatibility click. Release must still unlock.
        for event in ('pointerup', 'touchend', 'click'):
            pg.evaluate("e=>{__audio.c.interrupted=true;window.dispatchEvent(new Event(e));}", event)
            pg.wait_for_timeout(60)
            check(name, event + ' retries interrupted audio', pg.evaluate('!__audio.c.interrupted'))

        pg.evaluate("__audio.c.interrupted=true; __audio.reject=true; window.dispatchEvent(new Event('touchend'))")
        pg.wait_for_timeout(100)
        check(name, 'blocked resume leaves context available for retry', pg.evaluate('__audio.c.interrupted && !__audio.reject'))
        pg.tap('#setDone')
        running(pg)
        check(name, 'next real tap recovers from a blocked resume', pg.evaluate('!__audio.c.interrupted'))
        pg.evaluate("__visible('hidden')")
        pg.wait_for_timeout(100)
        check(name, 'hidden tab suspends output and stops scheduler', pg.evaluate("SKY.audio.state().ctx==='suspended' && SKY.audio.state().timer===0"))
        pg.evaluate("__visible('visible')")
        running(pg)
        check(name, 'foreground restores one scheduler', pg.evaluate('SKY.audio.state().timer===1'))

        pg.tap('#btnMenuSet')
        pg.tap('#sMusic')
        pg.tap('#sSfx')
        pg.wait_for_timeout(600)
        check(name, 'muting releases playback mode and silences output', pg.evaluate("__audio.type==='ambient' && __peak()<0.0001"))
        pg.reload()
        pg.tap('#btnMenuSet')
        check(name, 'saved mute survives reload and gestures', pg.evaluate("!SKY.audio.state().settings.music && !SKY.audio.state().settings.sfx && __audio.type==='ambient'"))
        pg.evaluate('__audio.throws=true')
        pg.tap('#sMusic')
        running(pg)
        pg.wait_for_function('__peak()>0.003', timeout=6000)
        check(name, 'unsupported session setter does not break music', pg.evaluate('__peak()>0.001'))
        pg.evaluate("delete navigator.audioSession; __audio.c.interrupted=true")
        pg.tap('#setDone')
        check(name, 'missing AudioSession still allows resume', pg.evaluate('!__audio.c.interrupted'))
        check(name, 'no console errors or unhandled resume rejection', not errors)
        if errors:
            print(errors)
        ctx.close()
        browser.close()

print(f'{len(fails)} FAIL' if fails else 'ALL PASS')
sys.exit(bool(fails))
