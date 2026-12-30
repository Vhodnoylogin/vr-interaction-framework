"use strict";
// player-controls.json v1. A missing action inherits the default. An explicit
// "none" suppresses it, including after a different set of defaults is loaded.
const SlotControls = (() => {
  const buttons=["grip","trigger"], gestures=["tap","doubleTap","hold","pull"];
  const stock={
    grip:{tap:"stow", doubleTap:"none", hold:"edit", pull:"draw"},
    trigger:{tap:"none", doubleTap:"none", hold:"none", pull:"none"},
    holdMs:600, doubleTapMs:300
  };
  const object=v=>v!==null && typeof v==="object" && !Array.isArray(v);
  const check=(condition,why)=>{if(!condition)throw Error(why)};
  const has=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
  function choices(button,gesture){
    const actions=["none","inspect","equip"];
    if(gesture!=="pull")actions.push("stow");
    if(button==="grip" && (gesture==="hold" || gesture==="pull"))actions.push("draw");
    if(gesture==="hold")actions.push("edit");
    return actions;
  }
  function validateMap(map,place){
    check(object(map),place+" — нужны назначения кнопок.");
    for(const [button,values] of Object.entries(map)){
      const field=place+" · "+button;
      if(button==="holdMs" || button==="doubleTapMs"){
        check(Number.isInteger(values) && values>=1 && values<=15000,field+" — целое число от 1 до 15 000 мс.");
        continue;
      }
      check(buttons.includes(button) && object(values),field+" — неизвестное поле или неверный формат кнопки.");
      for(const [gesture,action] of Object.entries(values))
        check(gestures.includes(gesture) && choices(button,gesture).includes(action),
              field+"."+gesture+" — недопустимое назначение.");
    }
  }
  function resolve(defaults,overrides){
    return {...defaults,...overrides,grip:{...defaults.grip,...overrides.grip},
      trigger:{...defaults.trigger,...overrides.trigger}};
  }
  function validate(doc){
    check(object(doc) && doc.version===1,"Для player-controls.json нужна версия 1.");
    for(const key of Object.keys(doc))
      check(["version","language","defaults","slots"].includes(key),"Неизвестное поле настроек "+key);
    const {language="auto",defaults={},slots={}}=doc;
    check(["auto","en","ru"].includes(language),"Язык VRIF должен быть auto, ru или en.");
    validateMap(defaults,"Общие настройки");
    check(object(slots) && Object.keys(slots).length<=48,"Ожидались настройки не более 48 слотов по ID.");
    for(const [id,values] of Object.entries(slots)){
      check(Slots.validId(id),"Недопустимый ID в настройках кнопок.");
      validateMap(values,id);
    }
    return {version:1,language,defaults:resolve(stock,defaults),slots};
  }
  const read=text=>validate(Slots.parseDocument(text));
  const write=doc=>Slots.formatDocument(validate(doc));
  const overrides=(controls,id)=>has(controls.slots,id)?controls.slots[id]:{};
  const effective=(controls,id)=>resolve(controls.defaults,overrides(controls,id));
  function replace(controls,id,values){
    check(Slots.validId(id),"Проверьте ID слота.");
    validateMap(values,id);
    // Computed keys keep all legal VRIF IDs safe, including "__proto__".
    const slots=controls.slots;
    if(Object.keys(values).length){
      check(has(slots,id)||Object.keys(slots).length<48,"Достигнут предел в 48 слотов.");
      return {...controls,slots:{...slots,[id]:values}};
    }
    const {[id]:removed,...rest}=slots;
    return {...controls,slots:rest};
  }
  function set(controls,id,key,value,gesture){
    const row={...overrides(controls,id)};
    if(buttons.includes(key)){
      check(gestures.includes(gesture),"Неизвестный жест.");
      const actions={...row[key]};
      if(value==="")delete actions[gesture];else actions[gesture]=value;
      if(Object.keys(actions).length)row[key]=actions;else delete row[key];
    }else{
      check(key==="holdMs"||key==="doubleTapMs","Неизвестный интервал.");
      if(value==="")delete row[key];else row[key]=value;
    }
    return replace(controls,id,row);
  }
  return {buttons,gestures,choices,validate,read,write,overrides,effective,replace,set};
})();

