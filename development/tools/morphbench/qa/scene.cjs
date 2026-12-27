"use strict";
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const {SlotScene: Scene} = vm.runInThisContext("(()=>{\n" + ["slots", "scene"].map(name =>
  fs.readFileSync(__dirname + "/../addon/" + name + ".js", "utf8")).join("\n") + "\nreturn {SlotScene};})()");
const pelvis = "NPC Pelvis [Pelv]";
const matrix = x => [[1,0,0,x],[0,1,0,4],[0,0,1,-3],[0,0,0,1]];
const hash = "9a".repeat(32);
const shape = {visible:true, name:"hand", vertices:3, triangles:1};
const scene = revision => ({revision, open:true, names:{skeleton:"Rig.nif"},
  colliders:{nodeMatrices:{Spine:matrix(2)}}, shapes:[shape, {...shape, name:"hidden", visible:false}]});
const skeleton = revision => ({space:"scene", revision, sourceSha256:hash, nodeMatrices:{
  [pelvis]:matrix(revision), Spine:matrix(3), Uncertain:matrix(4), Reflected:matrix(5),
  Missing:matrix(6), Broken:[[1,2]], Scaled:[[2,0,0,0],[0,3,0,0],[0,0,2,0],[0,0,0,1]]},
  ambiguousNames:["Uncertain"], reflectedNames:["Reflected"], unresolved:["Missing"]});
const mesh = revision => ({space:"model", name:"hand", revision,
  vertices:[revision,0,0, 0,2,0, 0,0,3], triangles:[0,1,2], shapeToModel:matrix(18)});
const host = fn => Scene.reader({request:fn}, ["scene.skeleton", "scene.revision", "scene.geometry"]);
const failure = code => Object.assign(new Error(code), {code});

async function check() {
  const legacyCalls = [];
  const rc2 = Scene.reader({async request(method, params) {
    legacyCalls.push([method, params]);
    if (method === "scene.get") return scene(undefined);
    if (method === "scene.geometry") return mesh(0);
    throw Error("Unsupported RC2 method");
  }}, ["scene.get", "scene.geometry"]);
  const old = await rc2.read();
  assert.deepEqual(legacyCalls, [["scene.get",undefined], ["scene.geometry",{shape:"hand"}]]);
  assert.equal(old.bones.has(pelvis), false);
  assert.equal(old.bones.get("Spine").pos[0], 2);
  const doc = {format:"vrif-slot-anchors", version:1, source:"rig.nif", sha256:hash,
    nodeMatrices:{Spine:matrix(2), [pelvis]:matrix(7)}};
  assert.equal(Scene.supplement(old, doc).bones.get(pelvis).pos[0], 7);
  for (const diff of [{source:"wrong.nif"}, {sha256:"x"}, {nodeMatrices:{Spine:matrix(9)}},
                      {nodeMatrices:{}}, {nodeMatrices:[]}, {format:"other"}, {version:2}])
    assert.throws(() => Scene.supplement(old, {...doc, ...diff}));

  const calls = [];
  const live = host(async (method, params) => {
    calls.push([method, params]);
    if (method === "scene.get") return scene(0);
    return method === "scene.skeleton" ? skeleton(0) : mesh(0);
  });
  const now = await live.read();
  assert.deepEqual(calls, [["scene.get",undefined],["scene.skeleton",{space:"scene",revision:0}],
                           ["scene.geometry",{shape:"hand",revision:0}]]);
  assert.equal(now.sha256, hash);
  assert.deepEqual([...now.bones.keys()], [pelvis,"Spine"]);
  assert.equal(now.bones.get("Spine").pos[0], 3);
  assert.deepEqual(now.meshes[0].points[0], [0,0,0]); // Host already applied shapeToModel.
  assert.throws(() => Scene.supplement(now, doc));

  for (const staleAt of ["scene.skeleton", "scene.geometry", "staleRevision"]) {
    let revision = 0;
    const reloaded = await host(async (method, params) => {
      if (method === "scene.get") return scene(++revision);
      assert.equal(params.revision, revision);
      if (revision === 1 && method === "scene.geometry" && staleAt === "staleRevision")
        throw failure("staleRevision");
      const answer = revision === 1 && method === staleAt ? 42 : revision;
      return method === "scene.skeleton" ? skeleton(answer) : mesh(answer);
    }).read();
    assert.equal(reloaded.revision, 2);
    assert.equal(reloaded.bones.get(pelvis).pos[0], 2);
    assert.equal(reloaded.meshes.length, 1);
    assert.equal(reloaded.meshes[0].points[0][0], 2);
  }

  let queries = 0;
  await assert.rejects(host(async method => {
    if (method === "scene.get") return scene(++queries);
    throw failure("staleRevision");
  }).read(), {code:"staleRevision"});
  assert.equal(queries, 2);
  for (const diff of [{space:"model"}, {sourceSha256:null}, {nodeMatrices:[]}])
    await assert.rejects(host(async method => method === "scene.get" ? scene(0) : {...skeleton(0),...diff}).read());
  for (const rev of [undefined, -2, "1", 0.3])
    await assert.rejects(host(async () => scene(rev)).read());

  const missing = await host(async method => {
    if (method === "scene.get") return scene(1);
    if (method === "scene.skeleton") throw failure("noSkeleton");
    return mesh(1);
  }).read();
  assert.equal(missing.bones.size, 0);
  assert.equal(missing.meshes.length, 1);
  for (const diff of [{name:"other"}, {vertices:[NaN,0,0]}, {triangles:[0,-1,2]}, {triangles:[0,1,3]}]) {
    const rejected = await host(async method => method === "scene.get" ? scene(1) :
      method === "scene.skeleton" ? skeleton(1) : {...mesh(1), ...diff}).read();
    assert.deepEqual(rejected.failures, ["hand"]);
    assert.equal(rejected.meshes.length, 0);
    assert.equal(rejected.bones.size, 2);
  }

  for (const staleAt of ["scene.get", "scene.skeleton", "scene.geometry"]) {
    let invalidate;
    const cancelled = host(async method => {
      if (method === staleAt) invalidate();
      return method === "scene.get" ? scene(1) : method === "scene.skeleton" ? skeleton(1) : mesh(1);
    });
    invalidate = cancelled.invalidate;
    assert.equal(await cancelled.read(), undefined);
  }
  console.log("PASS MorphBench scene revisions, skeleton identity, RC2 fallback and stale replies");
}
if (require.main === module) check().catch(error => { console.error(error); process.exitCode = 1; });
module.exports = check;
