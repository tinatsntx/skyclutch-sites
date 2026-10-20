import json, sys, statistics as stt
from collections import Counter, defaultdict
from playwright.sync_api import sync_playwright
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
URL=(ROOT/'game'/'index.html').as_uri(); OUT=str(ROOT/'tests'/'out'); Path(OUT).mkdir(exist_ok=True)
N=int(sys.argv[1]) if len(sys.argv)>1 else 300
errs=[]
with sync_playwright() as pw:
    b=pw.chromium.launch(args=['--enable-precise-memory-info','--js-flags=--expose-gc'])
    pg=b.new_page(viewport={'width':1280,'height':720})
    pg.on('pageerror',lambda e: errs.append('pageerror: '+str(e)))
    pg.on('console',lambda m: errs.append('console: '+m.text) if m.type=='error' and 'ERR_TUNNEL' not in m.text else None)
    pg.goto(URL); pg.wait_for_timeout(2000)
    pg.screenshot(path=f'{OUT}/stress_menu.png')
    sims=[]
    for m in (7919,104729,15485863):
        sims+=pg.evaluate(f"()=>{{const o=[];for(let s=1;s<={N//3};s++)o.push(window.SKY.simulate({{teams:4,seed:s*{m}}}));return o;}}")
    idle=pg.evaluate("()=>{const o=[];for(let s=1;s<=60;s++)o.push(window.SKY.simulate({teams:4,seed:s*104729,idleHuman:true}));return o;}")
    gentle=pg.evaluate("()=>{const o=[];for(let s=1;s<=60;s++)o.push(window.SKY.simulate({teams:4,seed:s*104729,idleHuman:true,difficulty:'gentle'}));return o;}")
    scale={n:pg.evaluate(f"()=>{{const o=[];for(let s=1;s<=3;s++)o.push(window.SKY.simulate({{teams:{n},seed:s*31}}));return o;}}") for n in (4,8,16,32,64)}
    mem=pg.evaluate("()=>{const m0=performance.memory.usedJSHeapSize;for(let s=1;s<=40;s++)window.SKY.simulate({teams:4,seed:9000+s});if(window.gc)window.gc();const m1=performance.memory.usedJSHeapSize;for(let s=41;s<=80;s++)window.SKY.simulate({teams:4,seed:9000+s});if(window.gc)window.gc();return {m0,m1,m2:performance.memory.usedJSHeapSize};}")
    bench={n:pg.evaluate(f"()=>window.SKY.bench({{teams:{n},frames:240,warm:{w},seed:11}})") for n,w in ((4,900),(8,1600),(16,900),(64,900))}
    pg.screenshot(path=f'{OUT}/stress_bench.png')
    b.close()
json.dump({'sims':sims,'idle':idle,'gentle':gentle,'scale':scale,'mem':mem,'bench':bench},open(f'{OUT}/stress_raw.json','w'))
print('errors',len(errs)); [print(' ',e) for e in errs[:12]]
n=len(sims); w=Counter(s['winner'] for s in sims); obs=n/4
print('matches',n,'wins by team slot',sorted(w.items()),'chi2(df3)',round(sum((w.get(k,0)-obs)**2/obs for k in range(4)),2),'crit 7.81')
print('ended',Counter(s['endedBy'] for s in sims))
d=sorted(s['duration'] for s in sims); print('duration mean',round(stt.mean(d),1),'p10',d[n//10],'median',d[n//2],'p90',d[9*n//10])
for k in ['kills','towerKills','falls','steals','relocs','nestsLost','eggsLostToFall','outNoEggs','outNestFell','eggsPicked','cratesOpened','dropsClaimed','towersDown','eggsCracked','skills','ults','meds','stuckEvents']:
    v=[s['stats'][k] for s in sims]; print(f'{k:15s} mean {stt.mean(v):6.1f} min {min(v)} max {max(v)}')
print('invalid',sum(s['invalid'] for s in sims),'msPerStep',round(stt.mean(s['msPerStep'] for s in sims),4))
# hero win rates: team win share containing hero
app=Counter(); win=Counter(); kills=defaultdict(list); deaths=defaultdict(list); lv=defaultdict(list); dmg=defaultdict(list)
for s in sims:
    for p in s['players']:
        app[p['hero']]+=1
        if p['place']==1: win[p['hero']]+=1
        kills[p['hero']].append(p['kills']); deaths[p['hero']].append(p['deaths']); lv[p['hero']].append(p['lvl']); dmg[p['hero']].append(p['dmg'])
for h in ['guardian','ranger','striker','mender']:
    print(f"hero {h:9s} picks {app[h]:4d} winrate {win[h]/app[h]*100:5.1f}% (fair 25.0)  kills {stt.mean(kills[h]):.2f} deaths {stt.mean(deaths[h]):.2f} lvl {stt.mean(lv[h]):.2f} dmg {stt.mean(dmg[h]):.0f}")
fd=[x['humanFirstDeath'] for x in idle if x['humanFirstDeath'] is not None]; ho=[x['humanOutAt'] for x in idle if x['humanOutAt'] is not None]
print('idle human first death median',stt.median(fd) if fd else None,'out median',stt.median(ho) if ho else None,'survived',sum(1 for x in idle if x['humanOutAt'] is None))
fd=[x['humanFirstDeath'] for x in gentle if x['humanFirstDeath'] is not None]; ho=[x['humanOutAt'] for x in gentle if x['humanOutAt'] is not None]
print('idle human vs gentle bots: first death median',stt.median(fd) if fd else None,'out median',stt.median(ho) if ho else None,'survived',sum(1 for x in gentle if x['humanOutAt'] is None),'invalid',sum(x['invalid'] for x in gentle))
for k,r in scale.items(): print('scale teams',k,'players',r[0]['teams']*2,'map',r[0]['mapSize'],'msPerStep',[x['msPerStep'] for x in r],'dur',[x['duration'] for x in r],'stuck',[x['stats']['stuckEvents'] for x in r],'invalid',[x['invalid'] for x in r])
print('heap',mem)
for k,v in bench.items(): print('bench',k,v)
