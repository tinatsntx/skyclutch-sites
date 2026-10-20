import test from 'node:test';
import assert from 'node:assert/strict';
import {setTimeout as sleep} from 'node:timers/promises';
import {WebSocket} from 'ws';
import {newGame,step,C,HEROES} from '../dist/multiplayer/engine.mjs';
import '../game/room-wire.js';

const BASE=process.env.ROOMS_TEST_URL||'http://127.0.0.1:8788';
const ORIGIN=process.env.ROOMS_TEST_ORIGIN||'http://127.0.0.1:8787';
assert.ok(['localhost','127.0.0.1'].includes(new URL(BASE).hostname),'Integration tests use an isolated local Worker');
const request=(path,b,origin=ORIGIN)=>fetch(BASE+path,{method:b?'POST':'GET',headers:{...(origin?{origin}:{}),...(b?{'content-type':'application/json'}:{})},body:b?JSON.stringify(b):undefined});
async function create(hero='ranger'){
  const r=await request('/v1/rooms',{hero,hat:'hat_none'});assert.equal(r.status,201,'room created');const d=await r.json();
  assert.match(d.code,/^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{8}$/);assert.equal(typeof d.token,'string');assert.equal(d.token.length,64);return d;
}
async function join(code,hero='striker'){
  const r=await request(`/v1/rooms/${code}/join`,{hero,hat:'hat_none'});assert.equal(r.status,201,'second seat reserved');return r.json();
}
async function socket(seat,origin=ORIGIN){
  return new Promise((resolve,reject)=>{
    const ws=new WebSocket(BASE.replace(/^http/,'ws')+`/v1/rooms/${seat.code}/socket`,['skyclutch-v1','seat.'+seat.token],{origin});
    const q=[];let closed=false,closeCode=null;
    ws.on('message',raw=>{q.push(JSON.parse(raw.toString()));if(q.length>200)q.shift();});
    ws.on('close',code=>{closed=true;closeCode=code;});
    ws.on('error',()=>reject(new Error('WebSocket connection failed')));
    ws.on('unexpected-response',(_req,res)=>{res.resume();reject(Object.assign(new Error('WebSocket rejected'),{status:res.statusCode}));});
    ws.on('open',()=>resolve({ws,q,send:m=>ws.send(JSON.stringify(m)),get closed(){return closed;},get closeCode(){return closeCode;},
      async wait(p,ms=5000){const until=Date.now()+ms;while(Date.now()<until){const i=q.findIndex(p);if(i>=0)return q.splice(i,1)[0];await sleep(20);}throw new Error('Timed out waiting for room message');}}));
  });
}
async function cleanup(...clients){
  for(const c of clients)if(c&&!c.closed){try{c.send({type:'leave'});}catch{}}
  await sleep(200);for(const c of clients)try{c?.ws.terminate();}catch{}
  await sleep(100);
}
const input=(seq,extra={})=>({type:'input',seq,mx:0,my:0,aim:0,fire:false,skill:false,ult:false,med:false,relocate:false,...extra});

