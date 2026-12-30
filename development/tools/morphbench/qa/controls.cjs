"use strict";
// The native test checks both the original input and the controls emitted by
// the editor. An editor round trip must not turn "none" into inheritance.
const fs=require("node:fs"), path=require("node:path"), vm=require("node:vm");
const assert=require("node:assert/strict");
const {S,C,P}=vm.runInThisContext("(()=>{\n"+["slots","controls"].map(name=>
  fs.readFileSync(path.join(__dirname,"../addon",name+".js"),"utf8")).join("\n")+
  "\nreturn {S:Slots,C:SlotControls,P:SlotProject};})()");
const dev=path.resolve(__dirname,"../../..");
const resources=path.join(dev,"src/main/resources/SKSE/Plugins/BodySlots");
const layout=fs.readFileSync(path.join(resources,"player-slots.json"),"utf8");
const base=fs.readFileSync(path.join(resources,"player-controls.json"),"utf8");
const sample=fs.readFileSync(path.join(dev,"examples/player-controls.json"),"utf8");
const rows=[];
const json=x=>typeof x==="string" ? x : JSON.stringify(x);
const expected=ctrl=>{
  const row=map=>[map.holdMs,map.doubleTapMs,...["grip","trigger"].flatMap(button=>
    ["tap","doubleTap","hold","pull"].map(key=>map[button][key]))].join(" ");
  return {language:ctrl.language,bindings:Object.fromEntries([["*",row(ctrl.defaults)],
    ...Object.keys(ctrl.slots).map(id=>[id,row(C.effective(ctrl,id))])])};
};
function bad(doc){
  const text=json(doc);
  assert.throws(()=>C.read(text),Error,text.slice(0,122));
  rows.push({text,valid:false});
}
function good(doc){
  const text=json(doc), value=C.read(text);
  const out=C.write(value);
  assert.deepEqual(C.read(out),value);
  const result=expected(value);
  rows.push({text,valid:true,expected:result});
  if(out!==text)rows.push({text:out,valid:true,expected:result});
  return value;
}
const std=good(base), demo=good(sample);
assert.deepEqual(std,JSON.parse(base));
assert.deepEqual(good({version:1}),std);
assert.deepEqual(C.effective(demo,"waist.left").trigger,{tap:"inspect",doubleTap:"stow",hold:"edit",pull:"equip"});
assert.equal(C.effective(demo,"waist.right").holdMs,700);
for(const button of C.buttons)for(const gesture of C.gestures)
  for(const action of ["stow","draw","equip","edit","inspect","none","handler","paste",false,0,null]){
    const map={[button]:{[gesture]:action}};
    const allowed=C.choices(button,gesture).includes(action);
    const verify=allowed?good:bad;
    verify({version:1,defaults:map});
    verify({version:1,slots:{test:map}});
    if(!allowed)assert.throws(()=>C.set(std,"test",button,action,gesture));
  }
for(const key of ["holdMs","doubleTapMs"]){
  for(const value of [0,-1,15001,600.2,"700",false,null,{},[]])bad({version:1,defaults:{[key]:value}});
  for(const value of [1,15000])good({version:1,slots:{test:{[key]:value}}});
  for(const value of ["2.0","1e3"])bad('{"version":1,"slots":{"left":{"'+key+'":'+value+'}}}');
}
for(const doc of [null,[],{},1,{version:2},{version:1,future:true},{version:1,language:"de"},
  {version:1,language:null},{version:1,defaults:null},{version:1,slots:[]},{version:1,slots:null},
  '{"version":1,"version":1}','{"version":1.0}',
  '{"version":1,"slots":{"a":{},"\\u0061":{}}}',
  '{"version":1,"defaults":{"grip":{"tap":"equip","tap":"none"}}}',
  ' '.repeat(131072)+'{"version":1}'])bad(doc);
for(const item of [false,null,[],{long:3},{grip:"equip"},{grip:[]},{trigger:{holdMs:9}},
  {grip:{future:"edit"}},{trigger:{tap:{}}}])bad({version:1,slots:{a:item}});
