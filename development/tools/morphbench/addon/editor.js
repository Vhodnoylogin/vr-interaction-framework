"use strict";
(() => {
  const $=id=>document.getElementById(id), sdk=window.MorphbenchAddon;
  let cfg={version:1,slots:[]},index=0,bones=new Map(),meshes=[],supplement,scene,reader,connection,timer;
  let pending=false,timeline=[{data:JSON.stringify(cfg),index}],cursor=0;
  const current=()=>cfg.slots[index];
  const note=(msg="",error=false)=>{const p=$("notice");p.textContent=msg;p.hidden=!msg;p.dataset.error=String(error)};
  const task=fn=>async()=>{try{await fn()}catch(e){note(e.message||String(e),true)}};
  const choose=(i)=>{index=i;timeline[cursor].index=i;render()};
  const view=slotView($("canvas"),(k,v)=>{if(!current())return;current()[k]=v;fields();preview()},choose,()=>record());
  const typeNames=["Оружие","Щит","Факел","Зелья","Еда","Инструмент","Прочее"];
  function preview(reset=false){view.set(cfg.slots,index,bones,meshes,reset)}
  const vectors=[["position","Позиция",200],["rotation","Углы, °",360],["regionCenter","Центр",100]];
  const scalar=["label","id","anchor","hand","enabled","radius"];
  function fields() {
    const row=current();
    $("fields").hidden=!row;$("empty").hidden=!!row;
    if(!row)return;
    for(const key of scalar) {
      const e=$(key);
      if(key==="enabled")e.checked=row[key];else e.value=row[key];
      e.classList.remove("invalid");
    }
    $("range").value=row.radius;
    for(const [key]of vectors)row[key].forEach((v,i)=>$(key+i).value=v);
    for(const el of $("types").querySelectorAll("input"))el.checked=row.accepts.includes(el.value);
  }
  function render(reset=false){
    const all=cfg.slots;
    index=Math.max(0,Math.min(index,all.length-1));
    $("count").textContent=all.length+" / 48";
    $("select").replaceChildren(...all.map((v,i)=>new Option((i+1)+" · "+v.label+(v.enabled?"":"  ○"),String(i))));
    $("select").selectedIndex=index;
    $("undo").disabled=cursor<=0;$("redo").disabled=cursor>=timeline.length-1;
    $("add").disabled=all.length>=48;$("copy").disabled=!all.length||all.length>=48;
    $("remove").disabled=$("select").disabled=$("focus").disabled=!all.length;
    fields();preview(reset);
  }
  function record(reset=false) {
    const data=JSON.stringify(cfg);
    if(timeline[cursor].data!==data) {
      timeline.splice(cursor+1);timeline.push({data,index});
      if(timeline.length>64)timeline.shift();
      cursor=timeline.length-1;
      note(pending?"После изменений подготовьте экспорт заново.":"");
    }
    render(reset);
  }
  function change(key,val){
    if(!current())return;
    const old=current()[key];
    current()[key]=val;
    try{Slots.validate(cfg);record()}catch(e){current()[key]=old;fields();note(e.message,true)}
  }
  for (const [key,title,limit]of vectors) {
    const row=document.createElement("div"),name=document.createElement("span"),inputs=document.createElement("div");
    row.className="line";inputs.className="triple";name.textContent=title;row.append(name,inputs);$("vectors").append(row);
    Array.from("XYZ").forEach((axis,i)=>{
      const lab=document.createElement("label"),tag=document.createElement("i"),input=document.createElement("input");
      tag.textContent=axis;input.type="number";input.step="any";input.min=-limit;input.max=limit;input.id=key+i;
      input.setAttribute("aria-label",title+" "+axis);lab.append(tag,input);inputs.append(lab);
      input.onchange=()=>{const vec=current()[key].slice();vec[i]=input.valueAsNumber;change(key,vec)};
    });
  }
  for(const key of scalar)$(key).onchange=()=>{
    const e=$(key);change(key,key==="enabled"?e.checked:key==="radius"?e.valueAsNumber:e.value);
  };
  $("range").oninput=()=>{if(current()){current().radius=$("range").valueAsNumber;$("radius").value=current().radius;preview()}};
  $("range").onchange=()=>record();
  Slots.types.forEach((value,i)=>{
    const label=document.createElement("label"),input=document.createElement("input");
    input.type="checkbox";input.value=value;label.append(input," "+typeNames[i]);$("types").append(label);
    input.onchange=()=>change("accepts",Array.from($("types").querySelectorAll("input:checked"),e=>e.value));
  });
  $("select").onchange=()=>choose($("select").selectedIndex);
  function append(copy) {
    if(cfg.slots.length>=48)return;
    let i=1;while(cfg.slots.some(x=>x.id==="slot."+i))i++;
    const id="slot."+i;
    const row=copy?{...structuredClone(current()),id,label:id}:Slots.defaults(id);
    if(!copy&&!bones.has(row.anchor)&&bones.has("NPC Spine2 [Spn2]"))row.anchor="NPC Spine2 [Spn2]";
    cfg.slots.push(row);index=cfg.slots.length-1;record(true);
  }
  $("add").onclick=()=>append(false);$("copy").onclick=()=>append(true);
  $("remove").onclick=()=>{cfg.slots.splice(index,1);record(true)};
  function history(step){
    if(!timeline[cursor+step])return;
    cursor+=step;cfg=JSON.parse(timeline[cursor].data);index=timeline[cursor].index;render(true);
    note(pending?"Проверьте подготовленный экспорт после отмены.":"");
  }
  $("undo").onclick=()=>history(-1);$("redo").onclick=()=>history(1);
  function fileButton(id,input,limit,load) {
    $(id).onclick=()=>$(input).click();
    $(input).onchange=task(async()=>{
      const f=$(input).files[0];$(input).value="";
      if(!f)return;
      if(f.size>limit)throw Error("Файл слишком большой.");
      const raw=new TextDecoder("utf-8",{fatal:true}).decode(await f.arrayBuffer());
      load(raw,f.name);
    });
  }
  fileButton("open","file",131072,(text,name)=>{
    const next=Slots.read(text);cfg=next;index=0;record(true);
    note("Открыт "+name+(pending?". Подготовьте экспорт заново.":""));
  });
  function bind(reset=true) {
    let rig=scene;
    if(supplement&&scene) {
      try{rig=SlotScene.supplement(scene,supplement)}
      catch(e){supplement=null;note(e.message,true)}
    }
    bones=rig?.bones||new Map();
    meshes=scene?.meshes||[];
    const name=rig?.name||"Сцена";
    const hash=rig?.sha256;
    const label=name+(hash?" · "+hash.slice(0,10):"");
    $("source").textContent=label+" · костей "+bones.size+" · форм "+meshes.length;
    $("source").title=hash?name+" · "+hash:"Узлы из сцены MorphBench";
    $("loadRig").disabled=!scene||scene.usesSkeleton;
    const top=["NPC Pelvis [Pelv]","NPC Spine2 [Spn2]","NPC Spine [Spn0]","NPC Spine1 [Spn1]","NPC L Clavicle [LClv]","NPC R Clavicle [RClv]","NPC L Thigh [LThg]","NPC R Thigh [RThg]"];
    const entries=[...new Set([...top,...Array.from(bones.keys()).sort()])];
    $("bones").replaceChildren(...entries.map(k=>new Option(bones.has(k)?"":"нет матрицы",k)));
    preview(reset);
  }
  fileButton("loadRig","rig",4194304,(text)=>{
    const doc=JSON.parse(text);
    SlotScene.supplement(scene,doc);
    supplement=doc;
    bind();
    note("Подключены матрицы NIF. Проверьте SHA-256 исходного скелета во всплывающей подсказке.");
  });
  function invalidate(){
    clearTimeout(timer);
    reader.invalidate();
    scene=null;
    bind(false);
    $("sceneWarning").hidden=true;
    $("source").textContent="Обновление сцены…";
  }
  async function refresh(reset=false){
    try {
      const next=await reader.read();
      if(!next)return;
      scene=next;
      bind(reset);
      const warnings=[];
      if(next.usesSkeleton&&!next.bones.size)warnings.push("Выберите скелет игрока в MorphBench.");
      if(next.failures.length)warnings.push("Без геометрии форм "+next.failures.join(", ")+".");
      $("sceneWarning").textContent=warnings.join(" ");
      $("sceneWarning").hidden=!warnings.length;
    }catch(e){
      $("source").textContent="Нет данных сцены";
      $("sceneWarning").textContent=e.message||String(e);
      $("sceneWarning").hidden=false;
    }
  }
  $("refresh").onclick=task(async()=>{supplement=null;note();invalidate();await refresh(true)});
  $("save").onclick=task(async()=>{
    const value=Slots.validate(cfg);
    await sdk.request("state.set",{value});note("Черновик сохранён в MorphBench.");
  });
  async function output(zip){
    const text=Slots.write(cfg),filename="player-slots.json";
    if(zip)await sdk.request("exports.prepareZip",{filename:"VRIF-Player-Slots.zip",entries:[
      {path:"SKSE/Plugins/BodySlots/"+filename,data:new TextEncoder().encode(text).buffer}]});
    else await sdk.request("exports.prepare",{filename,format:"json",text});
    pending=true;note("Нажмите «Скачать» в панели MorphBench. После правок подготовьте файл заново.");
  }
  $("export").onclick=task(()=>output(false));$("zip").onclick=task(()=>output(true));
  render(true);
  task(async()=>{
    connection=await sdk.connect();
    const can=k=>connection.capabilities.includes(k);
    $("save").disabled=!can("state.set");$("zip").disabled=!can("exports.prepareZip");$("export").disabled=!can("exports.prepare");
    if(can("state.get")) {
      const {value}=await sdk.request("state.get");
      if(value&&timeline.length===1)try{cfg=Slots.validate(value);timeline=[{data:JSON.stringify(cfg),index}];render(true)}
      catch{note("Формат черновика не поддерживается. Импортируйте JSON.",true)}
    }
    reader=SlotScene.reader(sdk,connection.capabilities);
    $("loadRig").hidden=reader.usesSkeleton;
    $("refresh").disabled=false;
    sdk.on("scene.changed",()=>{
      invalidate();
      timer=setTimeout(task(()=>refresh(false)),160);
    });
    sdk.on("exports.requested",()=>{pending=false;note("Браузеру передан запрос на скачивание.")});
    await refresh(true);
  })();
})();
