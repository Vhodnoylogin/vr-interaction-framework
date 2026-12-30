// Run with node qa/check.cjs. No host or game is required.
const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
const {Slots:S,touchesTriangle:hit}=vm.runInThisContext("(()=>{\n"+["slots","view"].map(name=>
  fs.readFileSync(__dirname+"/../addon/"+name+".js","utf8")).join("\n")+"\nreturn {Slots,touchesTriangle};})()");
const minimal={id:"A",anchor:"NPC Pelvis [Pelv]",position:[1,0,0],radius:5};
const one=o=>({version:1,slots:[o]});
let count=0;
const examples=[],rotations=[];
function bad(doc) {
  const text=typeof doc==="string"?doc:JSON.stringify(doc);
  assert.throws(()=>S.read(text));
  examples.push({text,valid:false});
  count++;
}
function good(doc) {
  const text=S.write(doc),parsed=S.read(text);
  examples.push({text,valid:true});
  return parsed;
}
assert.deepEqual(good(one(minimal)),one({...S.defaults("A"),...minimal}));
assert.deepEqual(good(one({...minimal,label:"Левая рука 👋"})).slots[0].label,"Левая рука 👋");
for(const [k,values]of Object.entries({
  label:["","\x7f","\n","a".repeat(96),"ё".repeat(48),"\ud800",2], anchor:["","Рука","A\n",null,"A".repeat(96)],
  hand:[null,"Right",1], enabled:[0,"false"], id:["","?",2,"slot:3","A\n","x".repeat(64)],
  radius:[true,null,"5",0,.99,50.1,50.0000001,.999999999],position:[[2,1],null,[201,0,0],[true,0,0],[200.000001,0,0]],
  rotation:[[0,0,361],{},[360.000001,0,0]],regionCenter:[[100.01,0,0],[-100.000001,0,0],[0]],
  accepts:[[],["axe"],["tool","tool"],[null],null]
})) for(const value of values) bad(one({...minimal,[k]:value}));
for(const doc of [{version:2,slots:[]},{version:1,slots:[minimal,minimal]},one({}),one({...minimal,future:1}),
  {version:1,slots:Array.from({length:49},(_,id)=>({...minimal,id:String(id)}))},
  '{"version":1,"version":1,"slots":[]}', '{"version":1.0,"slots":[]}', '{"version":1,"slots":[{"id":2,"\\u0069d":"z"}]}',
  ' '.repeat(131072)+'{}'])bad(doc);
const all=good({version:1,slots:Array.from({length:48},(_,id)=>({...minimal,id:"s/"+id,position:[-200,0,200],radius:50,
  regionCenter:[100,-100,0],rotation:[360,0,-360],label:"ю".repeat(47)+"Z"}))});
assert.equal(all.slots.length,48);assert.equal(good({version:1,slots:[]}).slots.length,0);
assert.equal(good({version:1,slots:[minimal,{...minimal,id:"a"}]}).slots.length,2);
const m=[[0,-2,0,3],[2,0,0,-8],[0,0,2,12],[0,0,0,1]];
for (const badScale of [0,-2,1.9]) {const wrong=structuredClone(m);wrong[2][2]=badScale;assert.equal(S.frame(wrong),null)}
const bone=S.frame(m),v={...S.defaults("A"),...minimal,regionCenter:[2,0,0],rotation:[0,0,90]};
const a=S.place(v,bone);
assert.equal(S.place(v,null),null);
assert.deepEqual(a.pos,[3,-6,12]);assert.equal(a.radius,10);assert.ok(S.len(S.minus(a.center,[-1,-6,12]))<1e-8);
assert.equal(S.overlaps(a,[a,S.place({...v,id:"B",enabled:false},bone)]).length,0);
assert.equal(S.overlaps(a,[S.place({...v,id:"B"},bone)])[0].depth,20);
for (let i=0;i<257;i++){
  const p=[i/100,4,-2],deg=[i*4%720-360, i*7%720-360, i*11%720-360];
  // Rotate serially, independent of the implementation's expanded matrix.
  let [x,y,z]=p;
  const [rx,ry,rz]=deg.map(n=>n*Math.PI/180),c=Math.cos,s=Math.sin;
  [y,z]=[y*c(rx)-z*s(rx),y*s(rx)+z*c(rx)];
  [x,z]=[x*c(ry)+z*s(ry),-x*s(ry)+z*c(ry)];
  [x,y]=[x*c(rz)-y*s(rz),x*s(rz)+y*c(rz)];
  const predicted=S.place({...v,rotation:deg,regionCenter:p},bone);
  assert.ok(S.len(S.minus(predicted.center,[3-2*y,-6+2*x,12+2*z]))<1e-10);
  rotations.push({...v,id:"rot."+i,rotation:deg,regionCenter:p});
}
const t=[[0,0,0],[9,0,0],[0,9,0]];
assert.ok(hit([2,2,1],1,...t));assert.ok(!hit([2,2,1],.999,...t));
assert.ok(!hit([7,7,.1],1,...t));assert.ok(hit([4,-1,0],1,...t));
assert.ok(hit([0,0,0],1,...[t[0],t[0],t[0]]));assert.ok(!hit([1,1,0],1,...[t[0],t[0],t[0]]));
if (process.argv.includes("--cases")) {
  for(let i=0;i<rotations.length;i+=48) good({version:1,slots:rotations.slice(i,i+48)});
  const identity=S.frame([[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]);
  for(const row of examples) if(row.valid) row.expected=S.read(row.text).slots.map(slot=>{
    const placed=S.place(slot,identity);
    return [slot.id,...placed.center,placed.radius];
  });
  process.stdout.write(JSON.stringify(examples));
} else console.log(count+" invalid inputs rejected, 257 rotations, bounds, scales, filters, faces and edges OK");
