import {newGame, step, C, HEROES} from '../dist/multiplayer/engine.mjs';
import '../game/room-wire.js';

const WIRE=globalThis.SkyRoomWire, VERSION='rooms-1';
const CODE=/^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{8}$/;
const ALPHABET='ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
const HATS=['hat_none','hat_party','hat_flower','hat_beanie','hat_pirate','hat_viking','hat_crown'];
const json=(data,status=200)=>Response.json(data,{status,headers:{'cache-control':'no-store'}});
const fault=(status,error)=>Object.assign(new Error(error),{status});
const digest=async s=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(s))),x=>x.toString(16).padStart(2,'0')).join('');
const token=()=>crypto.randomUUID().replaceAll('-','')+crypto.randomUUID().replaceAll('-','');
const roomStub=(env,code)=>env.ROOMS.get(env.ROOMS.idFromName(code));
const dirStub=env=>env.LOBBY.get(env.LOBBY.idFromName('directory-v1'));
const internal=(stub,path,data)=>stub.fetch(new Request('https://internal.invalid'+path,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(data)}));
async function body(req){
  if(Number(req.headers.get('content-length'))>1024)throw fault(413,'request_too_large');
  const raw=await req.text();if(raw.length>1024)throw fault(413,'request_too_large');
  let b;try{b=JSON.parse(raw);}catch{throw fault(400,'invalid_request');}
  if(!b||typeof b!=='object'||Array.isArray(b))throw fault(400,'invalid_request');
  return b;
}
function choice(b){
  if(typeof b.hero!=='string'||!Object.hasOwn(HEROES,b.hero)||Object.keys(b).some(k=>!['hero','hat'].includes(k)))throw fault(400,'invalid_hero');
  return {hero:b.hero,hat:HATS.includes(b.hat)?b.hat:'hat_none'};
}
function cors(response,origin){
  const h=new Headers(response.headers);h.set('access-control-allow-origin',origin);h.set('vary','Origin');
  h.set('access-control-allow-methods','GET, POST, OPTIONS');h.set('access-control-allow-headers','content-type');
  // Keep the WebSocket upgrade untouched. Browser WebSockets validate Origin in fetch.
  if(response.status===101)return response;
  return new Response(response.body,{status:response.status,headers:h});
}
export default {
  async fetch(req,env){
    const url=new URL(req.url),origin=req.headers.get('origin');
    if(url.pathname==='/health'&&req.method==='GET')return json({ok:true,version:VERSION,mode:'unranked',humans:2,bots:6});
    if(!env.SITE_ORIGIN||origin!==env.SITE_ORIGIN)return json({error:'origin_not_allowed'},403);
    if(req.method==='OPTIONS')return cors(new Response(null,{status:204}),origin);
    try{
      if(url.pathname==='/v1/rooms'&&req.method==='POST'){
        const pick=choice(await body(req));
        const ip=await digest((req.headers.get('cf-connecting-ip')||'unknown')+new Date().toISOString().slice(0,10));
        const admission=await internal(dirStub(env),'/create',{ip});
        if(!admission.ok)return cors(admission,origin);
        const {code}=await admission.json();
        let result;
        try{result=await internal(roomStub(env,code),'/init',{...pick,code});}
        catch(e){await internal(dirStub(env),'/release',{code});throw e;}
        if(!result.ok)await internal(dirStub(env),'/release',{code});
        return cors(result,origin);
      }
      const m=url.pathname.match(/^\/v1\/rooms\/([A-Z2-9]{8})\/(join|socket)$/);
      if(!m||!CODE.test(m[1]))return cors(json({error:'not_found'},404),origin);
      const [,code,action]=m;
      if((action==='join'&&req.method!=='POST')||(action==='socket'&&req.method!=='GET'))return cors(json({error:'method_not_allowed'},405),origin);
      const admission=await internal(dirStub(env),'/lookup',{code});
      if(!admission.ok)return cors(admission,origin);
      if(action==='join')return cors(await internal(roomStub(env,code),'/join',choice(await body(req))),origin);
      if(req.headers.get('upgrade')?.toLowerCase()!=='websocket')return cors(json({error:'websocket_required'},426),origin);
      return await roomStub(env,code).fetch(req);
    }catch(e){return cors(json({error:e.status?e.message:'room_unavailable'},e.status||503),origin);}
  }
};

