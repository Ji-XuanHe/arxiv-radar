#!/usr/bin/env node
import {spawn} from 'node:child_process';
import {mkdir, writeFile, mkdtemp, rm} from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
const url=process.argv[2]||'http://127.0.0.1:8875/';
const chrome=process.env.CHROME;if(!chrome)throw Error('Set CHROME to a Chromium headless executable');
const output=path.resolve('.qa');await mkdir(output,{recursive:true});
const profile=await mkdtemp(path.join(output,'chrome-'));
const child=spawn(chrome,['--headless=new','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-gpu','--single-process','--in-process-gpu',`--user-data-dir=${profile}`,'--remote-debugging-pipe','about:blank'],{stdio:['ignore','ignore','pipe','pipe','pipe']});
let log='',buffer='',next=0,session,closed=false,intercept;const pending=new Map(),events=[];
child.stderr.on('data',b=>{log+=b;});
child.on('exit',code=>{closed=true;for(const x of pending.values())x.reject(new Error('Chrome exited '+code+'\n'+log.slice(-1500)));pending.clear();});
child.stdio[4].on('data',b=>{
  buffer+=b.toString();let at;
  while((at=buffer.indexOf('\0'))>=0){
    const msg=JSON.parse(buffer.slice(0,at));buffer=buffer.slice(at+1);
    if(msg.id){const p=pending.get(msg.id);if(p){pending.delete(msg.id);msg.error?p.reject(new Error(JSON.stringify(msg.error))):p.resolve(msg.result);}}
    else {events.push(msg);if(msg.method==='Fetch.requestPaused'&&intercept)intercept(msg).catch(error=>console.error(error));}
  }
});
function send(method,params={},sid=session) {
  return new Promise((resolve,reject)=>{const id=++next;pending.set(id,{resolve,reject});child.stdio[3].write(JSON.stringify({id,method,params,...(sid?{sessionId:sid}:{})})+'\0');});
}
async function js(expression) { const r=await send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value; }
async function waitFor(expression) {
  for(let i=0;i<300;i++){if(await js(expression))return;await new Promise(r=>setTimeout(r,30));}
  throw Error('Timed out: '+expression);
}

async function screenshot(name){await js(`Promise.all(document.getAnimations().map(a=>a.finished.catch(()=>{})))`);const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});await writeFile(path.join(output,name+'.png'),Buffer.from(shot.data,'base64'));}
async function navigate(hash,ready){await js(`location.hash=${JSON.stringify(hash)}`);await waitFor(`document.documentElement?.dataset.ready===${JSON.stringify(ready)}`);}
async function visibleImages(){await js(`(async()=>{const imgs=[...document.images].filter(i=>{const r=i.getBoundingClientRect();return r.top<innerHeight&&r.bottom>0});await Promise.all(imgs.map(i=>i.decode()));})()`);}
try {
 const targets=await send('Target.getTargets',{},null);
 const target=targets.targetInfos.find(x=>x.type==='page');
 const attached=await send('Target.attachToTarget',{targetId:target.targetId,flatten:true},null);session=attached.sessionId;
 await send('Page.enable');await send('Runtime.enable');await send('Network.enable');
 await send('Emulation.setDeviceMetricsOverride',{width:1512,height:982,deviceScaleFactor:1,mobile:false});
 await send('Page.navigate',{url});
 await waitFor(`Boolean(document.documentElement?.dataset.ready)`);
 const latest=await js('window.RADAR_INDEX.weeks[0].week');
 const counts=await js('({issues:window.RADAR_INDEX.weeks.length,papers:window.RADAR_INDEX.search.length,latest:window.RADAR_INDEX.weeks[0].picked})');
 assert.equal(await js('document.querySelectorAll("article.paper").length'),counts.latest);
 await visibleImages();await screenshot('desktop');
 assert(counts.papers>0);
 assert(counts.issues>0);
 await js(`document.querySelector('.paper-title-btn').click()`);
 await waitFor(`document.querySelector('#paperDialog').open`);
 assert(await js(`document.querySelector('#detailTitle').textContent.length>0`));
 await visibleImages();
 await js(`document.querySelector('#paperDialog [data-close]').click();document.querySelector('.star-button').click()`);
 await navigate('#reading','reading');
 assert(await js(`document.querySelectorAll('.gallery-card, .paper-card, article').length>0 || document.querySelector('#content').textContent.includes('ControlEarth')`));
 await navigate('#map','map');assert(await js(`window.RADAR_MAP.domains.length===14`));
 await navigate('#map/spectral','map');assert(await js(`document.querySelectorAll('.route-card').length>0`));
 await navigate('#gallery','gallery');await visibleImages();
 assert(await js(`document.querySelectorAll('.gallery .paper-card').length>0`));
 await js(`document.querySelector('#searchOpen').click();const input=document.querySelector('#searchInput');input.value='ControlEarth';input.dispatchEvent(new Event('input',{bubbles:true}));`);
 await waitFor(`document.querySelectorAll('.search-result').length>0`);
 await js(`document.querySelector('#searchDialog [data-close]').click()`);
 await navigate('#'+latest,latest);
 await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
 await visibleImages();
 assert(await js(`document.documentElement.scrollWidth<=innerWidth+1`),'mobile width');
 await screenshot('mobile');
 assert(await js(`document.querySelector('.sidebar').getBoundingClientRect().right<=1`),'mobile navigation closes');
 const errors=events.filter(x=>x.method==='Runtime.exceptionThrown');
 assert.equal(errors.length,0,JSON.stringify(errors));
 const failed=events.filter(x=>x.method==='Network.responseReceived'&&x.params.response.status>=400);
 assert.equal(failed.length,0,JSON.stringify(failed.map(x=>[x.params.response.url,x.params.response.status])));
 console.log(JSON.stringify({url,...counts,checks:['issue','images','detail','favorite','reading','map','route','gallery','search','mobile','no browser exceptions','no HTTP errors']},null,2));
} finally {child.kill();await new Promise(r=>child.once('exit',r));await rm(profile,{recursive:true,force:true});}