for(const key of ["","x".repeat(64),"Upper arm","рука","a\n","a:","a\u0000b"])
  bad({version:1,slots:{[key]:{}}});
const many=n=>Object.fromEntries(Array.from({length:n},(_,i)=>["row/"+i,std.defaults]));
good({version:1,language:"ru",slots:many(48)});
bad({version:1,slots:many(49)});
good({version:1,language:"en",slots:{"x":{},"X":{},"holdMs":{},"doubleTapMs":{},["x".repeat(63)]:{}}});
const initial=P.load(P.empty(),[layout,sample]);
assert.deepEqual(P.load(P.empty(),[sample,layout]),initial);
const fileNames=["player-slots.json","player-controls.json"];
assert.deepEqual(P.load(P.empty(),[layout,sample],fileNames),initial);
assert.deepEqual(P.load(P.empty(),[sample,layout],["PLAYER-CONTROLS (3).json","player-slots.json"]),initial);
assert.deepEqual(P.load(P.empty(),[sample,layout],["mine.json","left.json"]),initial);
assert.deepEqual(P.load(P.load(P.empty(),[layout]),[sample]),initial);
assert.deepEqual(P.load(initial,[layout]),initial);
assert.deepEqual(P.restore(JSON.parse(layout)),P.load(P.empty(),[layout]));
assert.deepEqual(P.restore(JSON.parse(JSON.stringify(P.draft(initial)))),initial);
assert.throws(()=>P.restore({version:3,...initial}));
const snapshot=JSON.stringify(initial);
for(const texts of [[],[layout,layout],[base,sample],[layout,base,sample],[layout,"{"],
    [layout,'{"version":1,"slots":{"absent":{"grip":{"tap":"inspect"}}}}']])
  assert.throws(()=>P.load(initial,texts));
assert.throws(()=>P.load(initial,[sample,layout],fileNames));
assert.throws(()=>P.load(initial,['{"version":1,"slots":[]}'],["player-controls.json"]));
assert.throws(()=>P.load(initial,['{"version":1,"slots":{}}'],["player-slots.json"]));
assert.throws(()=>P.load(initial,['{"version":1}'],["player-slots (12).json"]));
assert.throws(()=>P.rename(initial,0,"waist.right"));
assert.throws(()=>P.rename(initial,0,"?"));
assert.equal(JSON.stringify(initial),snapshot);
let project=P.rename(initial,0,"belt");
assert.deepEqual(project.controls.slots.belt,demo.slots["waist.left"]);
assert(!("waist.left" in project.controls.slots));
project=P.append(project,{...project.layout.slots[0],id:"copy"},"belt");
assert.deepEqual(project.controls.slots.copy,project.controls.slots.belt);
assert.notEqual(project.controls.slots.copy.trigger,project.controls.slots.belt.trigger);
project.controls=C.set(project.controls,"copy","trigger","none","doubleTap");
assert.equal(C.effective(project.controls,"copy").trigger.doubleTap,"none");
assert.equal(C.effective(project.controls,"belt").trigger.doubleTap,"stow");
project=P.remove(project,0);
assert(!Object.hasOwn(project.controls.slots,"belt"));
assert(!Object.hasOwn(P.load(project,[layout]).controls.slots,"copy"));
for(const key of ["__proto__","constructor","toString","version","holdMs"]){
  let p=P.append(P.empty(),S.defaults(key));
  assert.deepEqual(C.effective(p.controls,key),std.defaults);
  p.controls=C.set(p.controls,key,"grip","inspect","hold");
  assert.equal(C.effective(p.controls,key).grip.hold,"inspect");
  assert.deepEqual(P.load(P.empty(),Object.values(P.files(p))),p);
  good(P.files(p)["player-controls.json"]);
  assert.deepEqual(P.remove(p,0),P.empty());
}
const inherited=good({version:1,defaults:{trigger:{tap:"equip",pull:"inspect"},holdMs:800},slots:{slot:{grip:{hold:"draw"}}}});
let custom=C.set(inherited,"slot","trigger","none","tap");
assert.equal(C.effective(custom,"slot").trigger.tap,"none");
assert.equal(C.effective(custom,"slot").trigger.pull,"inspect");
custom=C.set(custom,"slot","holdMs",1250);
assert.equal(C.effective(custom,"slot").holdMs,1250);
assert.deepEqual(C.set(C.set(custom,"slot","trigger","","tap"),"slot","holdMs",""),inherited);
good(custom);
const full=P.load(P.empty(),[json({version:1,slots:Object.keys(many(48)).map(S.defaults)}),
  json({version:1,slots:many(48)})]);