// Admission is separate from game rooms: all allocation/cap checks are transactional.
// These caps bound normal pilot usage on Free; they cannot guarantee protection
// against a distributed attack or another app consuming the account's allowance.
export class RoomDirectory {
  constructor(ctx,env){this.ctx=ctx;this.env=env;}
  async fetch(req){
    try{
      const b=await req.json(),path=new URL(req.url).pathname,now=Date.now(),day=new Date(now).toISOString().slice(0,10);
      return await this.ctx.storage.transaction(async tx=>{
        const s=await tx.get('directory')||{day,created:0,rooms:{},networks:{}};
        if(s.day!==day){s.day=day;s.created=0;s.networks={};}
        for(const [code,r]of Object.entries(s.rooms))if(r.until<now)delete s.rooms[code];
        if(path==='/release'){delete s.rooms[b.code];await tx.put('directory',s);return json({ok:true});}
        if(path==='/lookup')return s.rooms[b.code]?json({ok:true}):json({error:'room_expired'},404);
        if(path!=='/create')return json({error:'not_found'},404);
        if(s.created>=Math.min(100,Number(this.env.DAILY_ROOM_LIMIT)||100))throw fault(429,'daily_rooms_full');
        if(Object.keys(s.rooms).length>=Math.min(2,Number(this.env.MAX_ROOMS)||2))throw fault(429,'rooms_busy');
        if((s.networks[b.ip]||0)>=10)throw fault(429,'network_room_limit');
        let code;do{code=Array.from(crypto.getRandomValues(new Uint8Array(8)),n=>ALPHABET[n&31]).join('');}while(s.rooms[code]);
        s.rooms[code]={until:now+16*60_000};s.created++;s.networks[b.ip]=(s.networks[b.ip]||0)+1;
        await tx.put('directory',s);return json({code});
      });
    }catch(e){return json({error:e.status?e.message:'room_unavailable'},e.status||503);}
  }
}