// Only this editor document is stored in MorphBench. Never put gesture fields
// in the v1 layout, which is also read by older versions of the game plugin.
const SlotProject = (() => {
  function pair(layout,controls){
    const ids=new Set(layout.slots.map(s=>s.id));
    const unknown=Object.keys(controls.slots).filter(k=>!ids.has(k));
    if(unknown.length)throw Error("Нет слота "+unknown[0]+". Откройте подходящий player-slots.json вместе с настройками.");
    return {layout,controls};
  }
  const empty=()=>pair({version:1,slots:[]},SlotControls.validate({version:1}));
  function restore(value){
    // 1.0 and 1.1 saved the bare layout.
    if(value?.version===1 && Array.isArray(value.slots))
      return pair(Slots.validate(value),empty().controls);
    if(value?.version!==2)throw Error("Неизвестная версия черновика.");
    return pair(Slots.validate(value.layout),SlotControls.validate(value.controls));
  }
  function draft(project){
    const {layout,controls}=restore({version:2,...project});
    return {version:2,layout,controls};
  }
  function load(project,texts,names=[]){
    if(!texts.length || texts.length>2)throw Error("Выберите один JSON или пару файлов слотов и действий.");
    let layout,controls;
    for(const [i,text] of texts.entries()){
      const doc=Slots.parseDocument(text);
      // Both formats use version and slots. A malformed controls document
      // with slots:[] must never become a command to empty the layout.
      const expected=/^player-(slots|controls)(?: \(\d+\))?\.json$/i.exec(names[i])?.[1].toLowerCase();
      const isLayout=Array.isArray(doc?.slots);
      if(expected==="controls" && isLayout)
        throw Error("В player-controls.json поле slots должно содержать назначения по ID.");
      if(expected==="slots" && !isLayout)
        throw Error("В player-slots.json нужен массив slots с положениями слотов.");
      if(isLayout){
        if(layout)throw Error("Выбраны две раскладки слотов.");
        layout=Slots.validate(doc);
      }else{
        if(controls)throw Error("Выбраны два файла действий.");
        controls=SlotControls.validate(doc);
      }
    }
    // One-file layout edits keep matching IDs, never another slot's row.
    if(!controls){
      const {slots}=project.controls;
      controls={...project.controls,slots:Object.fromEntries(layout.slots.filter(s=>
        Object.hasOwn(slots,s.id)).map(s=>[s.id,slots[s.id]]))};
    }
    return pair(layout || project.layout,controls);
  }
  function rename(project,index,id){
    const previous=project.layout.slots[index].id;
    if(previous===id)return project;
    const rows=project.layout.slots.slice();
    rows[index]={...rows[index],id};
    const layout=Slots.validate({version:1,slots:rows});
    const values=SlotControls.overrides(project.controls,previous);
    const rest=SlotControls.replace(project.controls,previous,{});
    return pair(layout,SlotControls.replace(rest,id,values));
  }
  function append(project,row,sourceId){
    const layout=Slots.validate({version:1,slots:[...project.layout.slots,row]});
    const values=sourceId ? structuredClone(SlotControls.overrides(project.controls,sourceId)) : {};
    return pair(layout,SlotControls.replace(project.controls,row.id,values));
  }
  function remove(project,index){
    const slots=project.layout.slots.slice();
    const [old]=slots.splice(index,1);
    return pair({version:1,slots},SlotControls.replace(project.controls,old.id,{}));
  }
  function files(project){
    const {layout,controls}=draft(project);
    return {"player-slots.json":Slots.write(layout),"player-controls.json":SlotControls.write(controls)};
  }
  function archive(project){
    const entries=Object.entries(files(project)).map(([file,text])=>({
      path:"SKSE/Plugins/BodySlots/"+file,data:new TextEncoder().encode(text).buffer
    }));
    return {filename:"VRIF-Player-Slots.zip",entries};
  }
  return {empty,restore,draft,load,rename,append,remove,files,archive};
})();