assert.equal(Object.keys(P.rename(full,0,"new-key").controls.slots).length,48);
assert.throws(()=>P.append(full,S.defaults("slot.49")));
assert(Buffer.byteLength(JSON.stringify(P.draft(full)))<65536);
for(const doc of [P.empty(),initial,project,full]){
  const files=P.files(doc),zip=P.archive(doc);
  assert.deepEqual(zip.entries.map(e=>e.path),["SKSE/Plugins/BodySlots/player-slots.json","SKSE/Plugins/BodySlots/player-controls.json"]);
  for(const e of zip.entries)assert.equal(Buffer.from(e.data).toString(),files[e.path.split("/").pop()]);
  assert.deepEqual(P.load(P.empty(),Object.values(files)),doc);
  assert.deepEqual(Object.keys(JSON.parse(files["player-slots.json"])),["version","slots"]);
  good(files["player-controls.json"]);
}
async function fileSelection(){
  const files=[new File([layout],fileNames[0]),new File([sample],fileNames[1])];
  const read=async(selection,project=P.empty())=>{
    const {texts,names}=await S.readFiles(selection);
    return P.load(project,texts,names);
  };
  assert.deepEqual(await read(files),initial);
  assert.deepEqual(await read(files.slice().reverse()),initial);
  assert.deepEqual(await read([files[1]],await read([files[0]])),initial);
  assert.deepEqual(await read([new File(["\ufeff",layout],fileNames[0]),files[1]]),initial);
  await assert.rejects(read([new File([layout],fileNames[1])],initial),/player-controls/);
  await assert.rejects(read([files[0],new File([new Uint8Array([0xff])],fileNames[1])],initial),/UTF-8/);
  await assert.rejects(read([new File([" ".repeat(131073)],fileNames[1])],initial),/слишком большой/);
  await assert.rejects(read([...files,files[0]],initial),/пару JSON/);
  assert.equal(JSON.stringify(initial),snapshot);
  const exported=process.argv.indexOf("--exports");
  if(exported<0)return;
  const directory=process.argv[exported+1];
  const actual=fileNames.map(name=>new File([fs.readFileSync(path.join(directory,name))],name));
  const again=P.files(await read(actual.slice().reverse()));
  for(const file of actual)
    assert.deepEqual(Buffer.from(again[file.name]),Buffer.from(await file.arrayBuffer()),file.name+" changed on reimport");
  const value=C.read(again[fileNames[1]]);
  const slots=S.read(again[fileNames[0]]).slots;
  const identity=S.frame([[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]);
  return {
    controls:{text:again[fileNames[1]],valid:true,expected:expected(value)},
    layout:{text:again[fileNames[0]],valid:true,expected:slots.map(s=>{
      const {center,radius}=S.place(s,identity);
      return [s.id,...center,radius];
    })}
  };
}
fileSelection().then(exported=>{
  if(exported){process.stdout.write(JSON.stringify(exported));return;}
  if(process.argv.includes("--cases"))process.stdout.write(JSON.stringify(rows));
  else console.log(rows.length+" controls cases, 8 gestures, inheritance, IDs, drafts, paired import and MO2 ZIP OK");
}).catch(e=>{console.error(e);process.exitCode=1});
