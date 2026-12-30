// Exercise the release in a private, disposable browser and a private MorphBench instance.
import {spawn} from 'node:child_process';
import fs from 'node:fs/promises';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {strict as assert} from 'node:assert';
const [url,container,chromeExe,own,test]=process.argv.slice(2);
const mode=path.join(container,"browser");
const chrome=spawn(chromeExe,[
  '--headless=new','--no-first-run','--no-default-browser-check','--disable-extensions','--disable-sync',
  '--disable-component-update','--disable-background-networking','--disable-default-apps','--disable-breakpad',
  '--user-data-dir='+mode,'--remote-debugging-port=0','--remote-debugging-address=127.0.0.1',
  '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost','--proxy-server=http://127.0.0.1:1',
  '--window-size=1550,1170','--force-device-scale-factor=1','about:blank'
],{windowsHide:true,stdio:'ignore'});
let ws,call,main,child,screen;
async function waitFor(fn,t=10000) {
  const start=Date.now();let last;
  while(Date.now()-start<t) {
    try { const x=await fn(); if(x)return x }catch(e){last=e}
    await delay(85);
  }
  throw last||Error('Timeout: '+String(fn).slice(0,110));
}
try {
  const [port,resource]=(await waitFor(()=>fs.readFile(path.join(mode,'DevToolsActivePort'),'utf8'))).trim().split(/\r?\n/);
  ws=new WebSocket('ws://127.0.0.1:'+port+resource);
  await new Promise((ok,no)=>{ws.onopen=ok;ws.onerror=no});
  let n=0; const pending=new Map(),contexts=[],errors=[];
  call=(method,params={},sessionId)=>new Promise((resolve,reject)=>{
    const id=++n;pending.set(id,{resolve,reject});ws.send(JSON.stringify({id,sessionId,method,params}));
  });
  ws.onmessage=e=>{
    const {id,result,error,method,params,sessionId}=JSON.parse(e.data);
    if(id&&pending.has(id)){
      const q=pending.get(id);pending.delete(id);error?q.reject(Error(error.message)):q.resolve(result);
    } else if(method==='Runtime.executionContextCreated'&&params.context.auxData?.isDefault) {
      contexts.push([sessionId,params.context.id]);
    } else if(method==='Target.attachedToTarget'&&params.targetInfo.type==='iframe') {
      call('Runtime.enable',{},params.sessionId);
    } else if(method==='Runtime.exceptionThrown')errors.push(params.exceptionDetails.exception?.description||params.exceptionDetails.text);
  };
  const {targetInfos}=await call('Target.getTargets');
  const page=targetInfos.find(t=>t.type==='page');
  const {sessionId:sess}=await call('Target.attachToTarget',{targetId:page.targetId,flatten:true});
  const cmd=(m,p={})=>call(m,p,sess);
  await cmd("Page.enable");await cmd('Runtime.enable');
  await cmd("Target.setAutoAttach",{autoAttach:true,waitForDebuggerOnStart:false,flatten:true});
  await call('Browser.setDownloadBehavior',{behavior:'allow',downloadPath:container});
  const ev=async(expression,context,returnByValue=true)=>{
    const value=await call('Runtime.evaluate',{expression,contextId:context?.[1],returnByValue,awaitPromise:true,userGesture:true},context?.[0]||sess);
    if(value.exceptionDetails)throw Error(value.exceptionDetails.exception?.description||value.exceptionDetails.text);
    return returnByValue?value.result.value:value.result;
  };
  main=expr=>ev(expr);
  screen=async(name)=>fs.writeFile(path.join(test,name+'.png'),Buffer.from((await cmd('Page.captureScreenshot',{format:'png'})).data,'base64'));
  await cmd('Page.navigate',{url});
  await waitFor(()=>main('!!document.querySelector("#addon-tab-vrif-player-slots")'));
  await main('document.querySelector("#addon-tab-vrif-player-slots").click()');
  const ctx=await waitFor(async()=>{for(const c of contexts){try{if(await ev('!!document.querySelector("#loadRig")',c))return c}catch{}}});
  child=expr=>ev(expr,ctx);
  const file=async(id,...inputs)=>{
    const {objectId}=await ev('document.getElementById('+JSON.stringify(id)+')',ctx,false);
    await call('DOM.setFileInputFiles',{objectId,files:inputs.map(f=>path.resolve(f))},ctx[0]);
  };
  await waitFor(()=>child('!document.querySelector("#refresh").disabled'));
  const host=await child('MorphbenchAddon.connect()');
  assert.ok(host.capabilities.includes('exports.prepareZip'));
  const sample=JSON.parse(await fs.readFile(own,'utf8'));
  await file('file',own);await waitFor(()=>child('document.querySelector("#select").length===4'));
  if(host.capabilities.includes("scene.skeleton")){
    assert.equal(await child('document.querySelector("#loadRig").hidden'),true);
  }else{
    await waitFor(()=>child('!document.querySelector("#loadRig").disabled'));
    await waitFor(()=>child('document.querySelector("#contact").textContent.includes("Нет точной матрицы")'));
    await file('rig',path.join(container,'vr.anchors.json'));
  }
  const reference=JSON.parse(await fs.readFile(path.join(container,'vr.anchors.json'),'utf8'));
  await waitFor(()=>child('document.querySelector("#source").textContent.includes('+JSON.stringify(reference.sha256.slice(0,10))+')'));
  await waitFor(()=>child('document.querySelector("#place").textContent.includes("Центр")'));
  await delay(230);
  const text=selector=>child('document.querySelector('+JSON.stringify(selector)+').textContent');
  const click=selector=>child('document.querySelector('+JSON.stringify(selector)+').click()');
  const set=async(k,v)=>child('(()=>{const e=document.getElementById('+JSON.stringify(k)+');e.value='+JSON.stringify(v)+';e.dispatchEvent(new Event("change",{bubbles:true}))})()');
  await screen('mounted');
  console.log(await text('#source'),await text('#place'));
  await click('#copy');await waitFor(()=>child('document.querySelector("#contact").textContent.includes("waist.left")'));
  await click('#undo');assert.equal(await child('document.querySelector("#select").length'),4);
  await set('radius','60');assert.equal(await child('document.querySelector("#radius").valueAsNumber'),8);
  await set('id','waist.right');assert.equal(await child('document.querySelector("#id").value'),'waist.left');
  await set('position0','-12.5');await set('rotation2','90');await set('regionCenter0','2');
  const ownActions={grip:{tap:"inspect",doubleTap:"equip",hold:"draw",pull:"equip"},
    trigger:{tap:"stow",doubleTap:"inspect",hold:"edit",pull:"inspect"},holdMs:725,doubleTapMs:275};
  await click('#actionsTab');
  for(const button of ['grip','trigger'])for(const [key,value] of Object.entries(ownActions[button]))
    await set(button+"-"+key,value);
  for(const key of ['holdMs','doubleTapMs'])await set(key,String(ownActions[key]));
  assert.equal(await text('#assigned'),'Назначено 8 из 8');
  await click('#copy');await click('#resetActions');assert.equal(await text('#assigned'),'Назначено 3 из 8');
  await click('#undo');assert.equal(await text('#assigned'),'Назначено 8 из 8');
  await click('#undo');assert.equal(await child('document.querySelector("#select").length'),4);
  await screen('actions');
  await click('#save');await waitFor(async()=>(await text('#notice')).includes('Черновик'));
  const data=await child('MorphbenchAddon.request("state.get")');
  assert.equal(data.value.layout.slots[0].position[0],-12.5);assert.equal(data.value.layout.slots[0].rotation[2],90);
  assert.equal(data.value.layout.slots[0].regionCenter[0],2);
  assert.equal(data.value.version,2);
  assert.deepEqual(data.value.controls.slots,{'waist.left':ownActions});
  await click('#layoutTab');
  await click('#export');await waitFor(async()=>(await text('#notice')).includes('Нажмите'));
  async function download(name) {
    await waitFor(()=>main('document.querySelector(".addon-export-controls")?.textContent.includes('+JSON.stringify(name)+')'));
    const {x,y}=await main('(()=>{let b=document.querySelector(".addon-export-controls button");b.scrollIntoView({block:"center"}); const r=b.getBoundingClientRect();return{x:r.x+r.width/2,y:r.y+r.height/2}})()');
    for(const type of ["mouseMoved","mousePressed","mouseReleased"])await cmd('Input.dispatchMouseEvent',{type,x,y,button:'left',clickCount:1});
    const bytes=await waitFor(()=>fs.readFile(path.join(container,name)));
    await fs.writeFile(path.join(test,name),bytes);
    return bytes;
  }
  await screen('edited');
  const result=await download('player-slots.json');
  assert.deepEqual(JSON.parse(result),data.value.layout);
  await click('#exportControls');
  assert.deepEqual(JSON.parse(await download('player-controls.json')),data.value.controls);
  await click('#zip');
  await download('VRIF-Player-Slots.zip');
  await click('#actionsTab');await click('#resetActions');
  await file('file',path.join(test,'player-controls.json'),path.join(test,'player-slots.json'));
  await waitFor(async()=>(await text('#notice')).includes('Открыт'));
  assert.equal(await text('#assigned'),'Назначено 8 из 8');
  await click('#layoutTab');
  assert.equal(await child('document.querySelector("#regionCenter0").valueAsNumber'),2);
  await set('anchor','NPC L Hand [LHnd]');
  for(const k of ['position0','position1','position2','regionCenter0'])await set(k,'0');
  await click('#focus');
  await waitFor(()=>child('document.querySelector("#contact").textContent.match(/сфере — [1-9]/)?.[0]'));
  console.log('hand sample',await text('#contact'));
  await screen('hand');
  assert.deepEqual(errors,[]);
  console.log('SDK OK',host.apiVersion,sample.slots.length);
} catch(e) {
  if(child)console.error('frame',await child('document.body.innerText.slice(0,430)').catch(String));
  if(main)console.error('host',await main('document.body.innerText.slice(0,180)').catch(String));
  if(screen)await screen('failed').catch(()=>null);
  throw e;
} finally {
  if(ws?.readyState===1){await call('Browser.close').catch(()=>{});ws.close()}
  await waitFor(()=>chrome.exitCode!==null,4000).catch(()=>{if(chrome.exitCode===null)chrome.kill()});
}
