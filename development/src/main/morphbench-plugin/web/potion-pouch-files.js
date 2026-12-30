"use strict";

const PotionPouchFiles = (() => {
  const utf8 = new TextEncoder();
  const bagId = 0x803;
  const headerSize = 24;

  function join(parts) {
    const bytes = new Uint8Array(parts.reduce((size, part) => size + part.length, 0));
    let offset = 0;
    for (const part of parts) {
      bytes.set(part, offset);
      offset += part.length;
    }
    return bytes;
  }

  function words(...values) {
    const bytes = new Uint8Array(4 * values.length);
    const view = new DataView(bytes.buffer);
    values.forEach((value, index) => view.setUint32(4 * index, value, true));
    return bytes;
  }

  function float(value) {
    const bytes = new Uint8Array(4);
    new DataView(bytes.buffer).setFloat32(0, value, true);
    return bytes;
  }

  function sub(type, data) {
    const header = new Uint8Array(6);
    header.set(utf8.encode(type));
    new DataView(header.buffer).setUint16(4, data.length, true);
    return join([header, data]);
  }

  function string(type, text) {
    return sub(type, utf8.encode(text + "\0"));
  }

  function record(type, id, fields) {
    const data = join(fields);
    const header = new Uint8Array(headerSize);
    const view = new DataView(header.buffer);
    header.set(utf8.encode(type));
    view.setUint32(4, data.length, true);
    view.setUint32(12, id, true);
    view.setUint16(20, 44, true);
    return join([header, data]);
  }

  function group(tag, payload) {
    const header = new Uint8Array(headerSize);
    header.set(utf8.encode("GRUP"));
    header.set(utf8.encode(tag), 8);
    new DataView(header.buffer).setUint32(4, headerSize + payload.length, true);
    return join([header, payload]);
  }

  // A winning ESP overlays the entire file. Preserve both BP2 form IDs and
  // the recipe in development/tools/pouch_records.py of the bag repository.
  function esp({ name, bipedSlot }, mesh) {
    const plugin = record("TES4", 0, [
      sub("HEDR", join([float(1.70), words(4, bagId + 2)])),
      string("CNAM", "Vhodnoylogin"),
      string("SNAM", "Body Pouches 2 for VRIF Player Slots"),
      string("MAST", "Skyrim.esm"),
      sub("DATA", new Uint8Array(8)),
    ]);
    const armor = record("ARMO", 0x01000000 | bagId, [
      string("EDID", "BodyPouches2PotionBag"),
      sub("OBND", new Uint8Array(12)),
      string("FULL", name),
      string("MOD2", mesh),
      string("MOD4", mesh),
      sub("BOD2", words(2 ** (bipedSlot - 30), 2)),
      sub("RNAM", words(0x19)),
      string("DESC", "Wear the bag and release a held potion near it to assign a potion effect."),
      sub("DATA", join([words(20), float(0.5)])),
      sub("DNAM", words(0)),
    ]);
    const recipe = record("COBJ", 0x01000000 | (bagId + 1), [
      string("EDID", "BodyPouches2CraftPotionBag"),
      sub("COCT", words(2)),
      sub("CNTO", words(0xDB5D2, 1)),
      sub("CNTO", words(0x800E4, 1)),
      sub("CNAM", words(0x01000000 | bagId)),
      sub("BNAM", words(0x7866A)),
      sub("NAM1", new Uint8Array([1, 0])),
    ]);
    return join([plugin, group("ARMO", armor), group("COBJ", recipe)]);
  }

  function entries(project) {
    const { pouch } = ModelZones.readPouch(project, project?.model);
    if (!pouch) throw new Error("Invalid potion pouch project");
    const mesh = pouch.mesh.replace(/\//g, "\\");
    const preset = { ...pouch.placement, holderModel: mesh, regionCenter: pouch.zone.center,
      radius: pouch.zone.radius };
    return [
      { path: "BodyPouches.esp", data: esp(pouch.equipment, mesh).buffer },
      { path: "SKSE/Plugins/bodypouches/bodypouches2.json",
        data: utf8.encode(JSON.stringify(preset, null, 2) + "\n").buffer },
    ];
  }

  return { entries };
})();
