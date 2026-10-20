(function(root){
  'use strict';
  const ERRORS={rooms_busy:'Both friend rooms are in use. Try again shortly.',daily_rooms_full:"Friend rooms reached today's free limit. Solo play is still available.",
    network_room_limit:'This network has made several rooms today. Please try again tomorrow.',room_expired:'That room has expired. Create a new one.',
    room_full:'That room already has two players.',match_started:'That match has already started.',need_two_players:'Your friend needs to be connected before you start.',
    server_restarted:'The room server restarted. Please create a new room.',server_interrupted:'The room was interrupted. Please create a new room.',
    room_closed:'That room is closed. You can create a new one.',host_starts:'The room creator starts the match.'};
  const KEY='skyclutch.friend-seat.v1';
  function create(o){
    const {$,view,input,keys,HEROES}=o;
    const M={session:null,socket:null,phase:'idle',seq:0,lastSeq:-1,lastSend:0,config:null,configPromise:null,manual:false,retry:null,retrying:0,heartbeat:null,lerp:null,awayState:false};
    const send=m=>{if(M.socket?.readyState===1)M.socket.send(JSON.stringify(m));};
    const message=s=>{$('roomStatus').textContent=s;};
    const banner=s=>{$('roomBanner').textContent=s;$('roomBanner').hidden=!s;};
    function store(){try{if(M.session)sessionStorage.setItem(KEY,JSON.stringify(M.session));else sessionStorage.removeItem(KEY);}catch{}}
    function busy(on){$('roomCreate').disabled=$('roomJoin').disabled=on;}
    function clearControls(){for(const k in keys)keys[k]=false;input.mouse.down=false;input.skill=input.ult=input.med=false;
      Object.assign(input.touch,{active:false,fire:false,nest:false,jx:0,jy:0});}
    async function config(){
      if(M.config)return M.config;
      if(M.configPromise)return M.configPromise;
      if(location.protocol==='file:')throw new Error('offline');
      M.configPromise=(async()=>{
        const r=await fetch('/api/rooms/config',{cache:'no-store',signal:AbortSignal.timeout(5000)}),c=await r.json();
        if(!r.ok||!c.enabled||typeof c.endpoint!=='string')throw new Error('unavailable');
        const u=new URL(c.endpoint);
        if(u.username||u.password||u.search||u.hash||u.pathname!=='/'||!(u.protocol==='https:'||(u.protocol==='http:'&&['localhost','127.0.0.1'].includes(u.hostname))))throw new Error('unavailable');
        M.config={endpoint:u.origin};return M.config;
      })();
      try{return await M.configPromise;}finally{M.configPromise=null;}
    }
    function resetLobby(){
      $('roomActions').hidden=!!M.session;$('roomWaiting').hidden=!M.session;
      $('roomCode').textContent=M.session?.code||'';$('roomStart').hidden=M.session?.slot!==0;
      $('roomStart').disabled=true;$('roomSeats').replaceChildren();
    }
    async function open(){
      o.closeStory();$('rooms').hidden=false;resetLobby();message('Two friends, one flock, six bots.');
      $('roomHero').value=o.hero();setTimeout(()=>$('roomClose').focus(),0);
      if(M.session)return;
      busy(true);
      try{await config();message('Create a room, or enter the code your friend gives you.');busy(false);}
      catch{message('Friend rooms need a connection. Solo play still works.');}
    }
    async function enter(join){
      o.audio();busy(true);message(join?'Joining your friend…':'Making your room…');
      try{
        const c=await config();const code=$('roomInput').value.toUpperCase().replace(/\s/g,'');
        if(join&&!/^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{8}$/.test(code))throw new Error('Enter the eight-character room code.');
        const r=await fetch(c.endpoint+'/v1/rooms'+(join?'/'+code+'/join':''),{method:'POST',headers:{'content-type':'application/json'},credentials:'omit',
          signal:AbortSignal.timeout(8000),body:JSON.stringify({hero:$('roomHero').value,hat:o.hat()})});
        const d=await r.json();if(!r.ok)throw new Error(ERRORS[d.error]||'The room is unavailable. Please try again.');
        if(!/^[a-f0-9]{64}$/.test(d.token)||!Number.isInteger(d.slot)||d.slot<0||d.slot>1)throw new Error('The room is unavailable.');
        M.session={code:d.code,token:d.token,slot:d.slot,endpoint:c.endpoint};store();M.seq=0;M.lastSeq=-1;M.phase='waiting';M.retrying=0;M.manual=false;
        resetLobby();connect();
      }catch(e){message(e.message.includes('fetch')||e.name==='TimeoutError'?'Could not reach friend rooms. Solo play still works.':e.message);busy(false);}
    }
    function lobby(m){
      M.phase=m.phase;const list=$('roomSeats');list.replaceChildren();
      m.seats.forEach((s,i)=>{const li=document.createElement('li');li.textContent=s?`${i===M.session?.slot?'You':'Friend'} · ${HEROES[s.hero]?.name||'Bird'} · ${s.connected?(s.away?'bot covering':'connected'):'connecting…'}`:(i===1?'Waiting for your friend…':'Host left');list.appendChild(li);});
      const ready=m.seats.length===2&&m.seats.every(s=>s?.connected&&!s.away);$('roomStart').disabled=!ready||m.phase!=='waiting';
      if(m.phase==='waiting')message(ready?(M.session.slot===0?'Your friend is here. Start when you are ready.':'Your friend will start the match.'):'Give your friend this room code.');
      if(view.g?.online){const peer=m.seats[1-M.session.slot];banner(!peer?.connected||peer.away?'A bot is covering your friend.':'Friend room · unranked');}
    }
    function receive(m){
      if(!M.session)return;
      if(m.type==='welcome'){M.seq=0;M.lastSeq=-1;M.retrying=0;message('Connected.');}
      else if(m.type==='lobby')lobby(m);
      else if(m.type==='init'||m.type==='state'){
        if(m.type==='state'&&m.seq<=M.lastSeq)return;
        if(m.type==='init'&&(!view.g?.online||view.g.seed!==m.seed)){
          o.begin(m.seed,m.heroes,M.session.slot);M.lerp=null;
        }
        const g=view.g;if(!g?.online)return;
        const from=g.players.map(p=>[p.x,p.y]);root.SkyRoomWire.apply(g,m.state,HEROES);
        const to=g.players.map(p=>[p.x,p.y]);
        M.lerp=m.type==='state'?{from,to,at:performance.now()}:null;
        g.players[M.session.slot].name='You';g.players[1-M.session.slot].name='Friend';
        view.hats=m.hats;M.lastSeq=m.seq;M.phase=g.over?'finished':'playing';
        $('rooms').hidden=true;banner(g.players[1-M.session.slot].isBot?'A bot is covering your friend.':'Friend room · unranked');
      }else if(m.type==='error'){
        const text=ERRORS[m.error]||'The room is unavailable. Please make a new one.';
        if(['server_restarted','server_interrupted','room_closed','room_expired'].includes(m.error))fail(text);
        else message(text);
      }
    }
    function connect(){
      if(!M.session||M.manual)return;
      const s=M.session,u=new URL(s.endpoint);u.protocol=u.protocol==='https:'?'wss:':'ws:';u.pathname='/v1/rooms/'+s.code+'/socket';
      const ws=new WebSocket(u,['skyclutch-v1','seat.'+s.token]);M.socket=ws;
      ws.onopen=()=>{
        if(M.socket!==ws)return;clearTimeout(M.retry);M.retry=null;M.retrying=0;
        clearInterval(M.heartbeat);M.heartbeat=setInterval(()=>send({type:'ping'}),15000);
        if(view.g?.online)send({type:'away',on:document.visibilityState==='hidden'||view.paused});
      };
      ws.onmessage=e=>{if(M.socket!==ws)return;try{receive(JSON.parse(e.data));}catch{fail('The room connection changed. Please make a new room.');}};
      ws.onerror=()=>{};
      ws.onclose=e=>{
        if(M.socket!==ws||M.manual)return;clearInterval(M.heartbeat);M.heartbeat=null;
        if(e.code===4004){fail('This seat was opened in another tab.');return;}
        if(e.code===4001||e.code===1008||e.code===1009){fail('The room is closed. Please make a new one.');return;}
        if(!M.retrying)M.retrying=Date.now();
        if(Date.now()-M.retrying>30000){fail('Could not reconnect. You can start a new room or play solo.');return;}
        message('Reconnecting…');banner('Reconnecting · a bot is covering you');
        M.retry=setTimeout(connect,Math.min(4000,500+Date.now()-M.retrying));
      };
    }
    function stop(){
      M.manual=true;clearTimeout(M.retry);clearInterval(M.heartbeat);M.retry=null;M.heartbeat=null;
      send({type:'leave'});try{M.socket?.close(1000,'Left room');}catch{}
      M.socket=null;M.session=null;M.phase='idle';M.lerp=null;store();clearControls();banner('');$('rooms').hidden=true;busy(false);
    }
    function fail(text){stop();if(view.g?.online)o.quit();resetLobby();$('rooms').hidden=false;message(text);setTimeout(()=>$('roomClose').focus(),0);}
    function dismiss(){stop();if(view.g?.online)o.quit();$('rooms').hidden=true;$('btnFriends').focus();}
    function again(){stop();o.quit();open();}
    function away(on){M.awayState=!!on;if(M.session){clearControls();send({type:'away',on:!!on});}}
    function frame(dt){
      const g=view.g;if(!M.session||!g?.online)return;
      const now=performance.now();
      if(M.lerp){const f=Math.max(0,Math.min(1,(now-M.lerp.at)/100));g.players.forEach((p,i)=>{
        // Teleports, falls, and respawns snap; walking interpolates between snapshots.
        const a=M.lerp.from[i],b=M.lerp.to[i];if(Math.hypot(a[0]-b[0],a[1]-b[1])<2){p.x=a[0]+(b[0]-a[0])*f;p.y=a[1]+(b[1]-a[1])*f;}
      });}
      if(now-M.lastSend<67||M.socket?.readyState!==1||M.socket.bufferedAmount>32768||g.over)return;
      M.lastSend=now;const blocked=view.paused||document.visibilityState==='hidden'||!$('settings').hidden;
      if(blocked){if(!M.awayState)away(true);return;}if(M.awayState)away(false);
      o.controls(g);const c=g.players[g.humanId].ctl;
      send({type:'input',seq:++M.seq,mx:c.mx,my:c.my,aim:c.aim,fire:c.fire,skill:c.skill,ult:c.ult,med:c.med,relocate:c.relocate});
      c.skill=c.ult=c.med=false;
    }
    async function boot(){
      let old;try{old=JSON.parse(sessionStorage.getItem(KEY)||'null');}catch{}
      const code=new URL(location.href).searchParams.get('room');if(code)$('roomInput').value=code.toUpperCase().replace(/\s/g,'').slice(0,8);
      if(!old)return;
      try{
        const c=await config();if(old.endpoint!==c.endpoint||!/^[a-f0-9]{64}$/.test(old.token)||!/^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{8}$/.test(old.code)||![0,1].includes(old.slot))throw new Error('invalid');
        M.session=old;M.manual=false;M.phase='waiting';$('rooms').hidden=false;resetLobby();connect();
      }catch{try{sessionStorage.removeItem(KEY);}catch{}}
    }
    for(const k of Object.keys(HEROES)){const opt=document.createElement('option');opt.value=k;opt.textContent=HEROES[k].name;$('roomHero').appendChild(opt);}
    $('btnFriends').addEventListener('click',open);$('roomClose').addEventListener('click',dismiss);
    $('roomCreate').addEventListener('click',()=>enter(false));$('roomJoin').addEventListener('click',()=>enter(true));
    $('roomInput').addEventListener('input',e=>e.target.value=e.target.value.toUpperCase().replace(/[^A-Z2-9]/g,'').slice(0,8));
    $('roomHero').addEventListener('change',()=>send({type:'hero',hero:$('roomHero').value}));
    $('roomStart').addEventListener('click',()=>{o.audio();send({type:'start'});});
    $('roomCopy').addEventListener('click',async()=>{if(!M.session)return;try{await navigator.clipboard.writeText(M.session.code);message('Code copied. Send it to your friend.');}catch{message('Select the room code above to copy it.');}});
    $('roomLeave').addEventListener('click',dismiss);
    document.addEventListener('visibilitychange',()=>{if(M.session&&view.g?.online)away(document.visibilityState==='hidden'||view.paused);});
    return Object.assign(M,{boot,open,stop,dismiss,again,away,frame,inspect(){return{code:M.session?.code||null,slot:M.session?.slot??null,phase:M.phase,seq:M.lastSeq};}});
  }
  root.SkyRooms=Object.freeze({create});
})(typeof globalThis==='object'?globalThis:this);
