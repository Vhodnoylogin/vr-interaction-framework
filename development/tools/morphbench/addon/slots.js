"use strict";
// Slot definitions v1 and the same transform order as BodySlots::ComposeSlotTransform.
const Slots = (() => {
  const types = ["weapon","shield","torch","potion","food","tool","other"];
  const bytes = s => new TextEncoder().encode(s).byteLength;
  const require = (ok,message) => { if (!ok) throw Error(message); };
  const own = (obj,key) => Object.prototype.hasOwnProperty.call(obj,key);
  const object = o => o !== null && typeof o === "object" && !Array.isArray(o);
  const validId = id => typeof id==="string" && /^[A-Za-z0-9_./-]{1,63}$/.test(id);
  const vector = (v,max) => Array.isArray(v) && v.length===3 && v.every(x=>Number.isFinite(x)&&Math.abs(x)<=max);
  const fit = (v,max) => v.map(x=>Math.max(-max,Math.min(max,Math.round(x*1000)/1000)));
  const defaults = id => ({id,label:id,anchor:"NPC Pelvis [Pelv]",position:[0,0,0],rotation:[0,0,0],
    regionCenter:[0,0,0],radius:8,hand:"both",accepts:types.slice(),enabled:true});
  function validate(doc) {
    require(object(doc)&&doc.version===1&&Array.isArray(doc.slots)&&doc.slots.length<=48,"Нужны version 1 и список из 0–48 слотов.");
    require(Object.keys(doc).every(k=>k==="version"||k==="slots"),"Лишнее поле на верхнем уровне. Проверьте формат.");
    const ids=new Set();
    return {version:1,slots:doc.slots.map((row,i)=>{
      const at="Слот "+(i+1)+" · ";
      require(object(row),"Нет объекта слота "+(i+1));
      require(validId(row.id)&&!ids.has(row.id),at+"недопустимый или повторный ID");
      ids.add(row.id);
      const d=defaults(row.id);
      for (const key of Object.keys(row)) require(own(d,key),at+"неизвестное поле "+key);
      for (const key of ["anchor","position","radius"]) require(own(row,key),at+"нет поля "+key);
      const v={...d,...row};
      require(typeof v.label==="string"&&bytes(v.label)>0&&bytes(v.label)<=95&&!/[\x00-\x1f\x7f\ud800-\udfff]/u.test(v.label),at+"подпись должна занимать 1–95 байт UTF-8 без управляющих символов");
      require(typeof v.anchor==="string"&&/^[ -~]{1,95}$/.test(v.anchor),at+"укажите имя кости (1–95 символов ASCII)");
      for (const [key,max] of [["position",200],["rotation",360],["regionCenter",100]])
        require(vector(v[key],max),at+key+" вне диапазона ±"+max);
      require(Number.isFinite(v.radius)&&v.radius>=1&&v.radius<=50,at+"радиус должен быть от 1 до 50");
      require(["both","left","right"].includes(v.hand)&&typeof v.enabled==="boolean",at+"проверьте руку и доступность");
      require(Array.isArray(v.accepts)&&v.accepts.length&&v.accepts.every(s=>types.includes(s))&&new Set(v.accepts).size===v.accepts.length,at+"нужен хотя бы один тип предмета, без повторов");
      return v;
    })};
  }
  async function readFiles(files,limit=131072,maxCount=2) {
    require(files.length && files.length<=maxCount,
      maxCount===1?"Выберите один файл.":"Откройте один файл или пару JSON.");
    const texts=await Promise.all(files.map(async file=>{
      require(file.size<=limit,"Файл "+file.name+" слишком большой.");
      const data=await file.arrayBuffer();
      try{return new TextDecoder("utf-8",{fatal:true}).decode(data)}
      catch{throw Error("Проверьте кодировку UTF-8 файла "+file.name+".")}
    }));
    return {texts,names:files.map(file=>file.name)};
  }
  function parseDocument(text) {
    require(bytes(text)<=131072,"Файл больше 128 КиБ.");
    const raw=JSON.parse(text);
    // Check original member names too. JSON.parse alone silently keeps the last duplicate.
    const stack=[];
    const tokens=text.match(/"(?:\\.|[^"\\])*"|[{}\[\]:,]|[^{}\[\]:,"\s]+/g)||[];
    for (let i=0;i<tokens.length;i++) {
      const t=tokens[i];
      if (t==="{"||t==="[") stack.push(new Set());
      else if (t==="}"||t==="]") stack.pop();
      else if (tokens[i+1]===":") {
        const key=JSON.parse(t), keys=stack[stack.length-1];
        require(!keys.has(key),"Повторное поле "+key);
        keys.add(key);
        if(key==="version"&&stack.length===1)require(tokens[i+2]==="1","Поле version должно быть целым числом 1.");
        // JSON.parse turns 1.0 and 1e0 into 1. VRIF requires unsigned integer
        // tokens for timings. An object keyed by an ID such as holdMs is legal.
        if((key==="holdMs"||key==="doubleTapMs")&&tokens[i+2]!=="{")
          require(/^\d+$/.test(tokens[i+2]),key+" должно быть целым числом миллисекунд.");
      }
    }
    return raw;
  }
  function formatDocument(doc) {
    const text=JSON.stringify(doc,null,2)+"\n";
    require(bytes(text)<=131072,"Экспорт превышает 128 КиБ.");
    return text;
  }
  const read=text=>validate(parseDocument(text));
  const write=doc=>formatDocument(validate(doc));
  const plus=(a,b)=>a.map((x,i)=>x+b[i]), minus=(a,b)=>a.map((x,i)=>x-b[i]), mul=(a,s)=>a.map(x=>x*s);
  const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2], len=a=>Math.hypot(...a);
  const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
  const rot=(r,q)=>r.map(row=>dot(row,q)), trans=r=>[0,1,2].map(i=>r.map(row=>row[i]));
  function xyz(deg){
    const [x,y,z]=deg.map(a=>a*Math.PI/180),[a,b,c]=[x,y,z].map(Math.cos),[u,v,w]=[x,y,z].map(Math.sin);
    return [[c*b,c*v*u-w*a,c*v*a+w*u],[w*b,w*v*u+c*a,w*v*a-c*u],[-v,b*u,b*a]];
  }
  function frame(m) {
    if (!Array.isArray(m)||m.length!==4||m.some(r=>!Array.isArray(r)||r.length!==4||!r.every(Number.isFinite))||
        m[3].some((x,i)=>x!==Number(i===3)))return null;
    const pos=m.slice(0,3).map(r=>r[3]),basis=m.slice(0,3).map(r=>r.slice(0,3)),scale=len(basis[0]);
    if (!(scale>1e-7&&Number.isFinite(scale)))return null;
    const R=basis.map(r=>mul(r,1/scale));
    if(R.some(r=>Math.abs(len(r)-1)>1e-4)||len(minus(cross(R[0],R[1]),R[2]))>1e-4||Math.abs(dot(R[0],R[1]))>1e-4)return null;
    return {pos,scale,R};
  }
  function place(slot,bone) {
    if(!bone)return null;
    const pos=plus(bone.pos,mul(rot(bone.R,slot.position),bone.scale));
    const axes=trans(xyz(slot.rotation)).map(v=>rot(bone.R,v));
    const center=plus(pos,mul(rot(trans(axes),slot.regionCenter),bone.scale));
    return {pos,axes,center,radius:slot.radius*bone.scale,bone,slot};
  }
  function overlaps(item,list) {
    if(!item||!item.slot.enabled)return [];
    return list.filter(v=>v && v.slot.id!==item.slot.id && v.slot.enabled).map(v=>({
      id:v.slot.id,label:v.slot.label,depth:item.radius+v.radius-len(minus(v.center,item.center)),
      compatible:(item.slot.hand==="both"||v.slot.hand==="both"||v.slot.hand===item.slot.hand)&&v.slot.accepts.some(k=>item.slot.accepts.includes(k))
    })).filter(x=>x.depth>=0).sort((a,b)=>b.depth-a.depth);
  }
  return {types,defaults,validate,validId,read,write,readFiles,parseDocument,formatDocument,frame,place,overlaps,plus,minus,mul,dot,cross,len,rot,trans,fit};
})();
