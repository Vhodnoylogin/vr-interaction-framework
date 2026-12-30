"use strict";
// The view displays the effective command. Teal controls have their own
// override. Choosing inheritance removes just that field.
function actionPanel(change) {
  const el=id=>document.getElementById(id);
  const names={tap:"Нажатие",doubleTap:"Двойное",hold:"Удержание",pull:"Вытягивание"};
  const labels={none:"Без действия",inspect:"Проверить",equip:"Экипировать",
    stow:"Убрать",draw:"Достать",edit:"Править слот"};
  const columns={grip:"Grip",trigger:"Trigger"};
  const fields=[];
  for(const gesture of SlotControls.gestures){
    const name=document.createElement("span");
    name.textContent=names[gesture];
    el("bindings").append(name);
    for(const button of SlotControls.buttons){
      const select=document.createElement("select");
      select.id=button+"-"+gesture;
      select.setAttribute("aria-label",columns[button]+" · "+names[gesture]);
      const reset=new Option("Как у всех","");
      select.add(reset);
      for(const cmd of SlotControls.choices(button,gesture))select.add(new Option(labels[cmd],cmd));
      select.onchange=()=>change((map,id)=>SlotControls.set(map,id,button,select.value,gesture));
      el("bindings").append(select);
      fields.push({button,gesture,select,reset});
    }
  }
  const timers=["holdMs","doubleTapMs"];
  for(const key of timers){
    const input=el(key);
    input.onchange=()=>change((map,id)=>SlotControls.set(map,id,key,
      input.value==="" && !input.validity.badInput ? "" : input.valueAsNumber));
  }
  el("resetActions").onclick=()=>change((map,id)=>SlotControls.replace(map,id,{}));
  return function show(controls,slot){
    const id=slot.id;
    const local=SlotControls.overrides(controls,id);
    const value=SlotControls.effective(controls,id);
    el("actionId").textContent=id+(slot.enabled?"":" · выключен");
    el("resetActions").disabled=!Object.keys(local).length;
    let count=0;
    for(const {button,gesture,select,reset} of fields){
      const command=value[button][gesture], own=local[button]?.[gesture]!==undefined;
      const inherited=labels[controls.defaults[button][gesture]];
      // Keep inheritance distinct even when a player explicitly picks the
      // current default. A future defaults change must respect that choice.
      reset.textContent=own?"Как у всех · "+inherited:inherited+" · общее";
      select.value=own?command:"";
      select.classList.toggle("custom",own);
      select.title=labels[command]+(own?" · общее значение — "+inherited:" · общее значение");
      if(command!=="none")count++;
    }
    for(const key of timers){
      const input=el(key);
      input.value=value[key];
      input.title="Общее значение — "+controls.defaults[key]+" мс";
      input.classList.toggle("custom",local[key]!==undefined);
    }
    el("assigned").textContent="Назначено "+count+" из 8";
    const hints=[];
    const maps=[value.grip,value.trigger];
    if(maps.some(b=>b.hold==="edit"))hints.push("Перенос через 1,5 с, сброс при отпускании внутри через 3 с.");
    if(maps.some(b=>b.doubleTap!=="none" && b.tap!=="none"))
      hints.push("Одиночное нажатие ждёт второго до "+value.doubleTapMs+" мс.");
    if(maps.some(b=>SlotControls.gestures.some(g=>b[g]==="equip")) &&
       !slot.accepts.some(type=>["weapon","shield","torch"].includes(type)))
      hints.push("Фильтр слота исключает экипировку. Для предметов выберите «Достать» на Grip.");
    el("timingHint").textContent=hints.join(" ");
    el("timingHint").hidden=hints.length===0;
  };
}
