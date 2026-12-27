"use strict";
// Distance from the sphere to a triangle, including its interior and degenerate edges.
function touchesTriangle(p,r,a,b,c) {
  const {minus,plus,mul,cross,dot}=Slots;
  for (let i=0;i<3;i++)
    if(p[i]+r<Math.min(a[i],b[i],c[i])||p[i]-r>Math.max(a[i],b[i],c[i]))return false;
  const ab=minus(b,a), ac=minus(c,a), ap=minus(p,a), n=cross(ab,ac), n2=dot(n,n);
  if(n2>0) {
    const x=dot(cross(ap,ac),n),y=dot(cross(ab,ap),n);
    if(x>=0&&y>=0&&x+y<=n2)return dot(n,ap)**2<=r*r*n2;
  }
  for(const [u,v] of [[a,b],[b,c],[c,a]]) {
    const edge=minus(v,u),q=minus(p,u),t=Math.min(1,Math.max(0,dot(q,edge)/(dot(edge,edge)||1)));
    const d=minus(q,mul(edge,t));
    if(dot(d,d)<=r*r)return true;
  }
  return false;
}
function slotView(canvas,edit,select,commit) {
  const {plus,minus,mul,dot,rot,trans,fit}=Slots;
  const ctx=canvas.getContext("2d"),$=id=>document.getElementById(id);
  let w,h,scale,right,up,origin=[0,0,0],span=48,az=0,el=0;
  let shapes=[],bones=new Map(),rows=[],selected=0,drag,frame=0;
  const project=x=>{const p=minus(x,origin);return [w/2+dot(p,right)*scale,h/2-dot(p,up)*scale]};
  function line(a,b,color,width=1) {
    ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke();
  }
  function circ(p,r,c,f) {
    ctx.beginPath();ctx.arc(...p,r,0,Math.PI*2);
    if(f){ctx.fillStyle=f;ctx.fill()}
    ctx.lineWidth=1.6;ctx.strokeStyle=c;ctx.stroke();
  }
  const schedule=()=>{if(!frame)frame=requestAnimationFrame(draw)};
  function focus(all) {
    const visible=rows.filter(Boolean), chosen=rows[selected];
    if(chosen&&!all) {
      origin=mul(plus(chosen.pos,chosen.center),.5);
      span=Math.max(10,chosen.radius*1.65+Slots.len(minus(chosen.pos,chosen.center))/2);
    } else {
      const points=visible.flatMap(r=>[r.pos,plus(r.center,[r.radius,r.radius,r.radius]),minus(r.center,[r.radius,r.radius,r.radius])]);
      if(!points.length)for(const [,m]of bones)points.push(m.pos);
      const low=[Infinity,Infinity,Infinity],high=low.map(x=>-x);
      for(const p of points)for(let j=0;j<3;j++){low[j]=Math.min(low[j],p[j]);high[j]=Math.max(high[j],p[j])}
      origin=points.length?mul(plus(low,high),.5):[0,0,0];
      span=points.length?Math.max(12,Slots.len(minus(high,low))*.60):48;
    }
    schedule();
  }
  function draw() {
    frame=0;
    const ratio=Math.min(devicePixelRatio||1,2),box=canvas.getBoundingClientRect();
    w=box.width;h=box.height;if(w<1||h<1)return;
    canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);
    ctx.setTransform(ratio,0,0,ratio,0,0);ctx.font="11px Segoe UI, sans-serif";
    right=[Math.cos(az),-Math.sin(az),0];
    up=[-Math.sin(az)*Math.sin(el),-Math.cos(az)*Math.sin(el),Math.cos(el)];
    scale=Math.min(w,h-46)/(2*span);
    if(!Number.isFinite(scale)||scale<=0)return;
    let unit=1;
    while(unit*scale<24)unit*=2;
    while(unit*scale>72)unit/=2;
    const spacing=unit*scale;
    for(let x=w/2%spacing;x<w;x+=spacing)line([x,0],[x,h],"#192a33");
    for(let y=h/2%spacing;y<h;y+=spacing)line([0,y],[w,y],"#192a33");
    const item=rows[selected],skin=$("skin").checked;
    let count=0;
    if(skin)for(const mesh of shapes) {
      const pts=mesh.points.map(project);
      ctx.fillStyle="#40525c";ctx.strokeStyle="#5e7883";ctx.lineWidth=.22;
      const hot=[];
      for(let i=0;i<mesh.tris.length;i+=3) {
        const a=mesh.tris[i],b=mesh.tris[i+1],c=mesh.tris[i+2],A=pts[a],B=pts[b],C=pts[c];
        if(item&&touchesTriangle(item.center,item.radius,mesh.points[a],mesh.points[b],mesh.points[c]))hot.push([A,B,C]);
        if(Math.max(A[0],B[0],C[0])<0||Math.min(A[0],B[0],C[0])>w||Math.max(A[1],B[1],C[1])<0||Math.min(A[1],B[1],C[1])>h)continue;
        ctx.beginPath();ctx.moveTo(...A);ctx.lineTo(...B);ctx.lineTo(...C);ctx.closePath();ctx.fill();ctx.stroke();
      }
      ctx.fillStyle="#e6aa6180";
      for(const [A,B,C]of hot){ctx.beginPath();ctx.moveTo(...A);ctx.lineTo(...B);ctx.lineTo(...C);ctx.fill()}
      count+=hot.length;
    }
    for(const [name,b]of bones) {
      if(!/^NPC (Pelvis|Spine|Neck|Head|[LR] (Clavicle|Thigh|UpperArm|Forearm|Hand|Calf|Foot))/.test(name))continue;
      const p=project(b.pos);circ(p,1.4,"#91a7b8","#91a7b8");
    }
    const pairs=Slots.overlaps(item,rows);
    if($("others").checked)rows.forEach((v,i)=>{
      if(!v||i===selected)return;
      const c=project(v.center),p=project(v.pos),red=pairs.some(x=>x.id===v.slot.id);
      ctx.setLineDash([3,4]);circ(c,scale*v.radius,!v.slot.enabled?"#525e68":red?"#f0ae68":"#86aacc");ctx.setLineDash([]);
      circ(p,2.5,"#a9c4d6","#182b35");
      ctx.fillStyle="#b4cbd8";ctx.fillText(String(i+1),p[0]+5,p[1]-5);
    });
    if(item) {
      const c=project(item.center),p=project(item.pos),b=project(item.bone.pos);
      line(p,b,"#b7c1c799");circ(b,3.5,"#ced9e3","#192630");
      if(!item.slot.enabled)ctx.setLineDash([5,4]);
      circ(c,item.radius*scale,"#72e6c3","#6ce2c318");ctx.setLineDash([]);
      line(p,c,"#ffcc6a",1.5);
      item.axes.forEach((axis,i)=>{
        const end=project(plus(item.pos,mul(axis,Math.min(span*.38,Math.max(item.radius*.85,3))))),color=["#ff9885","#73edb7","#7eaaff"][i];
        line(p,end,color,2);ctx.fillStyle=color;ctx.fillText("XYZ"[i],end[0]+3,end[1]-2);
      });
      ctx.beginPath();ctx.moveTo(c[0],c[1]-7);ctx.lineTo(c[0]+7,c[1]);ctx.lineTo(c[0],c[1]+7);ctx.lineTo(c[0]-7,c[1]);ctx.closePath();ctx.strokeStyle="#ffce69";ctx.stroke();
      circ(p,4.5,"#ebfff9","#1d795f");
    }
    const contact=$("contact");
    contact.dataset.warn=String(!!pairs.length||!item);
    const hit=skin&&shapes.length?(" · треугольников в сфере — "+count):"";
    const overlaps=pairs.map(x=>x.id+" ("+x.depth.toFixed(2)+" ед."+(x.compatible?"":", разные фильтры")+")");
    contact.textContent=!rows.length?"Загрузите слоты для примерки.":!item?"Нет точной матрицы узла. Проверьте имя кости и активный скелет.":
      (!item.slot.enabled?"Слот выключен":pairs.length?"Пересечения сфер · "+overlaps.join(", "):"С соседними сферами пересечений нет")+hit;
    $("hint").textContent="Сетка "+unit+" ед. · фон — поворот · колесо — масштаб";
    $("place").textContent=item?"Центр ("+item.center.map(x=>x.toFixed(1)).join(", ")+") · R "+item.radius.toFixed(2):"Без привязки";
    $("place").title=item?item.slot.id+" · "+item.slot.anchor:"";
  }
  const offset=e=>{const rect=canvas.getBoundingClientRect();return [e.clientX-rect.left,e.clientY-rect.top]};
  canvas.onpointerdown=e=>{
    if(e.button!==0||!right||!e.isPrimary)return;
    const [x,y]=offset(e),near=p=>Math.hypot(x-p[0],y-p[1])<12;
    const v=rows[selected];
    let key;
    if(v&&near(project(v.pos))&&!e.shiftKey)key="position";
    else if(v&&near(project(v.center)))key="regionCenter";
    else {
      const i=rows.findIndex((r,i)=>r&&i!==selected&&near(project(r.pos)));
      if(i>=0&&$("others").checked){select(i);return}
    }
    canvas.setPointerCapture(e.pointerId);
    drag={x,y,v,az,el,key,ptr:e.pointerId,orig:key?v.slot[key].slice():null};
  };
  canvas.onpointermove=e=>{
    if(!drag||drag.ptr!==e.pointerId)return;
    const xy=offset(e),dx=xy[0]-drag.x,dy=xy[1]-drag.y,{v,key}=drag;
    if(!key) {
      az=drag.az+dx*.012;el=Math.max(-Math.PI/2,Math.min(Math.PI/2,drag.el+dy*.012));
      document.querySelectorAll("[data-view]").forEach(b=>b.classList.remove("active"));schedule();return;
    }
    const world=minus(mul(right,dx/scale),mul(up,dy/scale));
    const local=rot(key==="position"?trans(v.bone.R):v.axes,mul(world,1/v.bone.scale));
    edit(key,fit(plus(drag.orig,local),key==="position"?200:100));
  };
  canvas.onlostpointercapture=()=>{if(drag?.key)commit();drag=null};
  canvas.onwheel=e=>{e.preventDefault();span=Math.max(.75,Math.min(1000,span*Math.exp(e.deltaY*.001)));schedule()};
  canvas.ondblclick=()=>focus(true);
  document.querySelectorAll("[data-view]").forEach(btn=>btn.onclick=()=>{
    az=btn.dataset.view==="side"?Math.PI/2:0;el=btn.dataset.view==="top"?-Math.PI/2:0;
    document.querySelectorAll("[data-view]").forEach(b=>b.classList.toggle("active",btn===b));schedule();
  });
  $("focus").onclick=()=>focus(false);$("fit").onclick=()=>focus(true);
  $("skin").onchange=$("others").onchange=schedule;
  new ResizeObserver(schedule).observe(canvas);
  return {set(slots,index,frames,meshes,reset){
    if(drag?.key&&(bones!==frames||index!==selected||drag.v.slot!==slots[index])) {
      const pending=drag;
      drag=null;
      if(canvas.hasPointerCapture(pending.ptr))canvas.releasePointerCapture(pending.ptr);
      if(pending.v.slot===slots[index])commit();
    }
    bones=frames;selected=index;shapes=meshes;rows=slots.map(s=>Slots.place(s,bones.get(s.anchor)));
    if(reset)focus(true);else schedule();
  }};
}
