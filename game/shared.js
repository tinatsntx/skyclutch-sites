/* Skyclutch shared rules: loaded by the client (<script src="shared.js">) and imported by the server.
   One source of truth for the daily seed, score, XP, levels, cosmetics and plausibility caps.
   Plain script, no dependencies. Exposes globalThis.SkyShared (and module.exports under CommonJS). */
(function(root){
'use strict';
const VERSION='3.1.0';
const HERO_KEYS=['guardian','ranger','striker','mender'];
const MODES=['daily','quick'];

/* ---------- daily challenge ---------- */
function utcDate(d){d=d||new Date();return d.toISOString().slice(0,10);}
function validDate(s){if(typeof s!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(s))return false;const d=new Date(s+'T00:00:00Z');return !isNaN(d)&&utcDate(d)===s;}
// FNV-1a over a fixed prefix + the UTC date; never 0 (the game treats 0 as "random").
function dailySeed(date){
  const s='skyclutch-daily-'+date;let h=0x811c9dc5;
  for(let i=0;i<s.length;i++){h^=s.charCodeAt(i);h=Math.imul(h,0x01000193);}
  return (h>>>0)||1;
}

/* ---------- score ---------- */
const PLACE_POINTS={1:100,2:60,3:35,4:15};
const EGG_POINTS=15,KILL_POINTS=10;
function placePoints(place){return PLACE_POINTS[place]||0;}
// placement = team finish (1 is best), eggs = eggs this player banked at the nest, kills = pops.
function score(m){return placePoints(m.placement|0)+EGG_POINTS*(m.eggs|0)+KILL_POINTS*(m.kills|0);}

/* ---------- plausibility caps (anti-cheat for a small test) ---------- */
const CAPS={teams:4,maxKills:30,maxEggs:25,minDuration:5,maxDuration:250};
// Per-match ceilings scale with time played (bots peak near 6 pops/min; this allows 10).
function killCap(duration){return Math.min(CAPS.maxKills,3+Math.floor(duration/6));}
function eggCap(duration){return Math.min(CAPS.maxEggs,2+Math.floor(duration/12));}
function validateMatch(m){
  const e=[];const int=v=>Number.isInteger(v);
  if(!m||typeof m!=='object')return{ok:false,errors:['body']};
  if(MODES.indexOf(m.mode)<0)e.push('mode');
  if(!int(m.seed)||m.seed<1||m.seed>0xffffffff)e.push('seed');
  if(m.mode==='daily'&&validDate(m.date)&&m.seed!==dailySeed(m.date))e.push('seed');
  if(m.mode==='daily'&&!validDate(m.date))e.push('date');
  if(HERO_KEYS.indexOf(m.hero)<0)e.push('hero');
  if(!int(m.placement)||m.placement<1||m.placement>CAPS.teams)e.push('placement');
  if(!int(m.eggs)||m.eggs<0||m.eggs>CAPS.maxEggs)e.push('eggs');
  if(!int(m.kills)||m.kills<0||m.kills>CAPS.maxKills)e.push('kills');
  if(typeof m.duration!=='number'||!isFinite(m.duration)||m.duration<CAPS.minDuration||m.duration>CAPS.maxDuration)e.push('duration');
  else{if(int(m.kills)&&m.kills>killCap(m.duration))e.push('kills');if(int(m.eggs)&&m.eggs>eggCap(m.duration))e.push('eggs');}
  if(typeof m.version!=='string'||m.version.length>20)e.push('version');
  return{ok:e.length===0,errors:e};
}

/* ---------- XP and levels ---------- */
const DAILY_BONUS=25,MAX_LEVEL=30;
// firstDaily: this is the player's counted daily attempt for the date.
function xpForMatch(m,firstDaily){return 10+Math.round(score(m)/5)+(m.mode==='daily'&&firstDaily?DAILY_BONUS:0);}
function xpForLevel(L){return 50*(L-1)*L;}
function levelForXp(xp){let L=1;while(L<MAX_LEVEL&&xp>=xpForLevel(L+1))L++;return L;}

/* ---------- cosmetics (earned by milestones, never bought) ---------- */
// stats: {level, wins, matches, dailyDays}. dailyDays = distinct UTC days with a daily match.
const COSMETICS=[
  {id:'nest_classic',kind:'nest',name:'Classic nest',color:'#c8a46a',rule:null},
  {id:'nest_moss',kind:'nest',name:'Moss nest',color:'#6fbf5b',rule:{level:2}},
  {id:'nest_ember',kind:'nest',name:'Ember nest',color:'#ef6f4f',rule:{level:4}},
  {id:'nest_frost',kind:'nest',name:'Frost nest',color:'#bfe6ff',rule:{level:6}},
  {id:'nest_gold',kind:'nest',name:'Gold nest',color:'#f4c542',rule:{wins:5}},
  {id:'trail_none',kind:'trail',name:'No trail',color:null,rule:null},
  {id:'trail_sky',kind:'trail',name:'Sky trail',color:'#4cc9f0',rule:{level:3}},
  {id:'trail_coral',kind:'trail',name:'Coral trail',color:'#ff8fab',rule:{wins:1}},
  {id:'trail_aurora',kind:'trail',name:'Aurora trail',color:'#b388eb',rule:{dailyDays:3}},
  {id:'trail_gold',kind:'trail',name:'Gold trail',color:'#f4c542',rule:{level:8}}
];
const DEFAULT_EQUIPPED={nest:'nest_classic',trail:'trail_none'};
function ruleMet(r,s){if(!r)return true;for(const k in r)if(!((s[k]|0)>=r[k]))return false;return true;}
function unlocksFor(s){return COSMETICS.filter(c=>ruleMet(c.rule,s||{})).map(c=>c.id);}
function newlyUnlocked(before,after){const b=new Set(unlocksFor(before));return unlocksFor(after).filter(id=>!b.has(id));}
function cosmetic(id){return COSMETICS.find(c=>c.id===id)||null;}
function validEquip(eq,owned){
  if(!eq||typeof eq!=='object')return false;const own=new Set(owned);
  for(const kind of ['nest','trail']){const c=cosmetic(eq[kind]);if(!c||c.kind!==kind||!own.has(c.id))return false;}
  return true;
}

/* ---------- callsign ---------- */
// Public test with no moderators: callsigns are built from curated words, never free text.
// Valid: "Adjective Noun", "Adjective Noun N" (N 2–99), or a generated "Pilot-xxxxxxxxxx".
const CALL_ADJ=['Swift','Brave','Clever','Lucky','Sunny','Mighty','Quiet','Bold','Nimble','Rapid','Cosmic','Golden','Silver','Misty','Stormy','Frosty','Blazing','Gentle','Jolly','Steady','Wild','Bright','Daring','Plucky'];
const CALL_NOUN=['Falcon','Otter','Comet','Badger','Sparrow','Panda','Tiger','Heron','Fox','Lynx','Puffin','Raven','Gecko','Koala','Marten','Osprey','Pebble','Acorn','Breeze','Ember','Glacier','Meteor','Nimbus','Willow'];
function validCallsign(s){
  if(typeof s!=='string')return false;
  if(/^Pilot-[0-9a-f]{10}$/.test(s))return true;
  const w=s.split(' ');if(w.length<2||w.length>3)return false;
  if(CALL_ADJ.indexOf(w[0])<0||CALL_NOUN.indexOf(w[1])<0)return false;
  return w.length===2||/^([2-9]|[1-9][0-9])$/.test(w[2]);
}

const api={VERSION,HERO_KEYS,MODES,utcDate,validDate,dailySeed,PLACE_POINTS,EGG_POINTS,KILL_POINTS,placePoints,score,
  CAPS,killCap,eggCap,validateMatch,DAILY_BONUS,MAX_LEVEL,xpForMatch,xpForLevel,levelForXp,
  COSMETICS,DEFAULT_EQUIPPED,unlocksFor,newlyUnlocked,cosmetic,validEquip,CALL_ADJ,CALL_NOUN,validCallsign};
if(typeof module==='object'&&module&&module.exports)module.exports=api;
root.SkyShared=api;
})(typeof globalThis!=='undefined'?globalThis:this);