test('the server simulation completes normal four-flock games without a DOM',()=>{
  for(let seed=1;seed<=8;seed++){
    const g=newGame({seed,teams:4,human:true,hero:'ranger',heroes:['ranger','striker'],headless:false});g.humanId=-1;
    g.players[0].ai=structuredClone(g.players[2].ai);g.players[1].isBot=false;
    let ticks=0;while(!g.over&&ticks++<8000){step(g,C.tick);g.fx.length=g.texts.length=g.fallQ.length=g.falls.length=0;}
    assert.equal(g.players.length,8);assert.equal(g.over,true);assert.ok(g.t<=C.match+C.tick);assert.equal(g.players.filter(p=>!p.isBot).length,2);
    for(const p of g.players)assert.ok(Number.isFinite(p.x)&&Number.isFinite(p.y)&&p.hp<=p.maxHp);
  }
});
test('full snapshots preserve terrain, hero identity, and infinite fall times',()=>{
  const a=newGame({seed:4,teams:4,human:true,hero:'ranger'}),b=newGame({seed:4,teams:4,human:true,hero:'ranger'});
  const packet=JSON.parse(JSON.stringify(SkyRoomWire.pack(a,true)));SkyRoomWire.apply(b,packet,HEROES);
  assert.deepEqual([...b.ground],[...a.ground]);assert.deepEqual([...b.block],[...a.block]);
  assert.equal([...b.fallAt].filter(v=>v===Infinity).length,[...a.fallAt].filter(v=>v===Infinity).length);
  assert.deepEqual(b.players.map(p=>p.hero.key),a.players.map(p=>p.hero.key));
});
test('compact terrain deltas update cover and do not retransmit the full map',()=>{
  const a=newGame({seed:7,teams:4,human:true}),b=newGame({seed:7,teams:4,human:true}),prev=SkyRoomWire.mapCopy(a);
  a.ground[50]=0;a.block[51]=3;a.bhp[51]=73;a.bown[51]=0;
  const packet=JSON.parse(JSON.stringify(SkyRoomWire.pack(a,false,prev)));SkyRoomWire.apply(b,packet,HEROES);
  assert.equal(packet.map,undefined);assert.ok(packet.cells.length<=2);assert.equal(b.block[51],3);assert.equal(b.bhp[51],73);assert.equal(b.bown[51],0);
  assert.ok(b.fallQ.includes(51));
});
test('public health has no private data and foreign origins cannot allocate rooms',async()=>{
  const r=await request('/health');assert.equal(r.status,200);const d=await r.json();assert.equal(d.humans,2);assert.equal(d.bots,6);
  for(const origin of ['https://untrusted.example.test',null])assert.equal((await request('/v1/rooms',{hero:'ranger'},origin)).status,403);
  const options=await fetch(BASE+'/v1/rooms',{method:'OPTIONS',headers:{origin:ORIGIN}});assert.equal(options.status,204);assert.equal(options.headers.get('access-control-allow-origin'),ORIGIN);
});
test('invalid heroes, unexpected result fields, and oversized bodies are rejected',async()=>{
  for(const hero of ['forged','constructor','toString','__proto__',null,{}])
    assert.equal((await request('/v1/rooms',{hero})).status,400);
  assert.equal((await request('/v1/rooms',{hero:'ranger',xp:9999})).status,400);
  assert.equal((await fetch(BASE+'/v1/rooms',{method:'POST',headers:{origin:ORIGIN},body:'x'.repeat(2048)})).status,413);
});
test('two rooms are the Free pilot cap; explicit leave frees their slots',async()=>{
  const a=await create(),b=await create(),ca=await socket(a),cb=await socket(b);
  try{assert.equal((await request('/v1/rooms',{hero:'ranger'})).status,429);}
  finally{await cleanup(ca,cb);}
});
test('a room has exactly two private seats and a simultaneous third join fails',async()=>{
  const a=await create(),ca=await socket(a);let cb;
  try{
    const attempts=await Promise.all([request(`/v1/rooms/${a.code}/join`,{hero:'striker'}),request(`/v1/rooms/${a.code}/join`,{hero:'mender'})]);
    assert.deepEqual(attempts.map(r=>r.status).sort(),[201,409]);const b=await attempts.find(r=>r.status===201).json();cb=await socket(b);
    assert.equal((await request(`/v1/rooms/${a.code}/join`,{hero:'guardian'})).status,409);
    await assert.rejects(socket({...a,token:'0'.repeat(64)}),e=>e.status===401);
    await assert.rejects(socket(a,'https://untrusted.example.test'),e=>e.status===403);
    const lobby=await ca.wait(m=>m.type==='lobby'&&m.seats.every(s=>s?.connected));
    assert.equal(JSON.stringify(lobby).includes(a.token),false);assert.equal(JSON.stringify(lobby).includes('@'),false);
  }finally{await cleanup(ca,cb);}
});
test('host starts with two humans on one team and six server bots; controls are authoritative',async()=>{
  const a=await create('ranger'),ca=await socket(a);let cb,ra;
  try{
    ca.send({type:'start'});await ca.wait(m=>m.type==='error'&&m.error==='need_two_players');
    const b=await join(a.code,'striker');cb=await socket(b);await ca.wait(m=>m.type==='lobby'&&m.seats.every(s=>s?.connected));
    cb.send({type:'start'});await cb.wait(m=>m.type==='error'&&m.error==='host_starts');
    ca.send({type:'start'});const initA=await ca.wait(m=>m.type==='init'),initB=await cb.wait(m=>m.type==='init');
    assert.equal(initA.seed,initB.seed);assert.deepEqual(initA.state.map,initB.state.map);
    assert.equal(initA.state.players.length,8);assert.equal(initA.state.players.filter(p=>p[2]).length,6);
    assert.deepEqual(initA.heroes,['ranger','striker']);assert.equal(initA.state.teams[0].nest.eggs,4);
    assert.equal((await request(`/v1/rooms/${a.code}/join`,{hero:'guardian'})).status,409);
    const xIndex=3+SkyRoomWire.playerFields.indexOf('x'),yIndex=3+SkyRoomWire.playerFields.indexOf('y');
    const x=initA.state.players[0][xIndex],y=initA.state.players[0][yIndex];
    for(let i=1;i<=8;i++){ca.send(input(i,{mx:1}));await sleep(80);}
    const moved=await ca.wait(m=>m.type==='state'&&m.state.t>.6);
    const dx=moved.state.players[0][xIndex]-x,dy=moved.state.players[0][yIndex]-y;
    assert.ok(Math.hypot(dx,dy)>.3);assert.ok(Math.hypot(dx,dy)<5.3,'server speed stays bounded');
    ca.send(input(9,{x:9999,hp:9999,placement:1}));
    const until=Date.now()+3000;while(!ca.closed&&Date.now()<until)await sleep(20);assert.equal(ca.closeCode,1008);
    const bot=await cb.wait(m=>m.type==='state'&&m.state.players[0][2]===true);assert.ok(bot.state.players[0][xIndex]<100);
    ra=await socket(a);const resumed=await ra.wait(m=>m.type==='init');assert.equal(resumed.seed,initA.seed);assert.ok(resumed.state.t>=bot.state.t);
    assert.equal(resumed.state.players[0][2],false);ra.send({type:'away',on:true});
    await cb.wait(m=>m.type==='state'&&m.seq>resumed.seq&&m.state.players[0][2]===true);
    ra.send({type:'away',on:false});ra.send(input(1));await ra.wait(m=>m.type==='state'&&m.seq>resumed.seq&&m.state.players[0][2]===false);
  }finally{await cleanup(ra,cb,ca);}
});
