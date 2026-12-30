"use strict";

// Collect one complete scene before giving it to the editor. RC2 has no
// revision parameter. A scene change still invalidates any in-flight request.
const SlotScene = (() => {
  const validSha = value => typeof value === "string" && /^[a-f0-9]{64}$/i.test(value);
  const dictionary = v => !!v && typeof v === "object" && !Array.isArray(v);
  function frames(matrices, skip = new Set()) {
    const result = new Map();
    for (const [key, matrix] of Object.entries(matrices)) {
      if (!/^[ -~]{1,95}$/.test(key) || skip.has(key)) continue;
      const frame = Slots.frame(matrix);
      if (frame) result.set(key, frame);
    }
    return result;
  }

  function supplement(scene, doc) {
    if (!scene || scene.usesSkeleton) throw Error("На этом стенде используйте активный скелет MorphBench.");
    if (doc?.format !== "vrif-slot-anchors" || doc.version !== 1 ||
        typeof doc.source !== "string" || !doc.source || !validSha(doc.sha256) ||
        !dictionary(doc.nodeMatrices))
      throw Error("Нужен *.anchors.json от export_anchors.py.");
    if (scene.name && scene.name.toLowerCase() !== doc.source.toLowerCase())
      throw Error("Имя скелета отличается от выбранного в MorphBench.");
    const count = Object.keys(doc.nodeMatrices).length;
    if (!count || count > 12000) throw Error("Пустой или неподдерживаемый набор костей.");
    for (const [name, m] of Object.entries(scene.colliders)) {
      const other = doc.nodeMatrices[name];
      if (!Slots.frame(other) || !Slots.frame(m) ||
          m.some((row, i) => row.some((x, j) => Math.abs(other[i][j] - x) > 0.0001)))
        throw Error("Матрица " + name + " отличается от матрицы текущего скелета.");
    }
    const bones = frames(doc.nodeMatrices);
    if (!bones.size) throw Error("В файле нет пригодных для примерки костей.");
    return {name:doc.source, sha256:doc.sha256, bones};
  }

  function mesh(frame, shape) {
    if (frame?.space !== "model" || frame.name !== shape.name ||
        !Array.isArray(frame.vertices) || !Array.isArray(frame.triangles) ||
        frame.vertices.length !== 3*shape.vertices || frame.triangles.length !== 3*shape.triangles ||
        !frame.vertices.every(Number.isFinite) ||
        !frame.triangles.every(i => Number.isInteger(i) && i >= 0 && i < shape.vertices))
      throw Error("Некорректная геометрия формы.");
    // MorphBench already includes any authored rigid transform in model space.
    const points = [];
    for (let i = 0; i < frame.vertices.length; i += 3) points.push(frame.vertices.slice(i, i + 3));
    return {points, tris:frame.triangles};
  }

  function reader(sdk, capabilities) {
    let generation = 0;
    const usesSkeleton = capabilities.includes("scene.skeleton");
    const versioned = usesSkeleton || capabilities.includes("scene.revision");
    const invalidate = () => ++generation;
    async function collect(id) {
      const info = await sdk.request("scene.get");
      if (id !== generation) return;
      const {revision} = info;
      if (versioned && (!Number.isSafeInteger(revision) || revision < 0))
        throw Error("MorphBench не сообщил версию сцены. Обновите сцену.");
      async function sample(method, params) {
        const answer = await sdk.request(method, versioned ? {...params, revision} : params);
        if (versioned && answer?.revision !== revision)
          throw Object.assign(Error("Сцена изменилась. Обновите примерку."), {code:"staleRevision"});
        return answer;
      }
      const scene = {usesSkeleton, revision, name:info.names?.skeleton || "", sha256:"",
        colliders:info.colliders?.nodeMatrices || {}, bones:new Map(), meshes:[], failures:[]};
      if (usesSkeleton) {
        try {
          const rig = await sample("scene.skeleton", {space:"scene"});
          if (id !== generation) return;
          if (rig.space !== "scene" || !validSha(rig.sourceSha256) || !dictionary(rig.nodeMatrices))
            throw Error("Не удалось проверить матрицы активного скелета.");
          const skip = new Set([...(rig.ambiguousNames || []), ...(rig.unresolved || []),
                                ...(rig.reflectedNames || [])]);
          scene.bones = frames(rig.nodeMatrices, skip);
          scene.sha256 = rig.sourceSha256;
        } catch (err) {
          if (err.code !== "noSkeleton") throw err;
          // With no active rig, a collision body cannot establish an anchor.
        }
      } else {
        scene.bones = frames(scene.colliders);
      }
      for (const shape of info.shapes || []) {
        if (id !== generation) return;
        if (!shape.visible) continue;
        try {
          const reply = await sample("scene.geometry", {shape:shape.name});
          if (id !== generation) return;
          scene.meshes.push(mesh(reply, shape));
        } catch (err) {
          if (err.code === "staleRevision") throw err;
          scene.failures.push(shape.name);
        }
      }
      return id === generation ? scene : undefined;
    }
    async function read() {
      const id = invalidate();
      for (let attempt = 0; ; attempt++) {
        try {
          const result = await collect(id);
          return id === generation ? result : undefined;
        } catch (err) {
          if (id !== generation) return;
          // If the host changed without sending an event, discard all samples
          // and retry once from scene.get, including the skeleton.
          if (err.code !== "staleRevision" || attempt) throw err;
        }
      }
    }
    return {invalidate, read, usesSkeleton};
  }
  return {reader, supplement};
})();