export class GameRoom {
  constructor(ctx,env){
    this.ctx=ctx;this.env=env;this.g=null;this.timer=null;this.lastMap=null;this.seq=0;this.inputs=[null,null];this.lastInput=[0,0];this.lastTick=0;this.tickCount=0;
    this.ready=ctx.blockConcurrencyWhile(async()=>{
      this.meta=await ctx.storage.get('meta')||null;
      // A live room owns a timer and cannot hibernate. A platform restart ends
      // that unranked run clearly instead of inventing a recovered outcome.
      if(this.meta?.phase==='playing'){
        this.meta.phase='closed';this.meta.reason='server_restarted';
        await ctx.storage.put('meta',this.meta);await ctx.storage.setAlarm(Date.now()+1000);
      }
    });
  }
  sockets(slot){return this.ctx.getWebSockets().filter(ws=>{try{return ws.deserializeAttachment()?.slot===slot;}catch{return false;}});}
  connected(slot){return this.sockets(slot).length>0;}
  send(ws,obj){try{ws.send(JSON.stringify(obj));}catch{}}
  broadcast(obj){const raw=JSON.stringify(obj);for(const ws of this.ctx.getWebSockets())try{ws.send(raw);}catch{}}
  lobby(){return {type:'lobby',code:this.meta.code,phase:this.meta.phase,reason:this.meta.reason||null,
    seats:this.meta.seats.map((s,i)=>s?{hero:s.hero,hat:s.hat,connected:this.connected(i),away:!!s.away}:null)};}
  async persist(){await this.ctx.storage.put('meta',this.meta);}
  async fetch(req){
    await this.ready;
    try{
      const path=new URL(req.url).pathname;
      if(path==='/init'){
        if(this.meta)return json({error:'room_exists'},409);
        const b=await req.json(),raw=token();
        this.meta={code:b.code,phase:'waiting',created:Date.now(),seats:[{hero:b.hero,hat:b.hat,hash:await digest(raw),away:false},null]};
        await this.persist();await this.ctx.storage.setAlarm(Date.now()+10*60_000);
        return json({code:b.code,token:raw,slot:0},201);
      }
      if(!this.meta||this.meta.phase==='closed')return json({error:this.meta?.reason||'room_expired'},404);
      if(path==='/join'){
        const b=await req.json(),raw=token(),hash=await digest(raw);
        // Serialize reservation across simultaneous joiners.
        return await this.ctx.blockConcurrencyWhile(async()=>{
          if(this.meta.phase!=='waiting')return json({error:'match_started'},409);
          if(this.meta.seats[1])return json({error:'room_full'},409);
          this.meta.seats[1]={hero:b.hero,hat:b.hat,hash,away:false};await this.persist();this.broadcast(this.lobby());
          return json({code:this.meta.code,token:raw,slot:1},201);
        });
      }
      const protocols=(req.headers.get('sec-websocket-protocol')||'').split(',').map(s=>s.trim());
      const raw=protocols.find(s=>/^seat\.[a-f0-9]{64}$/.test(s))?.slice(5);
      if(!raw||!protocols.includes('skyclutch-v1'))return json({error:'unauthorized'},401);
      const hash=await digest(raw),slot=this.meta.seats.findIndex(s=>s?.hash===hash);
      if(slot<0)return json({error:'unauthorized'},401);
      const seat=this.meta.seats[slot],now=Date.now();
      if(now-(seat.window||0)<10_000&&(seat.connects||0)>=8)return json({error:'reconnect_limit'},429);
      if(now-(seat.window||0)>=10_000){seat.window=now;seat.connects=0;}seat.connects=(seat.connects||0)+1;
      for(const old of this.sockets(slot))try{old.close(4004,'Opened in another tab');}catch{}
      const [client,server]=Object.values(new WebSocketPair());
      this.ctx.acceptWebSocket(server);server.serializeAttachment({slot,window:now,count:0,seq:-1});
      seat.away=false;seat.lastSeen=now;
      if(this.g){this.g.players[slot].isBot=false;this.g.players[slot].ctl=this.neutral();this.lastInput[slot]=now;}
      await this.persist();this.send(server,{type:'welcome',slot,code:this.meta.code,phase:this.meta.phase});
      this.broadcast(this.lobby());
      if(this.g)this.sendState(server,true);
      else if(this.meta.phase==='finished'){const result=await this.ctx.storage.get('final');if(result)this.send(server,result);}
      return new Response(null,{status:101,webSocket:client,headers:{'sec-websocket-protocol':'skyclutch-v1'}});
    }catch(e){return json({error:e.status?e.message:'room_unavailable'},e.status||503);}
  }
  neutral(){return {mx:0,my:0,aim:0,fire:false,skill:false,ult:false,med:false,relocate:false};}
  async webSocketMessage(ws,message){
    await this.ready;
    if(!this.meta||this.meta.phase==='closed'){ws.close(4001,'Room closed');return;}
    if(typeof message!=='string'||message.length>1024){ws.close(1009,'Message too large');return;}
    const a=ws.deserializeAttachment(),now=Date.now(),seat=this.meta.seats[a.slot];
    if(!seat){ws.close(4001,'Seat left');return;}
    if(now-a.window>=1000){a.window=now;a.count=0;}if(++a.count>30){ws.close(1008,'Too many messages');return;}ws.serializeAttachment(a);
    let m;try{m=JSON.parse(message);}catch{ws.close(1008,'Invalid message');return;}
    if(!m||typeof m!=='object'||Array.isArray(m)){ws.close(1008,'Invalid message');return;}
    if(m.type==='input'){
      if(this.meta.phase!=='playing'||!this.g)return;
      if(!Number.isSafeInteger(m.seq)||m.seq<=a.seq||!Number.isFinite(m.mx)||!Number.isFinite(m.my)||!Number.isFinite(m.aim)){ws.close(1008,'Invalid input');return;}
      if(Object.keys(m).some(k=>!['type','seq','mx','my','aim','fire','skill','ult','med','relocate'].includes(k))){ws.close(1008,'Invalid input');return;}
      a.seq=m.seq;const prev=this.inputs[a.slot]||this.neutral();
      this.inputs[a.slot]={mx:Math.max(-1,Math.min(1,m.mx)),my:Math.max(-1,Math.min(1,m.my)),aim:m.aim%(Math.PI*2),fire:m.fire===true,
        skill:prev.skill||m.skill===true,ult:prev.ult||m.ult===true,med:prev.med||m.med===true,relocate:m.relocate===true};
      this.lastInput[a.slot]=now;
    }else if(m.type==='start'){
      if(a.slot!==0){this.send(ws,{type:'error',error:'host_starts'});return;}
      if(this.meta.phase!=='waiting')return;
      if(![0,1].every(i=>this.meta.seats[i]&&this.connected(i)&&!this.meta.seats[i].away)){this.send(ws,{type:'error',error:'need_two_players'});return;}
      await this.start();
    }else if(m.type==='hero'){
      if(this.meta.phase!=='waiting'||typeof m.hero!=='string'||!Object.hasOwn(HEROES,m.hero))return;
      seat.hero=m.hero;await this.persist();this.broadcast(this.lobby());
    }else if(m.type==='away'){
      seat.away=m.on===true;this.inputs[a.slot]=this.neutral();
      if(this.g)this.g.players[a.slot].isBot=seat.away;
      this.broadcast(this.lobby());
    }else if(m.type==='leave'){
      this.meta.seats[a.slot]=null;
      if(this.g){this.g.players[a.slot].isBot=true;this.g.players[a.slot].ctl=this.neutral();}
      if((a.slot===0&&this.meta.phase==='waiting')||!this.meta.seats.some(Boolean))await this.close('room_closed');
      else{await this.persist();this.broadcast(this.lobby());}ws.close(1000,'Left room');
    }else if(m.type==='ping')this.send(ws,{type:'pong'});
    else{ws.close(1008,'Unknown message');return;}
    try{ws.serializeAttachment(a);}catch{}
  }
  async start(){
    if(this.meta.phase!=='waiting')return;
    // Change the phase before the first await, so two Start messages cannot race.
    this.meta.phase='playing';this.meta.seed=crypto.getRandomValues(new Uint32Array(1))[0]||1;
    this.g=newGame({teams:4,seed:this.meta.seed,human:true,hero:this.meta.seats[0].hero,heroes:[this.meta.seats[0].hero,this.meta.seats[1].hero],headless:false});
    this.g.humanId=-1;
    for(let i=0;i<2;i++){const p=this.g.players[i];p.isBot=false;p.name='Pilot '+(i+1);
      if(!p.ai)p.ai=structuredClone(this.g.players[2].ai);p.ai.lastX=p.x;p.ai.lastY=p.y;this.lastInput[i]=Date.now();}
    this.meta.hats=this.g.players.map((p,i)=>i<2?this.meta.seats[i].hat:HATS[1+(this.meta.seed+i)%6]);
    await this.persist();await this.ctx.storage.setAlarm(Date.now()+6*60_000);
    this.lastMap=WIRE.mapCopy(this.g);for(const ws of this.ctx.getWebSockets())this.sendState(ws,true);
    this.lastTick=Date.now();this.acc=0;this.timer=setInterval(()=>this.tick(),33);
  }
  sendState(ws,full){
    const state=WIRE.pack(this.g,full,this.lastMap);
    this.send(ws,{type:full?'init':'state',seed:this.meta.seed,heroes:this.meta.seats.map((s,i)=>s?.hero||this.g.players[i].hero.key),hats:this.meta.hats,seq:this.seq,state});
  }
  tick(){
    if(!this.g||this.meta.phase!=='playing')return;
    try{
      const now=Date.now(),elapsed=(now-this.lastTick)/1000;this.lastTick=now;
      // A severely stalled process ends the run; it never accelerates the sim.
      if(elapsed>5){this.ctx.waitUntil(this.close('server_interrupted'));return;}
      this.acc+=Math.min(.25,Math.max(0,elapsed));let steps=0;
      while(this.acc>=C.tick&&steps++<8){
        for(let i=0;i<2;i++){
          const p=this.g.players[i],s=this.meta.seats[i];p.isBot=!s||s.away||!this.connected(i);
          if(!p.isBot){const c=this.inputs[i]||this.neutral();
            p.ctl=now-this.lastInput[i]>500?this.neutral():{...c};c.skill=c.ult=c.med=false;}
        }
        step(this.g,C.tick);this.acc-=C.tick;
        // Cosmetic queues are pruned here because the server has no renderer.
        this.g.fx.length=0;this.g.texts.length=0;this.g.fallQ.length=0;this.g.falls.length=0;
      }
      if(++this.tickCount%3===0||this.g.over){
        this.seq++;for(const ws of this.ctx.getWebSockets())this.sendState(ws,false);this.lastMap=WIRE.mapCopy(this.g);
      }
      if(this.g.over){clearInterval(this.timer);this.timer=null;this.meta.phase='finished';
        const final={type:'init',seed:this.meta.seed,heroes:this.g.players.slice(0,2).map(p=>p.hero.key),hats:this.meta.hats,seq:this.seq,state:WIRE.pack(this.g,true)};
        this.ctx.waitUntil((async()=>{await this.ctx.storage.put('final',final);await this.persist();await this.ctx.storage.setAlarm(Date.now()+2*60_000);await internal(dirStub(this.env),'/release',{code:this.meta.code});})());
      }
    }catch{this.ctx.waitUntil(this.close('server_interrupted'));}
  }
  async webSocketClose(ws){
    await this.ready;const a=ws.deserializeAttachment();
    if(this.g&&a&&!this.connected(a.slot)){this.g.players[a.slot].isBot=true;this.g.players[a.slot].ctl=this.neutral();}
    if(this.meta)this.broadcast(this.lobby());
  }
  webSocketError(ws){try{ws.close(1011,'Connection interrupted');}catch{}}
  async alarm(){await this.ready;await this.close(this.meta?.phase==='waiting'?'room_expired':'room_closed');}
  async close(reason){
    clearInterval(this.timer);this.timer=null;
    if(!this.meta)return;this.meta.phase='closed';this.meta.reason=reason;
    this.broadcast({type:'error',error:reason});for(const ws of this.ctx.getWebSockets())try{ws.close(4001,'Room closed');}catch{}
    await internal(dirStub(this.env),'/release',{code:this.meta.code});await this.ctx.storage.deleteAll();
  }
}
