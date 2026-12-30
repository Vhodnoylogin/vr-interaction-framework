"use strict";
(() => {
  const $=id=>document.getElementById(id), sdk=window.MorphbenchAddon;
  let project=SlotProject.empty(),index=0,bones=new Map(),meshes=[],supplement,scene,reader,connection,timer;
  let pending=false,revision=0,actions=false,timeline=[{data:JSON.stringify(project),index}],cursor=0;
  const current=()=>project.layout.slots[index];
  const note=(msg="",error=false)=>{const p=$("notice");p.textContent=msg;p.hidden=!msg;p.dataset.error=String(error)};
  const task=fn=>async()=>{try{await fn()}catch(e){note(e.message||String(e),true)}};
  const can=key=>!!connection?.capabilities.includes(key);
  const choose=(i)=>{index=i;timeline[cursor].index=i;render()};
  const view=slotView($("canvas"),(k,v)=>{if(!current())return;current()[k]=v;fields();preview()},choose,()=>record());
  const typeNames=["Оружие","Щит","Факел","Зелья","Еда","Инструмент","Прочее"];
  function preview(reset=false){view.set(project.layout.slots,index,bones,meshes,reset)}
  const vectors=[["position","Позиция",200],["rotation","Углы, °",360],["regionCenter","Центр",100]];
  const scalar=["label","id","anchor","hand","enabled","radius"];
  const showActions=actionPanel(update=>{
    if(!current())return;
    try{
      project.controls=update(project.controls,current().id);
      record();
    }catch(e){showActions(project.controls,current());note(e.message,true)}
  });
  function pane(show){
    actions=show;
    document.body.classList.toggle("show-actions",show);
    $("layoutTab").setAttribute("aria-pressed",String(!show));
    $("actionsTab").setAttribute("aria-pressed",String(show));
    $("fields").hidden=show;
    $("actions").hidden=!show;
    fields();
  }
  $("layoutTab").onclick=()=>pane(false);
  $("actionsTab").onclick=()=>pane(true);
  function fields() {
    const row=current();
    if(!row)return;
    if(actions){showActions(project.controls,row);return;}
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
    const all=project.layout.slots;
    index=Math.max(0,Math.min(index,all.length-1));
    $("count").textContent=all.length+" / 48";
    $("empty").hidden=!!all.length;
    $("workspace").hidden=$("tabs").hidden=!all.length;
    $("select").replaceChildren(...all.map((v,i)=>new Option((i+1)+" · "+v.label+(v.enabled?"":"  ○"),String(i))));
    $("select").selectedIndex=index;
    $("undo").disabled=cursor<=0;$("redo").disabled=cursor>=timeline.length-1;
    $("add").disabled=all.length>=48;$("copy").disabled=!all.length||all.length>=48;
    $("remove").disabled=$("select").disabled=$("focus").disabled=!all.length;
    fields();preview(reset);
  }
  function changed(){
    revision++;
    if(!pending){note();return;}
    pending=false;
    if(can("exports.cancel"))sdk.request("exports.cancel",{}).catch(()=>note("Подготовьте экспорт заново.",true));
    note("После изменений подготовьте экспорт заново.");
  }
  function record(reset=false) {
    const data=JSON.stringify(project);
    if(timeline[cursor].data!==data) {
      timeline.splice(cursor+1);timeline.push({data,index});
      if(timeline.length>64)timeline.shift();
      cursor=timeline.length-1;
      changed();
    }
    render(reset);
  }
  function change(key,val){
    if(!current())return;
    if(key==="id"){
      try{project=SlotProject.rename(project,index,val);record()}
      catch(e){fields();note(e.message,true)}
      return;
    }
    const old=current()[key];
    current()[key]=val;
    try{Slots.validate(project.layout);record()}catch(e){current()[key]=old;fields();note(e.message,true)}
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
    if(project.layout.slots.length>=48)return;
    let i=1;while(project.layout.slots.some(x=>x.id==="slot."+i))i++;
    const id="slot."+i;
    const row=copy?{...structuredClone(current()),id,label:id}:Slots.defaults(id);
    if(!copy&&!bones.has(row.anchor)&&bones.has("NPC Spine2 [Spn2]"))row.anchor="NPC Spine2 [Spn2]";
    project=SlotProject.append(project,row,copy?current().id:null);
    index=project.layout.slots.length-1;
    if(!copy)pane(false);
    record(true);
  }
  $("add").onclick=()=>append(false);$("copy").onclick=()=>append(true);
  $("remove").onclick=()=>{if(current()){project=SlotProject.remove(project,index);record(true)}};
  function history(step){
    if(!timeline[cursor+step])return;
    cursor+=step;project=JSON.parse(timeline[cursor].data);index=timeline[cursor].index;
    changed();render(true);
  }
  $("undo").onclick=()=>history(-1);$("redo").onclick=()=>history(1);
  function importDocuments(texts,description,names){
    const previous=current()?.id;
    const next=SlotProject.load(project,texts,names);
    const dropped=Object.keys(project.controls.slots).filter(id=>!next.layout.slots.some(s=>s.id===id));
    const newLayout=next.layout!==project.layout;
    project=next;
    index=Math.max(0,project.layout.slots.findIndex(s=>s.id===previous));
    if(!newLayout && current())pane(true);
    record(newLayout);
    note(description+(dropped.length?" Без совпадения по ID — "+dropped.length+". Доступна отмена.":""));
  }
  const starter=$("starter").content.textContent.trim();
  $("start").hidden=!starter;
  $("start").onclick=task(()=>importDocuments([starter],"Загружены стандартные слоты VRIF."));
  $("applyText").onclick=task(()=>{
    const boxes=[$("layoutText"),$("controlsText")].filter(input=>input.value.trim());
    importDocuments(boxes.map(input=>input.value),"JSON применён.",boxes.map(input=>input.placeholder));
    boxes.forEach(input=>input.value="");
    $("paste").open=false;
  });
  function fileInput(input,limit,load) {
    $(input).onchange=task(async()=>{
      const files=Array.from($(input).files);$(input).value="";
      if(!files.length)return;
      const start=revision;
      const {texts,names}=await Slots.readFiles(files,limit,$(input).multiple?2:1);
      if(start!==revision)throw Error("За время загрузки слоты изменились. Откройте файл ещё раз.");
      load(texts,names);
    });
  }
  fileInput("file",131072,(texts,names)=>{
    importDocuments(texts,(names.length>1?"Открыты ":"Открыт ")+names.join(", ")+".",names);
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
  $("loadRig").onclick=()=>$("rig").click();
  fileInput("rig",4194304,([text])=>{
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
    const value=SlotProject.draft(project),start=revision;
    const limit=connection.stateLimits?.maxBytes;
    if(limit && new TextEncoder().encode(JSON.stringify(value)).length>limit)
      throw Error("Черновик превышает лимит MorphBench. Сохраните оба файла через «ZIP для MO2».");
    await sdk.request("state.set",{value});
    note(start===revision?"Черновик слотов и действий сохранён в MorphBench.":"Сохранена предыдущая версия. Запомните новые изменения.");
  });
  function exportButtons(busy=false){
    $("zip").disabled=busy || !can("exports.prepareZip");
    $("export").disabled=$("exportControls").disabled=busy || !can("exports.prepare");
  }
  async function output(filename){
    const start=revision;
    exportButtons(true);
    try{
      if(filename){
        const text=SlotProject.files(project)[filename];
        await sdk.request("exports.prepare",{filename,format:"json",text});
      }else await sdk.request("exports.prepareZip",SlotProject.archive(project));
      pending=true;
      if(start!==revision){
        if(can("exports.cancel")){await sdk.request("exports.cancel",{});pending=false;}
        note("Слоты изменились. Подготовьте экспорт заново.",true);
        return;
      }
      note("Нажмите «Скачать» в MorphBench. "+(filename || "В ZIP войдут слоты и действия."));
    }finally{exportButtons()}
  }
  $("export").onclick=task(()=>output("player-slots.json"));
  $("exportControls").onclick=task(()=>output("player-controls.json"));
  $("zip").onclick=task(()=>output());
  render(true);
  task(async()=>{
    connection=await sdk.connect();
    $("save").disabled=!can("state.set");
    exportButtons();
    if(can("state.get")) {
      try{
        const {value}=await sdk.request("state.get");
        if(value && revision===0){
          project=SlotProject.restore(value);
          timeline=[{data:JSON.stringify(project),index}];
          render(true);
        }
      }catch{note("Не удалось открыть черновик. Импортируйте JSON.",true)}
    }
    reader=SlotScene.reader(sdk,connection.capabilities);
    $("loadRig").hidden=reader.usesSkeleton;
    $("refresh").disabled=false;
    sdk.on("scene.changed",()=>{
      invalidate();
      timer=setTimeout(task(()=>refresh(false)),160);
    });
    sdk.on("exports.requested",()=>{pending=false;note("Браузеру передан запрос на скачивание.")});
    sdk.on("exports.expired",()=>{pending=false;note("Истёк срок скачивания. Подготовьте файл заново.")});
    await refresh(true);
  })();
})();
