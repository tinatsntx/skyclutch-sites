// Run network tests against a fresh local Durable Objects database each time.
import {spawn,spawnSync} from 'node:child_process';
import {createServer} from 'node:net';
import {mkdir} from 'node:fs/promises';
import {setTimeout as sleep} from 'node:timers/promises';
const server=createServer();await new Promise(r=>server.listen(0,'127.0.0.1',r));
const port=server.address().port;await new Promise(r=>server.close(r));
const origin='http://127.0.0.1:8787',base='http://127.0.0.1:'+port;
const dir='tests/out/rooms-'+Date.now();await mkdir(dir,{recursive:true});
const worker=spawn(process.execPath,['node_modules/wrangler/bin/wrangler.js','dev','--config','multiplayer/wrangler.jsonc','--ip','127.0.0.1','--port',String(port),'--var','SITE_ORIGIN:'+origin,'--persist-to',dir],{stdio:['ignore','pipe','pipe'],windowsHide:true});
let log='';worker.stdout.on('data',d=>log+=d);worker.stderr.on('data',d=>log+=d);
try{
  let ready=false;
  for(let i=0;i<150;i++){try{if((await fetch(base+'/health',{signal:AbortSignal.timeout(500)})).ok){ready=true;break;}}catch{}if(worker.exitCode!==null)break;await sleep(200);}
  if(!ready)throw new Error('Local rooms runtime did not start: '+log);
  const tests=spawn(process.execPath,['--test','tests/rooms_test.mjs'],{stdio:'inherit',env:{...process.env,ROOMS_TEST_URL:base,ROOMS_TEST_ORIGIN:origin},windowsHide:true});
  process.exitCode=await new Promise((resolve,reject)=>{tests.on('exit',code=>resolve(code??1));tests.on('error',reject);});
}finally{
  if(process.platform==='win32')spawnSync('taskkill',['/pid',String(worker.pid),'/T','/F'],{stdio:'ignore',windowsHide:true});
  else worker.kill('SIGTERM');
}
