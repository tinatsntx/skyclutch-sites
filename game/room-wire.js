// Compact server snapshots shared by the browser and the multiplayer Worker.
(function(root){
  'use strict';
  const playerFields='x y vx vy aim hp maxHp st respawnT shieldT fallT carry gun vest meds cdShot cdSkill cdUlt cdMed stunT chanT dropProg dropId xp lvl kills steals deaths banked dmgDealt towerDmg place outT lastHitT lastHitBy hitFlash stealProg stealFrom'.split(' ');
  const maps=['ground','block','bhp','bown'];
  const immutable=['fallAt','rr','vari'];
  const lists=['eggs','crates','shots','zones','temps'];
  let shotId=0;
  const num=n=>Number.isFinite(n)?Math.round(n*1000)/1000:null;
  function mapCopy(g){return maps.map(k=>Array.from(g[k]));}
  function pack(g, full, previous){
    const out={v:1,t:num(g.t),over:g.over,winner:g.winner,stats:g.stats,
      players:g.players.map(p=>[p.hero.key,p.name,p.isBot,...playerFields.map(k=>num(p[k]))]),
      teams:g.teams.map(t=>({nest:t.nest,tower:t.tower,place:t.place,out:t.out,relocCd:num(t.relocCd)})),
      feed:g.feed,feedV:g.feedV};
    for(const shot of g.shots)if(shot.wireId==null)shot.wireId=++shotId;
    for(const k of lists)out[k]=g[k];
    if(full){out.map={};for(const k of [...maps,...immutable])out.map[k]=Array.from(g[k],num);}
    else{out.cells=[];for(let i=0;i<g.T;i++)if(maps.some((k,j)=>g[k][i]!==previous[j][i]))out.cells.push([i,...maps.map(k=>num(g[k][i]))]);}
    return out;
  }
  function apply(g,s,HEROES){
    if(!s||s.v!==1||s.players?.length!==8||s.teams?.length!==4)throw new Error('Incompatible room snapshot');
    g.t=s.t;g.over=!!s.over;g.winner=s.winner;g.stats=s.stats;
    if(s.map){for(const k of [...maps,...immutable])g[k].set(s.map[k].map(n=>n===null?Infinity:n));for(let i=0;i<g.T;i++)g.fallQ.push(i);}
    for(const c of s.cells||[]){const i=c[0],old=g.ground[i];for(let j=0;j<maps.length;j++)g[maps[j]][i]=c[j+1];
      // Renderer invalidates only the tiles that changed, including damage to cover.
      g.fallQ.push(i);if(old&&!g.ground[i])g.falls.push({i,t0:g.t,b:0});}
    s.players.forEach((a,i)=>{const p=g.players[i];p.hero=HEROES[a[0]];p.name=a[1];p.isBot=!!a[2];playerFields.forEach((k,j)=>p[k]=a[j+3]);});
    s.teams.forEach((a,i)=>Object.assign(g.teams[i],a));
    const shots=new Map(g.shots.map(x=>[x.wireId,x]));
    for(const k of lists)g[k]=k==='shots'?s.shots.map(x=>Object.assign(shots.get(x.wireId)||{},x)):s[k];g.feed=s.feed;g.feedV=s.feedV;
    return g;
  }
  root.SkyRoomWire=Object.freeze({pack,apply,mapCopy,playerFields});
})(typeof globalThis==='object'?globalThis:this);
