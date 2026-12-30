"""Read only. Check observed state changes, then require a clean managed exit."""
import argparse
import hashlib
import json
import math
import re
import struct
from pathlib import Path
import zipfile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_bytes())


def check_layout(data, left_handed=False):
    names = {"waist.left","waist.right","chest.left","chest.right"}
    expected = {("vrif.player", key) for key in names}
    if data["pouchFlags"] & 1:
        expected.add(("bodypouches2","potion-bag"))
    rows = data["slots"]
    require(len(rows) == len(expected) and {(s["provider"], s["id"]) for s in rows} == expected,
            "foreign, duplicate or missing slot")
    require(all(s["available"] for s in rows if s["provider"] == "vrif.player"), "unavailable player slot")
    require(data["leftHanded"] is left_handed, "wrong game handedness for this trajectory")
    if "contact" in data:
        check_contact(data)


def check_contact(data):
    """Recompute pre-press contacts from the raw rows, independent of their order."""
    for hand, mask in (("left",1),("right",2)):
        found = [s["provider"]+"/"+s["id"] for s in data["slots"] if s["available"] and s["insideHands"]&mask]
        label = "multiple" if len(found)>1 else found[0] if found else ""
        require(data["contact"][hand] == label, "inconsistent "+hand+" contact")


def restored_sample(data):
    history = data["samples"]
    result = data["convergence"]
    require(data["complete"] and data["count"] == len(history) and 1 <= len(history) <= 12,
            "incomplete readiness samples")
    require(result["status"] == "matched" and result["matchedAtSample"] == len(history),
            "slot service never became ready")
    last = history[-1]["result"]
    for row in history:
        snapshot = row["result"]
        require(snapshot["provider"] == "vrif_player_slots" and snapshot["ok"] and snapshot["readOnly"] and
                snapshot["actor"]["form"] == 20 and snapshot["process"] == last["process"] and
                snapshot["lifecycleEpoch"] == last["lifecycleEpoch"], "changed subject during readiness sampling")
    require(last["eventsComplete"], "incomplete HIGGS frame after load")
    return last


def samples(run,left_handed=False):
    scenario = load(run / "scenario.json")
    seen = {}
    for index, row in enumerate(scenario["steps"]):
        path = run / f"step-{index:03}.json"
        if not path.is_file():
            continue
        data = load(path).get("result", {})
        if row.get("poll") and row.get("args",{}).get("extension")=="vrif.player-slots":
            data = restored_sample(data)
        if not isinstance(data, dict) or data.get("provider") != "vrif_player_slots":
            continue
        name = row["name"]
        require(name not in seen, "ambiguous sample " + name)
        require(data.get("ok") and data.get("readOnly") and data["actor"]["form"] == 20, name)
        require(data.get("serviceStatus") == data.get("grabStatus") == 0 and data.get("sameFrame"), name)
        require(data["slotCount"] == len(data["slots"]), name + " slots")
        require(data["availableSlots"] == sum(s["available"] for s in data["slots"]), name + " active")
        check_layout(data,left_handed)
        seen[name] = data
    return seen


def verify_receipts(data):
    """Check both hand histories against the original v1 event on each sampled frame."""
    seen = {}
    for name, sample in data.items():
        require(sample.get("receiptsCoherent") is True, name+" incoherent receipts")
        current = sample["receipts"]
        require(set(current)=={"left","right"}, name+" missing hand")
        numbers = set()
        for side, hand in enumerate(("left","right"),1):
            r=current[hand]
            seq,op=r["sequence"],r["operation"]
            if not seq:
                require(not any(r.values()),name+" partial empty receipt")
                continue
            require(seq not in numbers and 0<op<=seq and r["physicalHand"]==side and
                    r["generation"]==sample["vrifGeneration"] and r["instance"] and r["epoch"],
                    name+" invalid hand identity")
            numbers.add(seq)
            require(r["action"] in (8,9) if op<seq else r["action"] not in (8,9),name+" operation correlation")
            previous=seen.setdefault(seq,r)
            require(r==previous,name+" changed receipt")
            if op in seen:
                start=seen[op]
                require(all(start[k]==r[k] for k in ("physicalHand","base","handle","reference","instance","generation")),
                        name+" changed object or hand")
            if r["action"]==8 and r["outcome"]==2:
                require(r["heldBy"]==side and r["handle"] and r["reference"] and r["base"],
                        name+" missing catch identity")
            if r["heldBy"] and r["heldBy"]!=side:
                require(r["action"]==8 and r["outcome"]==6 and r["reason"]==3 and r["heldBy"]==3-side,
                        name+" incorrect cross-hand disposition")
        latest=sample["eventSequence"]
        require(max(numbers,default=0)==latest,name+" missing latest event")
        if latest:
            require(all(seen[latest][k]==v for k,v in sample["lastAction"].items()),name+" v1 mismatch")
    print("coherent per-hand receipts",len(data),"samples",len(seen),"distinct observed events")


def slot(data, key, provider="vrif.player"):
    return next(s for s in data["slots"] if s["provider"] == provider and s["id"] == key)


def related(*rows):
    fields = ("vrifGeneration", "vrifEpoch", "lifecycleEpoch")
    require(all(rows[0][key] and len({r[key] for r in rows}) == 1 for key in fields), "discontinuous world")
    require(all(a["vrifFrame"] < b["vrifFrame"] for a,b in zip(rows, rows[1:])), "out of order snapshots")
    require(all(r["process"] == rows[0]["process"] for r in rows), "game identity changed")


def event(row, action, side, base, target):
    e = row["lastAction"]
    require((e["action"], e["outcome"], e["physicalHand"], e["base"]) == (action, 2, side, base), str(e))
    require(e["epoch"] == row["vrifEpoch"] and e["generation"] == row["vrifGeneration"], "stale event")
    require(e["instance"] == target["instance"] and 0 < e["frame"] <= row["vrifFrame"], "mismatched event")


def transition(data, *before, after):
    if "Observe restored state" not in data:
        related(*before, *after)
        return
    restored = data["Observe restored state"]
    related(*before)
    related(restored, *after)
    previous = before[-1]
    require(restored["process"] == previous["process"], "unexpected process replacement")
    for name in ("vrifGeneration", "vrifEpoch", "lifecycleEpoch"):
        require(restored[name] != previous[name], name + " did not change on load")
    require(restored["lastAction"]["action"] == 0, "stale event after load")
    for s in previous["slots"]:
        other = slot(restored, s["id"], s["provider"])
        require(other["assignment"] == s["assignment"], "lost assignment after loading")
    print("observed restored bindings in a new world generation")


def representation(row, hand, base, is_native, pair=False):
    require(row["equipment"][hand] and row["sourceEquipment"][hand] == base, "wrong hand or form")
    if is_native:
        require(row["equipment"][hand] == base, "standard equipment was unexpectedly replaced")
        if "privateEquipment" in row:
            require(row["privateEquipment"][hand] is None and not row["privateCount"], "unexpected extra weapon")
        return
    require(row["eitherHand"] and row["equipment"][hand] != base, "Either Hand representation absent")
    other = "right" if hand=="left" else "left"
    require(row["sourceEquipment"][other] == (base if pair else 0), "unexpected opposite hand equipment")
    if "privateEquipment" in row:
        info = row["privateEquipment"][hand]
        require(info and info["localId"] in ((0x801,0x803) if hand=="left" else (0x800,0x802)),
                "wrong private weapon record")
        require(row["privateCount"] == (2 if pair else 1) and info["hidden"] and info["modelMatches"] and info["damageMatches"],
                "wrong stock, visibility, model or damage")
        require(info["handSlot"] == (0x13F43 if hand=="left" else 0x13F42), "wrong equipment slot")


def relay(data, name, hand, key, base):
    first = data["Final equipment"]
    other = "right" if hand=="left" else "left"
    code = {"left":1,"right":2}
    rejected = data["Reject second copy"]
    stored = data["Observe proxy retirement"]
    last = data["Final transfer"]
    after = (rejected,stored,last)
    if "Observe restored equipment" in data:
        restored = data["Observe restored equipment"]
        transition({"Observe restored state":restored},first,after=after)
        representation(restored,hand,base,False)
        require(restored["counts"][str(base)]==1,"changed source stock after reload")
    else:
        related(first,*after)
    require(all(slot(row,key)["assignment"] == base and row["counts"][str(base)]==1 for row in after),
            "assignment or source stock changed during transfer")
    representation(rejected,hand,base,False)
    attempted = rejected["lastAction"]
    require((attempted["action"],attempted["outcome"],attempted["physicalHand"],attempted["base"],
             attempted["instance"]) == (4,3,code[other],base,slot(rejected,key)["instance"]),
            "missing single-copy denial")
    require(not any(stored["equipment"].values()) and not stored["privateCount"],"proxy was not retired")
    event(stored,3,code[hand],base,slot(stored,key))
    event(last,4,code[other],base,slot(last,key))
    representation(last,other,base,name=="shield" and other=="left")
    require(not last["equipment"][hand] and rejected["eventSequence"] < stored["eventSequence"] < last["eventSequence"],
            "incorrect hand transition")
    print("observed duplicate refusal, proxy cleanup and draw with",other)


def pair_stock(data, hand, base):
    other = "right" if hand=="left" else "left"
    key = "waist.right"
    spare,dual,one,empty = (data[name] for name in (
        "Two originals","Dual equipment","One original left","No original left"))
    related(data["Final transfer"],spare,dual,one,empty)
    for row,stock,held in ((spare,2,1),(dual,2,2),(one,1,1),(empty,0,0)):
        require(row["counts"].get(str(base),0)==stock and row["privateCount"]==held, "incorrect weapon count")
        require(slot(row,key)["assignment"] == base, "changed binding after inventory update")
    representation(spare,other,base,False)
    event(dual,4,1 if hand=="left" else 2,base,slot(dual,key))
    require(dual["eventSequence"] > spare["eventSequence"] and
            dual["equipment"][other] == spare["equipment"][other] != dual["equipment"][hand], "proxy reuse")
    for side in ("left","right"):
        representation(dual,side,base,False,pair=True)
    survivors = [k for k,v in one["equipment"].items() if v]
    require(len(survivors)==1 and one["equipment"][survivors[0]]==dual["equipment"][survivors[0]],
            "expected one remaining equipped copy")
    representation(one,survivors[0],base,False)
    require(not any(empty["equipment"].values()) and not any(empty["sourceEquipment"].values()),
            "equipment survived removal of originals")
    print("verified dual wield and retirement as original stock fell from two to one to zero")


def verify_loadout(row, reverse):
    shield, blade = 0x12EB6, 0x1359D
    expected = dict(left=blade,right=shield) if reverse else dict(left=shield,right=blade)
    require(row["sourceEquipment"]==expected and row["privateCount"]==(2 if reverse else 1),
            "mixed loadout mismatch")
    for hand,source in expected.items():
        equipped = row["equipment"][hand]
        info = row["privateEquipment"][hand]
        if hand=="left" and source==shield:
            require(equipped==source and info is None,"native shield replaced")
        else:
            require(equipped and equipped!=source and info and info["hidden"] and info["modelMatches"] and
                    info["damageMatches"] and info["handSlot"]==(0x13F43 if hand=="left" else 0x13F42),
                    "incorrect mixed representation")


def cold_pair(run):
    scenario = load(run/"scenario.json")
    fixture = scenario.get("fixture")
    if fixture is None:
        return False
    stem=fixture["saveStem"]
    require("startMode" not in scenario and re.fullmatch(r"Autotest_[A-Za-z0-9_]+_slot_checkpoint",stem),
            "unexpected initial loadout file")
    for ext in ("ess","skse"):
        content=(run/"test-profile"/"saves"/(stem+"."+ext)).read_bytes()
        require(content and hashlib.sha256(content).hexdigest()==fixture[ext+"Sha256"],"cold save digest mismatch")
    before = scenario["steps"][:next(i for i,s in enumerate(scenario["steps"]) if s["name"]=="Equipped Reverse")]
    require([s["name"] for s in before]==["Verify the alternate start","Check tracked hands","Initial player",
                                          "Settle cold load"],"unexpected steps before cold equipment check")
    return True


def loadout(data, cold=False):
    shield, blade = 0x12EB6, 0x1359D
    mirrored = data["Initial player"]["leftHanded"]
    require(cold or not mirrored, "left-handed comparison requires the same pinned loadout")
    actions=(("Stow greatsword",3,2,blade),("Stow shield",3,1,shield),
             ("Observe equipped main shield",4,2,shield),("Observe equipped offhand greatsword",4,1,blade),
             ("Stow returned shield",3,2,shield),("Stow returned greatsword",3,1,blade),
             ("Observe equipped main greatsword",4,2,blade),("Observe equipped offhand shield",4,1,shield))
    reverse,standard=data["Equipped Reverse"],data["Equipped Standard"]
    earlier = [] if cold else [data[step] for step,*_ in actions[:4]]
    returned=[data[step] for step,*_ in actions[4:]]
    related(data["Initial player"],*earlier,reverse,*returned,standard)
    if cold:
        require(reverse["lastAction"]["action"]==0 and "Observe restored state" not in data,
                "unexpected action before cold restore")
    for label,action,hand,base in actions[4 if cold else 0:]:
        row=data[label]
        event(row,action,3-hand if mirrored else hand,base,slot(row,"waist.left" if base==shield else "waist.right"))
    for row in (*earlier[1:],reverse,*returned,standard):
        require(slot(row,"waist.left")["assignment"]==shield and slot(row,"waist.right")["assignment"]==blade and
                all(row["counts"].get(str(k))==1 for k in (shield,blade)), "mixed loadout changed stock or slots")
    verify_loadout(reverse,True)
    if "Observe restored state" in data:
        restored=data["Restored loadout"]
        transition(data,reverse,after=(restored,))
        require(standard["vrifEpoch"]!=restored["vrifEpoch"],"not a new world")
        verify_loadout(restored,True)
        require(all(restored["counts"].get(str(k))==1 for k in (shield,blade)) and
                restored["equipment"]==reverse["equipment"],"original hand record or quantity lost")
    require(returned[0]["sourceEquipment"]==dict(left=blade,right=0) and returned[0]["privateCount"]==1 and
            not any(returned[1]["equipment"].values()) and returned[1]["privateCount"]==0,
            "returning a proxy affected the other hand or left a copy")
    verify_loadout(standard,False)
    print("shield and greatsword switched hands via the same two bindings")


def combined_stock(data):
    """An equipped pair and a filtered pouch must share one save without replacing each other."""
    filled = ("Observe after release potion", "Equipped Reverse", "Equipped Standard", "Restored loadout",
              "Stow reloaded shield", "Stow reloaded greatsword", "Observe overlap potion")
    later = ("Confirm withdrawal", "Confirm filter reset", "Confirm inactive bag")
    shield, blade = 0x12EB6, 0x1359D
    bag_form = data["Initial player"]["pouchForm"]
    require(bag_form and bag_form & 0xFFFFFF == 0x803, "no runtime bag in combined test")
    for key in (*filled, *later):
        row = data[key]
        require(row["eitherHand"] and row["pouchForm"] == bag_form and
                row["pouchWorn"] == (key != "Confirm inactive bag"), "companion lost at "+key)
        require(slot(row,"waist.left")["assignment"] == shield and
                slot(row,"waist.right")["assignment"] == blade, "belt bindings changed at "+key)
        require(all(row["counts"].get(str(k)) == 1 for k in (shield,blade,bag_form)),
                "stock changed at "+key)
        require(row["counts"].get(str(0x3EADD),0) == int(key in filled), "potion count changed at "+key)
        require(row["pouchFlags"] == (1 if key in later[1:] else 3), "filter changed at "+key)
    related(*(data[k] for k in filled[:3]))
    related(*(data[k] for k in (*filled[3:], *later)))
    for key,hand,base,zone in (("Stow reloaded shield",2,shield,"waist.left"),
                              ("Stow reloaded greatsword",1,blade,"waist.right")):
        event(data[key],3,hand,base,slot(data[key],zone))
    for key in ("Stow reloaded greatsword", *later):
        row = data[key]
        require(not row["privateCount"] and not any(row["equipment"].values()), "unexpected equipment at "+key)
    print("both weapon assignments, original counts and the worn bag survived one shared checkpoint")


def weapon(data, base, name, draw_name, hand):
    source = "left" if name == "shield" else "right"
    input_hand = 1 if source == "left" else 2
    key = "waist." + source
    before, stored, inside, drawn, released = [data[p] for p in (
        "Observe belt " + name, "Observe stow " + name, "Observe overlap " + draw_name,
        "Observe draw " + draw_name, "Observe equipped " + draw_name)]
    transition(data, before, stored, after=(inside, drawn, released))
    side = {"left":1, "right":2}[hand]
    require(slot(before, key)["insideHands"] & input_hand and before["equipment"][source] == base, "fixture")
    require(stored["equipment"][source] == 0, "did not stow")
    require(stored["eventSequence"] > before["eventSequence"], "no stow")
    event(stored, 3, input_hand, base, slot(stored, key))
    require(slot(inside, key)["insideHands"] & side, "target not reached")
    require(drawn["eventSequence"] > inside["eventSequence"], "no draw")
    event(drawn, 4, side, base, slot(drawn, key))
    for row in (stored, inside, drawn, released):
        require(slot(row, key)["assignment"] == base, "unintended reassignment")
        require(row["counts"].get(str(base),0) == before["counts"][str(base)] == 1, "source stock changed")
    for row in (drawn, released):
        representation(row, hand, base, name=="sword" or (name=="shield" and hand=="left"))
    print("observed", name, "stow and draw", hand, hex(base), "in", key)


def cancelled(data):
    previous=data["Initial player"]
    for hand,number in (("left",1),("right",2)):
        start,armed,both,after,final = [data[name+" "+hand] for name in (
            "Chest contact","Armed adjustment","Both buttons","After cancel","Unchanged chest")]
        related(previous,start,armed,both,after,final)
        key="chest."+hand
        for row in (start,armed,both,after,final):
            require(len(row["slots"])==4 and not row["pouchFlags"] and not row["eitherHand"] and
                    not any(s["assignment"] for s in row["slots"]), "cancel needs empty standalone slots")
            require(abs(math.dist(slot(row,"chest.left")["center"],slot(row,"chest.right")["center"])-22)<.35,
                    "changed chest layout after cancel")
        require(all(row["contact"][hand]=="vrif.player/"+key for row in (start,armed,both,final))
                and after["contact"][hand]=="", "incorrect chest reach")
        flags=[(row["hands"][hand]["grip"],row["hands"][hand]["trigger"]) for row in (start,armed,both,after,final)]
        require(flags==[(False,False),(True,False),(True,True),(False,False),(False,False)],
                "controller did not cancel a held grip")
        ev=armed["lastAction"]
        require((ev["action"],ev["outcome"],ev["physicalHand"],ev["instance"])==
                (5,1,number,slot(armed,key)["instance"]) and ev["frame"]>start["vrifFrame"] and
                armed["eventSequence"]==start["eventSequence"]+1,"adjustment not armed")
        require(all(row["eventSequence"]==armed["eventSequence"] and row["lastAction"]==ev
                    for row in (both,after,final)),"cancel still committed an action")
        previous=final
    print("trigger cancelled active chest adjustments on both hands")


def pelvis_centers(row, with_bag=False):
    """Express live slot centers in the independently sampled pelvis basis."""
    bone = row.get("pelvis")
    require(bone and bone["name"] == "NPC Pelvis [Pelv]", "missing player pelvis")
    m, p, scale = bone["matrix"], bone["position"], bone["scale"]
    require(len(m)==9 and len(p)==3 and all(math.isfinite(x) for x in [*m,*p,scale]) and scale > 0,
            "invalid pelvis transform")
    axes = [m[i:i+3] for i in (0,3,6)]
    def dot(a,b):
        return sum(x*y for x,y in zip(a,b,strict=True))
    require(all(abs(dot(a,b)-int(i==j)) < .001 for i,a in enumerate(axes) for j,b in enumerate(axes)),
            "invalid pelvis basis")
    determinant = (m[0]*(m[4]*m[8]-m[5]*m[7]) - m[1]*(m[3]*m[8]-m[5]*m[6]) + m[2]*(m[3]*m[7]-m[4]*m[6]))
    require(abs(determinant-1)<.001, "reflected pelvis basis")
    result = {}
    keys=[("waist.left","vrif.player"),("waist.right","vrif.player")]
    if with_bag:
        keys.append(("potion-bag","bodypouches2"))
    for key,provider in keys:
        point = slot(row,key,provider)["center"]
        require(len(point)==3 and all(math.isfinite(x) for x in point),"invalid zone position")
        world = [(x-y)/scale for x,y in zip(point,p,strict=True)]
        result[key] = [dot(world,m[i::3]) for i in range(3)]
    return result


def verify_pelvis(data, settings):
    expected = {item["id"]: editor_center(item) for item in settings["slots"]
                if item["anchor"]=="NPC Pelvis [Pelv]" and item["id"] in ("waist.left","waist.right")}
    require(len(expected)==2, "pelvis fixture requires both belt slots on the pelvis")
    # The scene and the SDK can sample consecutive animation frames. Half
    # a game unit is 1/16 of the default zone radius. Check settled poses.
    errors = []
    at = {key:pelvis_centers(data[key]) for key in
          ("Before move","After move","Inside moved slot","Inside original slot")}
    for key, local in at.items():
        errors.append(math.dist(local["waist.left"],expected["waist.left"]))
        if key in ("Before move","Inside original slot"):
            errors.append(math.dist(local["waist.right"],expected["waist.right"]))
    moved = at["After move"]["waist.right"]
    require(math.dist(moved,expected["waist.right"]) > 8, "right belt slot never moved in pelvis space")
    errors.append(math.dist(at["Inside moved slot"]["waist.right"],moved))
    require(max(errors)<.5, f"pelvis-local belt position error {max(errors):.4f}")
    print("measured belt motion on the player pelvis, maximum local deviation", round(max(errors),4))


def skse_records(raw):
    """Read the local SKSE VR 2.0.12 file, plugin and chunk headers without loading the game."""
    require(len(raw)>=20, "truncated SKSE header")
    signature,fmt,skse,game,total = struct.unpack_from("<4s4I",raw)
    require((signature,fmt,skse,game)==(b"SKSE",1,0x020000C0,0x010400F1), "unexpected SKSE fixture version")
    records = {}
    seen = set()
    pos = 20
    for _ in range(total):
        require(pos+12<=len(raw), "truncated SKSE plugin")
        owner,count,size = struct.unpack_from("<3I",raw,pos)
        pos+=12
        end=pos+size
        require(end<=len(raw) and count<=size//12, "invalid SKSE plugin length")
        tracked = owner in (0x534C5342,0x444E4845,0x42504348)
        if tracked:
            require(owner not in seen, "duplicate slot plugin")
            seen.add(owner)
        for _ in range(count):
            require(pos+12<=end, "truncated SKSE chunk")
            kind,version,length = struct.unpack_from("<3I",raw,pos)
            pos+=12
            require(pos+length<=end, "truncated SKSE record")
            if tracked:
                require((owner,kind) not in records, "duplicate slot record")
                records[owner,kind]=(version,raw[pos:pos+length])
            pos+=length
        require(pos==end, "unexpected SKSE plugin data")
    require(pos==len(raw), "unexpected SKSE trailer")
    return records


def check_saved_slots(records, data, case, settings=None):
    # BSPL stores assigned bases. The pouch owns a separate effect filter.
    vrif,gear,pouch = 0x534C5342,0x444E4845,0x42504348
    def record(owner,kind):
        require((owner,kind) in records and records[owner,kind][0]==1, "missing or incompatible slot record")
        return records[owner,kind][1]
    moving = case=="move"
    expected = {"waist.right":0x12EB7} if moving else {"waist.left":0x12EB6,"waist.right":0x1359D}
    bindings = record(vrif,0x4C505342)
    require(len(bindings)==68*len(expected) and
            {bindings[i:i+68] for i in range(0,len(bindings),68)} ==
            {struct.pack("<64sI",key.encode("ascii"),base) for key,base in expected.items()},
            "unexpected player binding in save")
    if moving:
        # BSCI v1 stores the slot pivot. The observed center additionally
        # includes the rotated region offset from the editor configuration.
        blob=record(vrif,0x49435342)
        head=struct.pack("<4s5I64s64s64s64s64s",b"BSCI",1,400,1,400,1,
                         b"vrif.player",b"wearer",b"waist.right",b"vrif.player",b"waist.right")
        require(len(blob)==416 and blob.startswith(head), "unexpected saved placement identity")
        saved=struct.unpack_from("<3f",blob,len(head))
        right=next(s for s in settings["slots"] if s["id"]=="waist.right")
        center=[x+(y-z) for x,y,z in zip(saved,editor_center(right),right["position"],strict=True)]
        for label in ("After move","Inside moved slot"):
            row=data[label]
            error=math.dist(center,pelvis_centers(row)["waist.right"])
            require(error < .5 and slot(row,"waist.right")["assignment"]==0x12EB7,
                    "saved placement does not match "+label)
            print("saved sword position vs",label,round(error,6))
        return
    row=data["Equipped Reverse"]
    originals=[0]*4
    for hand in ("right","left"):
        index=(row["equipment"][hand] & 0xFFFFFF)-0x800
        require(0<=index<4 and not originals[index], "unexpected private hand record")
        originals[index]=row["sourceEquipment"][hand]
    require(sorted(originals)==[0,0,0x12EB6,0x1359D] and record(gear,0x58485045)==struct.pack("<4I",*originals),
            "saved equipment does not identify the two originals")
    if case=="combined":
        # BP2A v1. One assignment, codec index 1, empty exact item,
        # one AlchRestoreHealth effect from the vanilla Skyrim master.
        value=record(pouch,0x42503241)
        effect=struct.pack("<7I",1,1,0,0,1,0x3EB15,10)
        require(value.startswith(effect) and value[len(effect):].lower()==b"skyrim.esm", "saved potion effect mismatch")
    print("matched saved player bindings and companion records for",case)


def verify_checkpoint(run, data, case, settings=None):
    require(re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{6}",run.name), "unexpected run ID")
    stem="Autotest_"+run.name.replace("-","_")+"_slot_checkpoint"
    saves=run/"test-profile"/"saves"
    ess,skse=(saves/(stem+ext) for ext in (".ess",".skse"))
    for file in (ess,skse):
        require(file.is_file() and file.resolve().parent==saves.resolve() and file.stat().st_size>0,
                "missing disposable checkpoint "+file.name)
    check_saved_slots(skse_records(skse.read_bytes()),data,case,settings)


def draw_intervals(records):
    """Driver publication timing only. These stamps cannot prove contact or a successful draw."""
    phase = ""
    last_press = None
    for item in records:
        if item["kind"] == "phase":
            phase = item.get("name","")
            if last_press and phase != "scenario: Draw " + last_press[0]:
                last_press = None
        elif item["kind"] == "driver":
            if phase.startswith("scenario: Grip "):
                last_press = phase.removeprefix("scenario: Grip "), item["at"]
            elif last_press:
                yield last_press[0], item["at"] - last_press[1]
                last_press = None


def verify_draw_gestures(data):
    """Diagnose a long grip while its exact trace is available, even after an aborted scenario."""
    for label,row in data.items():
        if not label.startswith("Observe draw "):
            continue
        name = label.removeprefix("Observe draw ")
        start = data.get("Observe overlap "+name)
        require(start is not None, "no pre-grip contact sample for "+name)
        related(start,row)
        for current in (row,data.get("Observe equipped "+name)):
            if current and current["eventSequence"] > start["eventSequence"]:
                require(current["lastAction"]["action"] not in (5,6,7),
                        "adjustment or reset instead of withdrawal: "+name)


def verify_belt_motion(before, moved, reset, settings):
    # VRIK can rotate or lower the entire pelvis when a weapon is drawn or
    # stowed. Compare both slots on their shared bone. Require the authored
    # separation as well as direction, so a mirrored position cannot pass.
    def offset(row):
        if "pelvis" in before:
            centers = pelvis_centers(row)
            left,right = centers["waist.left"],centers["waist.right"]
        else:
            left,right = [slot(row,"waist."+hand)["center"] for hand in ("left","right")]
        return [r-l for r,l in zip(right,left,strict=True)]
    start = editor_geometry(settings,before)
    final = editor_geometry(settings,reset)
    original = offset(before)
    require(math.dist(original,offset(moved)) > 8, "no physical relocation relative to the other belt slot")
    require(math.dist(original,offset(reset)) < 4, "reset missed authored direction")
    print("waist separation before and after reset", round(start,4), round(final,4))


def motion(data, settings):
    before, moving, changed, inside, reset, original = [data[key] for key in (
        "Before move","Moving","After move","Inside moved slot","After reset","Inside original slot")]
    transition(data, before, moving, changed, after=(inside, reset, original))
    def belt(row):
        return slot(row, "waist.right")
    require(belt(before)["insideHands"] & 2 and belt(inside)["insideHands"] & 2, "hand did not reach zone")
    event(changed, 6, 2, 0, belt(changed))
    event(reset, 7, 2, 0, belt(reset))
    verify_belt_motion(before, inside, original, settings)
    require(belt(original)["insideHands"] & 2, "original position unavailable")
    if "Equipped before moving" in data:
        base=0x12EB7
        equipped, drawn, released, stowed = [data[k] for k in ("Equipped before moving","Observe draw moved sword",
            "Observe equipped moved sword","Stowed at new position")]
        related(equipped,before)
        related(inside,drawn,released,stowed,reset,original)
        require(equipped["equipment"]["right"]==base and before["equipment"]["right"]==0,"fixture not stowed")
        event(before,3,2,base,belt(before))
        require(all(belt(row)["assignment"]==base for row in (before,changed,inside,drawn,released,stowed)),
                "moving or using an assigned slot changed its binding")
        require(all(row["counts"].get(str(base))==1 for row in (equipped,before,changed,inside,drawn,stowed,original)),
                "source sword lost or duplicated")
        event(drawn,4,2,base,belt(drawn))
        representation(released,"right",base,True)
        event(stowed,3,2,base,belt(stowed))
        require(not stowed["equipment"]["right"] and not belt(original)["assignment"], "reset left a binding")
        print("observed assignment, retrieval and stow at a customized location followed by reset")
    print("observed moving a belt slot, re-entering and restoring its position")


def independent_potion(data, hand, evidence, mixed=False):
    names = ["Before grab potion","Actual hold potion","Observe in zone potion","Observe after release potion"]
    if "Observe after release magicka" in data:
        names += ["Before grab magicka","Actual hold magicka","Observe in zone magicka","Observe after release magicka"]
    if "Observe restored state" in data:
        names.append("Observe restored state")
    names += ["Observe overlap potion","Observe draw potion","Observe equipped potion"]
    if mixed:
        names.extend(["Observe overlap stronger bottle","Observe draw stronger bottle","Observe equipped stronger bottle"])
    observations = []
    for name in names:
        base = str(0x3EAE0 if name.endswith("magicka") else 0x3EADE if name.endswith("stronger bottle") else 0x3EADD)
        own = data[name]
        sample = evidence("Independent "+name)["result"]
        require(sample["ok"] and sample["readOnly"] and sample["provider"] == "autotest_higgs", name)
        require(sample["actor"] == own["actor"] and sample["process"] == own["process"] and
                sample["lifecycleEpoch"] == own["lifecycleEpoch"], "different game, player or epoch")
        require(sample["sample"]["producerMonotonicNs"] >= own["sample"]["producerMonotonicNs"], "stale sample")
        h = sample["higgs"]
        require(h["complete"] and h["coherent"] and not h["overflow"] and not h["invalidEvents"],
                "incomplete HIGGS history")
        require(h["inventoryStatus"] == "available" and
                h["countByBase"][base] == h["count"] == own["counts"].get(base,0), "inventory mismatch")
        for side in ("left","right"):
            state = own["hands"][side]
            require(h[side]["holding"] == state["holding"] and h[side]["held"] == state["held"],
                    "independent hand mismatch at "+name)
        require([e["seq"] for e in h["events"]] == list(range(1,h["lastSeq"]+1)), "non-contiguous HIGGS history")
        require(all(e["lifecycleEpoch"] == sample["lifecycleEpoch"] and e["producerFrame"] > 0
                    for e in h["events"]), "stale HIGGS event")
        observations.append(h)

    def edge(first, second, kind, side, actual):
        require(second["events"][:first["lastSeq"]] == first["events"], "HIGGS event history changed")
        delta = second["events"][first["lastSeq"]:]
        hand_events = [e for e in delta if e["physicalHand"] == side]
        require(len(hand_events)==1 and hand_events[0]["kind"]==kind and hand_events[0]["identityKnown"] and
                all(hand_events[0][key]==actual[key] for key in ("baseFormId","refFormId","handle")),
                "no unique independent "+kind+" on "+side)

    for i in ([0,4] if "Observe after release magicka" in data else [0]):
        start, held, near, stored = observations[i:i+4]
        edge(start, held, "grabbed", "right", held["right"]["held"])
        edge(near, stored, "dropped", "right", held["right"]["held"])
    first_draw = len(observations) - (6 if mixed else 3)
    for offset in range(first_draw,len(observations),3):
        inside, drawn, released = observations[offset:offset+3]
        edge(inside, drawn, "grabbed", hand, drawn[hand]["held"])
        edge(drawn, released, "dropped", hand, drawn[hand]["held"])
    print("independent HIGGS history confirms all grabs, drops and player counts")


def mixed_potion(data, hand, evidence):
    for name in ("potion","stronger bottle"):
        if "Still held "+name in data:
            draw,side,release=[data[step+name] for step in ("Observe draw ","Still held ","Observe equipped ")]
            related(draw,side,release)
            require(side["hands"][hand]["holding"] and not side["contact"][hand] and
                    draw["hands"][hand]["held"]==side["hands"][hand]["held"] and
                    not release["hands"][hand]["holding"],"lost a bottle before release")
    weak, strong, magicka, poison = (str(i) for i in (0x3EADD,0x3EADE,0x3EAE0,0x3A5A4))
    def stock(name, small, large):
        counts = data[name]["counts"]
        require([counts.get(k,0) for k in (weak,strong,magicka,poison)] == [small,large,1,1],
                "wrong filtered stock at "+name)
    for name in ("Mixed bag inventory","Observe overlap potion"):
        stock(name,1,1)
    if "Observe restored state" in data:
        stock("Observe restored state",1,1)
    for name in ("Observe draw potion","Confirm withdrawal","Observe overlap stronger bottle"):
        stock(name,0,1)
    for name in ("Observe draw stronger bottle","Observe equipped stronger bottle",
                 "Confirm stronger withdrawal","Reject empty bag","Confirm filter reset","Confirm inactive bag"):
        stock(name,0,0)
    first,inside,drawn,released,empty = [data[name] for name in ("Confirm withdrawal",
        "Observe overlap stronger bottle","Observe draw stronger bottle","Observe equipped stronger bottle",
        "Reject empty bag")]
    related(first,inside,drawn,released,empty)
    side = 1 if hand=="left" else 2
    event(drawn,8,side,int(strong),slot(drawn,"potion-bag","bodypouches2"))
    held = drawn["hands"][hand]["held"]
    returned = evidence("Read returned HIGGS stronger bottle")["returned"]
    require(inside["eventSequence"]<drawn["eventSequence"]<empty["eventSequence"] and
            drawn["hands"][hand]["holding"] and held and held["baseFormId"]==int(strong) and held["handle"] and returned and
            int(returned["formId"],16)==held["refFormId"]==drawn["lastAction"]["reference"] and
            not released["hands"][hand]["holding"],"second withdrawal missing or ambiguous")
    print("verified weaker then stronger healing, magicka and poison untouched")


def wrong_effect(data, evidence):
    stored, before, held, near, after = [data[name] for name in (
        "Observe after release potion","Before grab magicka","Actual hold magicka",
        "Observe in zone magicka","Observe after release magicka")]
    related(stored,before,held,near,after)
    source=int(evidence("Place one magicka")["reference"]["id"],16)
    actual=held["hands"]["right"]["held"]
    require(actual and actual["handle"] and actual["refFormId"]==source and actual["baseFormId"]==0x3EAE0 and
            int(evidence("Read HIGGS hold magicka")["returned"]["formId"],16)==source and
            near["hands"]["right"]["held"]==actual and not after["hands"]["right"]["holding"],
            "wrong-effect bottle identity")
    bag=slot(near,"potion-bag","bodypouches2")
    action=after["lastAction"]
    require(bag["insideHands"] & 2 and near["eventSequence"]<after["eventSequence"] and
            (action["action"],action["outcome"],action["physicalHand"],action["instance"],action["reference"],
             action["base"])==(2,3,2,bag["instance"],source,0x3EAE0), "wrong-effect refusal missing")
    world=after["rejectedWorld"]
    require(world["loaded"] and not world["disabled"] and not world["deleted"] and
            all(world[key]==actual[key] for key in ("refFormId","handle","baseFormId")),
            "rejected bottle missing from world")
    require(stored["pouchFlags"]==3 and stored["counts"].get(str(0x3EADD))==1 and
            not stored["counts"].get(str(0x3EAE0),0),"unexpected deposit baseline")
    mixed=data.get("Mixed bag inventory")
    baseline=stored
    if mixed and mixed["vrifFrame"] < before["vrifFrame"]:
        related(stored,mixed,before)
        require(mixed["counts"].get(str(0x3EAE0))==1,"mixed control requires one owned magicka")
        baseline=mixed
    for row in (before,held,near,after):
        require(row["pouchFlags"]==3 and row["counts"]==baseline["counts"],
                "rejected bottle changed stock or filter")
    print("wrong-effect bottle rejected with original world identity and no inventory gain")


def bag_motion(data):
    before,armed,moved,inside,reset=[data[label] for label in ("Grip filled pouch here","Adjust filled pouch",
        "Moved filled pouch","Observe overlap potion","Confirm filter reset")]
    transition(data,before,armed,moved,after=(inside,reset))
    def bag(row):
        return slot(row,"potion-bag","bodypouches2")
    def relative(row):
        # Resolve axial and radial coordinates about the line through both belt anchors.
        # Their distance is a lower bound on motion in the pelvis frame, independent of yaw.
        left,right=[slot(row,"waist."+hand)["center"] for hand in ("left","right")]
        width=math.dist(left,right)
        require(abs(width-26)<.35, "changed belt geometry in the stock pouch scenario")
        a,b=[math.dist(bag(row)["center"],p) for p in (left,right)]
        along=(a*a-b*b+width*width)/(2*width)
        return along,math.sqrt(max(0,a*a-along*along))
    event(moved,6,2,0,bag(moved))
    require(armed["lastAction"]["action"]==5 and armed["lastAction"]["instance"]==bag(armed)["instance"],
            "pouch adjustment missing")
    require(all(row["pouchFlags"]==3 and row["counts"].get(str(0x3EADD))==1 for row in (before,armed,moved,inside)),
            "moving the pouch changed its filter or stock")
    displacement=math.dist(relative(before),relative(moved))
    require(displacement>10, "insufficient pouch movement relative to belt")
    for row in (data.get("Observe restored state",inside),inside):
        require(math.dist(relative(moved),relative(row))<1, "pouch position not retained")
    require(math.dist(relative(before),relative(reset))<1, "pouch did not return to belt")
    print("filled pouch moved at least",round(displacement,2),"units, both belt distances retained and reset")


def paired_stows(data):
    contact,pressed,stored=[data[k] for k in ("Two belt contacts","Both pressed","Two stows")]
    related(contact,pressed,stored)
    frames=[]
    for index,hand,base in ((1,"left",0x12EB6),(2,"right",0x12EB7)):
        key="waist."+hand
        require(contact["equipment"][hand]==pressed["equipment"][hand]==base and
                not stored["equipment"][hand] and not slot(contact,key)["assignment"] and
                slot(stored,key)["assignment"]==base,hand+" stow not observed")
        require(not contact["hands"][hand]["grip"] and pressed["hands"][hand]["grip"] and
                not stored["hands"][hand]["grip"],hand+" grip edges missing")
        require(all(slot(row,key)["insideHands"] & index for row in (contact,pressed,stored)),hand+" left belt")
        r=stored["receipts"][hand]
        require((r["action"],r["outcome"],r["base"],r["instance"],r["physicalHand"])==
                (3,2,base,slot(stored,key)["instance"],index) and r["epoch"]==stored["vrifEpoch"] and
                pressed["vrifFrame"]<r["frame"]<=stored["vrifFrame"] and r["sequence"]>pressed["eventSequence"],
                hand+" stow receipt mismatch")
        frames.append(r["frame"])
    print("physical stow frames", *frames)
    require(frames[0]==frames[1],"hands resolved on different frames")


def stock_intersection(row):
    centers=pelvis_centers(row,with_bag=True)
    hand=row["hands"]["right"]
    require(hand["poseValid"],"no physical right hand")
    distances=[]
    for key,provider,center,r in (("waist.right","vrif.player",(13,14,0),8),
                                  ("potion-bag","bodypouches2",(18,0,-4),9)):
        target=slot(row,key,provider)
        require(math.dist(centers[key],center)<.5 and abs(target["radius"]-r*row["pelvis"]["scale"])<.01,
                key+" differs from stock pelvis geometry")
        distance=math.dist(target["center"],hand["position"])
        require(distance<=target["radius"],"hand outside stock "+key)
        distances.append(round(distance,4))
    return distances


def paired_overlap(data, stock=False):
    first="Worn bag and slot" if stock else "Right belt at hip"
    at_hip,armed,stored,bottle,deposit=[data[k] for k in (first,"Two zones with sword",
        "Sword on belt","Observe in zone potion","Observe after release potion")]
    related(at_hip,armed,stored,bottle,deposit)
    if stock:
        require(not armed["eventSequence"] and not slot(armed,"waist.right")["assignment"],
                "right belt had been edited or assigned before the stock test")
    else:
        event(at_hip,6,2,0,slot(at_hip,"waist.right"))
    for row in (armed,stored,bottle,deposit):
        require(row["contact"]["right"]=="multiple" and slot(row,"waist.right")["insideHands"]&2 and
                slot(row,"potion-bag","bodypouches2")["insideHands"]&2,"missing belt/pouch intersection")
        if stock:
            print("stock belt/pouch distances", row["vrifFrame"], stock_intersection(row))
    target=slot(stored,"waist.right")
    event(stored,3,2,0x12EB7,target)
    require(stored["lastAction"]["frame"]>armed["vrifFrame"] and armed["equipment"]["right"]==0x12EB7 and
            not stored["equipment"]["right"] and stored["pouchFlags"]==1,"sword was not stowed in the belt")
    event(deposit,2,2,0x3EADD,slot(deposit,"potion-bag","bodypouches2"))
    require(deposit["lastAction"]["frame"]>bottle["vrifFrame"] and
            slot(deposit,"waist.right")["assignment"]==target["assignment"]==0x12EB7 and
            deposit["pouchFlags"]==3,"potion replaced the sword")
    print("verified wearable pouch and", "stock" if stock else "moved", "belt overlap for sword and potion")


def potion_receipt(row, hand, obj, captured, other=False):
    """Tie a receipt to an observed HIGGS identity on its own side of the inventory."""
    r=row["receipts"][hand]
    side=1 if hand=="left" else 2
    disposition=(8,2,side,0) if captured else (2,2,0,0)
    if other:
        require(captured, "cross-hand outcome is only meaningful after withdrawal")
        disposition=(8,6,3-side,3)
    require(r["sequence"]==row["eventSequence"] and r["physicalHand"]==side and
            (r["base"],r["reference"],r["handle"])==(obj["baseFormId"],obj["refFormId"],obj["handle"]) and
            (r["action"],r["outcome"],r["heldBy"],r["reason"])==disposition,
            "potion receipt does not identify the observed bottle and hand")


def nearby_capture(armed, draw, end):
    """The initiating hand and the hand that actually closed on the bottle can differ."""
    related(armed,draw,end)
    require(armed["contact"]["right"]=="bodypouches2/potion-bag" and
            armed["hands"]["right"]["grip"] and not armed["hands"]["left"]["grip"] and
            not any(h["holding"] for h in armed["hands"].values()), "wrong initiating hand or zone")
    require(all(h["poseValid"] and h["grip"] for h in draw["hands"].values()) and
            not any(h["grip"] or h["holding"] for h in end["hands"].values()),
            "missing paired press or release")
    holders = [name for name,h in draw["hands"].items() if h["holding"]]
    require(len(holders)==1, "one physical holder required")
    r=draw["receipts"]["right"]
    require(armed["eventSequence"]+1==r["operation"]==r["sequence"]-1 and
            end["eventSequence"]==r["sequence"] and
            armed["vrifFrame"]<r["frame"]<=draw["vrifFrame"], "missing, late or repeated operation")
    return holders[0]


def potion(run, data, hand, loose=False):
    def evidence(name):
        index = next(i for i,s in enumerate(load(run/"scenario.json")["steps"]) if s["name"] == name)
        return load(run/f"step-{index:03}.json")
    base = 0x3EADD
    before, held, near, stored, inside, drawn, released = [data[key] for key in (
        "Before grab potion","Actual hold potion","Observe in zone potion","Observe after release potion",
        "Observe overlap potion","Observe draw potion","Observe equipped potion")]
    transition(data, before, held, near, stored, after=(inside, drawn, released))
    def bag(row):
        if loose:
            return slot(row,"waist.right")
        require(row["pouchWorn"], "bag absent")
        return slot(row, "potion-bag", "bodypouches2")
    def stock(row):
        return row["counts"].get(str(base),0)
    source = int(evidence("Place one potion")["reference"]["id"],16)
    require(int(evidence("Read HIGGS hold potion")["returned"]["formId"],16) == source, "wrong HIGGS reference")
    ref = held["hands"]["right"]["held"]
    require(ref and ref["handle"] and ref["baseFormId"] == base and ref["refFormId"] == source, "wrong bottle")
    require(ref == near["hands"]["right"]["held"] and bag(near)["insideHands"] & 2, "lost bottle or zone")
    if loose:
        loose_potion(data,hand)
    else:
        require(before["pouchFlags"] == 1 and stored["pouchFlags"] == inside["pouchFlags"] == 3, "filter")
    event(stored, 2, 2, base, bag(stored))
    require(stored["lastAction"]["reference"] == source and not stored["hands"]["right"]["holding"], "source")
    require(stock(before) == stock(near) == 0 and stock(stored) == stock(inside) == 1, "pickup count")
    side = 1 if hand == "left" else 2
    close = "Right armed for draw" in data
    holder = hand
    if close:
        require(hand=="right" and not loose and stock(data["Right armed for draw"])==1,
                "unexpected close-hand setup")
        holder = nearby_capture(data["Right armed for draw"], drawn, released)
    if holder==hand:
        event(drawn, 8, side, base, bag(drawn))
    else:
        require(drawn["lastAction"]["instance"]==bag(drawn)["instance"] and drawn["receiptsCoherent"],
                "wrong source of cross-hand withdrawal")
    output = drawn["hands"][holder]["held"]
    require(output and output["handle"] and output["baseFormId"] == base, "no held potion")
    require(output["refFormId"] == drawn["lastAction"]["reference"], "unexpected held reference")
    if stored.get("receiptsCoherent") or drawn.get("receiptsCoherent"):
        potion_receipt(stored,"right",ref,False)
        potion_receipt(drawn,hand,output,True,holder!=hand)
        print("potion receipt handles verified before and after inventory",ref["handle"],output["handle"])
    returned = evidence("Read returned HIGGS potion")["returned"]
    if close:
        other = evidence("Read left HIGGS potion")["returned"]
        if holder=="left":
            returned,other=other,returned
        require(other is None, "the other HIGGS hand also reports an object")
    require(returned and int(returned["formId"],16) == output["refFormId"], "HIGGS did not confirm the output")
    require(stock(drawn) == stock(released) == 0 and not released["hands"][holder]["holding"], "withdrawal")
    print("one potion withdrawn, requested",hand,"held by",holder,hex(source),hex(output["refFormId"]))
    if any(s["name"]=="Observe after release magicka" for s in load(run/"scenario.json")["steps"]):
        wrong_effect(data,evidence)
    mixed = any(s["name"]=="Mixed bag inventory" for s in load(run/"scenario.json")["steps"])
    if mixed:
        mixed_potion(data, hand, evidence)
    if any(row["name"]=="Moved filled pouch" for row in load(run/"scenario.json")["steps"]):
        bag_motion(data)
    if any(row["name"].startswith("Independent ") for row in load(run/"scenario.json")["steps"]):
        independent_potion(data, holder, evidence, mixed)
    elif close:
        raise ValueError("missing independent close-hand witness")
    if any(row["name"]=="Confirm inactive bag" for row in load(run/"scenario.json")["steps"]):
        empty,clear,removed = [data[key] for key in ("Reject empty bag","Confirm filter reset","Confirm inactive bag")]
        related(released,empty,clear,removed)
        denied = empty["lastAction"]
        require((denied["action"],denied["outcome"],denied["physicalHand"],denied["base"],denied["instance"])
                == (4,3,side,0,bag(empty)["instance"]), "missing empty-bag rejection")
        require(released["eventSequence"] < empty["eventSequence"] < clear["eventSequence"], "stale bag events")
        event(clear,7,2,0,bag(clear))
        require(empty["pouchFlags"]==3 and clear["pouchFlags"]==removed["pouchFlags"]==1,"filter reset failed")
        require(not removed["pouchWorn"] and not slot(removed,"potion-bag","bodypouches2")["available"],
                "inactive bag still present")
        for row in (empty,clear,removed):
            require(not stock(row) and not any(h["holding"] for h in row["hands"].values()), "duplicate potion")
            require(row["counts"].get(str(row["pouchForm"]))==1,"bag quantity changed")
        print("verified empty rejection, filter reset and zone removal on unequip")


def loose_potion(data,hand):
    """Standalone player slots retain a base binding after the last bottle is gone."""
    before,stored,inside,drawn,confirmed,empty = [data[k] for k in (
        "Before grab potion","Observe after release potion","Observe overlap potion",
        "Observe draw potion","Confirm withdrawal","Reject empty belt")]
    related(inside,drawn,confirmed,empty)
    for row in data.values():
        require(not row["eitherHand"] and not row["pouchFlags"] and len(row["slots"])==4,
                "a consumer was loaded for the standalone fixture")
    base=0x3EADD
    target=slot(empty,"waist.right")
    mask=1 if hand=="left" else 2
    require(slot(before,"waist.right")["assignment"]==0 and slot(inside,"waist.right")["insideHands"] & mask,
            "standalone belt preparation")
    require(all(slot(row,"waist.right")["assignment"]==base for row in (stored,inside,drawn,confirmed,empty)),
            "standalone binding lost")
    denied=empty["lastAction"]
    require((denied["action"],denied["outcome"],denied["physicalHand"],denied["base"],denied["instance"])
            ==(4,3,mask,base,target["instance"]) and denied["frame"]>confirmed["vrifFrame"],
            "standalone belt did not refuse another draw")
    require(not empty["counts"].get(str(base),0) and not any(h["holding"] for h in empty["hands"].values()),
            "standalone extra bottle")
    print("standalone binding preserved, missing item rejected")


def vfs_winner(run, path):
    dispatches = [json.loads(line) for line in (run/"steps.jsonl").read_text(encoding="utf-8").splitlines()
                  if "skse-predispatch-vfs-verified" in line]
    winners = [f for step in dispatches if step["kind"] == "skse-predispatch-vfs-verified"
               for f in step["observation"]["files"] if f["path"].casefold() == path.casefold()]
    require(len(winners) == 1 and winners[0]["status"] == "verified", "missing VFS input " + path)
    return winners[0]


def editor_center(row):
    """Independent XYZ rotations around the authored pivot in the anchor's frame."""
    x,y,z = row.get("regionCenter",[0,0,0])
    a,b,c = map(math.radians,row.get("rotation",[0,0,0]))
    y,z = y*math.cos(a)-z*math.sin(a), y*math.sin(a)+z*math.cos(a)
    x,z = x*math.cos(b)+z*math.sin(b), z*math.cos(b)-x*math.sin(b)
    x,y = x*math.cos(c)-y*math.sin(c), x*math.sin(c)+y*math.cos(c)
    return [p+d for p,d in zip(row["position"],(x,y,z),strict=True)]


def editor_geometry(settings, row):
    """A pair on one bone has invariant spacing despite player movement."""
    entries = {s["id"]:s for s in settings["slots"]}
    left,right = [entries["waist."+hand] for hand in ("left","right")]
    require(left["anchor"] == right["anchor"], "editor test needs a common waist anchor")
    expected = math.dist(editor_center(left), editor_center(right))
    a,b = [slot(row, s["id"]) for s in (left,right)]
    scale = b["radius"]/right["radius"]
    require(scale > 0 and abs(a["radius"]-scale*left["radius"]) < 0.001,"editor radius mismatch")
    distance = math.dist(a["center"],b["center"])/scale
    require(abs(expected-distance) < 0.01, f"expected belt spacing {expected}, got {distance}")
    return distance


def verify_editor(run, path):
    raw = path.read_bytes()
    winner = vfs_winner(run, "SKSE/Plugins/BodySlots/player-slots.json")
    require(hashlib.sha256(raw).hexdigest() == winner["sha256"],"VFS does not contain this export")
    settings = json.loads(raw)
    print("verified exact settings in the active VFS", path.name)
    return settings


def verify_input(data, outside):
    """The stationary RealmLorkhan fixture starts upright without intentional jump input."""
    edges = ("During outside press", "Before outside release", "Early outside release")
    captured = any(name in data for name in edges)
    control = ("Before outside press", *(edges if captured else ()), "After outside press", "After outside settle")
    height = data["Initial player"]["actorZ"]
    for name,row in data.items():
        if name in control:
            continue
        require(row["sneaking"] is False and abs(row["actorZ"]-height)<8,
                f"unexpected player stance or vertical movement at {name}")
    print("stationary actor stayed upright at slot observations")
    if outside:
        before,*responses = [data[k] for k in control]
        related(before,*responses)
        if captured:
            require([data[k]["hands"]["left"]["grip"] for k in control]==[False,True,True,False,False,False],
                    "outside grip not observed")
        for row in (before,*responses):
            require(not any(s["insideHands"] for s in row["slots"]), "outside control overlaps a slot")
            require(row["eventSequence"] == before["eventSequence"], "outside press triggered a slot action")
        require(not before["sneaking"] and abs(before["actorZ"]-height)<8, "invalid outside baseline")
        require(any(row["sneaking"] or abs(row["actorZ"]-before["actorZ"])>=8 for row in responses),
                "native jump or sneak outside slots not observed")
        print("observed native secondary grip effect away from all slots")


def bag_recipe(row):
    recipe=row.get("pouchRecipe")
    require(recipe and recipe["output"]==row["pouchForm"] and recipe["quantity"]==1 and
            recipe["workbench"]==0x7866A and recipe["slotMask"]==1<<30 and recipe["conditions"] is False,
            "unexpected recipe, station, conditions or armor slot")
    require(recipe["required"]==2 and sorted((x["id"],x["quantity"]) for x in recipe["ingredients"])==
            [(0x800E4,1),(0xDB5D2,1)], "wrong tanning rack ingredients")
    print("loaded recipe resolves to one bag in slot 60 from one leather and one strip")


def holder(data):
    worn, moving, front, removed = (data[n] for n in
        ("Worn bag and slot","Moving bag","Front bag","Confirm inactive bag"))
    related(worn, moving, front, removed)
    a,b,c = (slot(v,"potion-bag","bodypouches2") for v in (worn,front,removed))
    require(worn["pouchWorn"] and front["pouchWorn"] and not removed["pouchWorn"],"wrong holder state")
    require(a["available"] and b["available"] and not c["available"],"holder availability")
    require(a["insideHands"] == b["insideHands"] == 2, "missing right hand at holder")
    require(moving["lastAction"]["action"] == 5 and moving["lastAction"]["instance"] == a["instance"],
            "wrong moving slot")
    event(front,6,2,0,b)
    require(a["instance"] == b["instance"] and math.dist(a["center"],b["center"]) > 25,
            "no substantial holder movement")
    print("worn holder moved forward by hand and deactivated on removal")


def scene_model(row, current, visible):
    if "presentations" not in row:
        return  # Older observer packets have only the adapter acknowledgement.
    items = [p for p in row["presentations"] if p["instance"]==str(current["instance"]) and not p["hidden"]]
    require(row["sceneLoaded"] and len(items)==int(visible), "wrong visible wrapper count")
    if items:
        item=items[0]
        require(all(math.isfinite(n) for n in [*item["center"],*item["position"],item["radius"]]) and
                item["radius"]>0, "invalid model bounds")
        # In these vanilla fixtures the mesh intersects the grab sphere.
        # A valid wrapper transform alone does not locate the geometry.
        gap = math.dist(item["center"],current["center"])
        require(gap<=item["radius"]+current["radius"], f"{current['id']} model center {gap:.2f} units from slot")
        if "models" in item:
            require(len(item["models"])==1 and not item["models"][0]["hidden"] and
                    not item["models"][0]["physics"] and
                    math.dist(item["position"],item["models"][0]["world"])<0.05 and
                    math.hypot(*item["models"][0]["local"])<0.01, "misplaced or physical display mesh")


def mounted_gear(row, stock=None):
    """Check the actual biped clone in both skeletons of the VR fixture."""
    require(row.get("drawn") and set(row.get("bipeds",{}))=={"first","third"},
            "drawn equipment skeletons unavailable")
    for rig,body in row["bipeds"].items():
        for hand,expected in (("right","WEAPON"),("left","SHIELD")):
            form = row["equipment"][hand]
            if not form:
                continue
            parts=[p["node"] for p in body["parts"] if p["form"]==form]
            require(len(parts)==1 and parts[0] and not parts[0]["hidden"],f"{rig} {hand} model absent")
            node, socket = parts[0], body.get(expected)
            require(socket and node["parent"]==expected and math.dist(node["position"],socket["position"])<3,
                    f"{rig} {hand} model attached to {node['parent']} instead of {expected}")
            require(0 < node["scale"] < 4 and 0 < node["radius"] < 150 and
                    math.dist(node["position"],node["center"]) <= node["radius"]+3, "invalid equipment bounds")
            if "attachments" in body:
                require(body["attachments"].get(expected,[]).count(node["name"])==1, "ambiguous attachment")
            source = row["sourceEquipment"][hand]
            # Vanilla VR world meshes. A fallback sword left over after a
            # reload can have the correct form, slot and parent but wrong size.
            sizes = {0x12EB6:21.88,0x1359D:56.96,0x13980:54.86,0x13981:52.65}
            if source in sizes:
                radius=node["radius"]/node["scale"]
                require(abs(radius-sizes[source])<.3, f"{rig} {hand} unexpected mesh radius {radius:.2f}")
                if stock is not None and source in (0x1359D,0x13980,0x13981):
                    original=[p["node"] for p in stock["bipeds"][rig]["parts"] if p["form"]==source]
                    require(source in stock["equipment"].values() and len(original)==1 and original[0] and
                            original[0]["scale"]>0, f"{rig} original two-handed model missing")
                    baseline=original[0]["radius"]/original[0]["scale"]
                    require(abs(radius-baseline)<.1, f"{rig} {hand} model differs from equipped original")
            if source == 0x12EB6:
                if hand=="right":
                    # Outward normal of the stock mesh in drawn weapon coordinates.
                    z=(-1 if row.get("leftHanded") else 1)*math.sqrt(.75)
                    for col,target in enumerate((.5,0,z)):
                        dot=sum(a*b for a,b in zip(node["matrix"][2::3],socket["matrix"][col::3]))
                        require(abs(dot-target)<.02, "wrong shield facing")


def presented_hands(row):
    """Compare logical biped sockets with the two separated physical palms."""
    palms = {key:h["position"] for key,h in row["hands"].items()}
    for rig,body in row["bipeds"].items():
        for name,logical in (("SHIELD","left"),("WEAPON","right")):
            other = "right" if logical=="left" else "left"
            near,far=(other,logical) if row["leftHanded"] else (logical,other)
            pos=body[name]["position"]
            gap=math.dist(pos,palms[near])
            require(gap<12 and gap+8<math.dist(pos,palms[far]),f"{rig} {name} misaligned with {near} hand")
            # Independent of destination socket axes. A real worn iron
            # shield is mirrored across the view's centre plane. Check
            # its local +Z against the observed line between both palms.
            if row.get("sourceEquipment",{}).get(logical)==0x12EB6:
                shield,=[p["node"] for p in body["parts"] if p["form"]==row["equipment"][logical]]
                normal=shield["matrix"][2::3]
                axis=[b-a for a,b in zip(palms[near],palms[far])]
                inward=sum(n*d for n,d in zip(normal,axis))/math.hypot(*axis)
                require(.72<inward<.92 and .45<normal[2]<.68, "shield orientation differs from native grip")


def retired_gear(prior, after):
    for rig,body in prior.get("bipeds",{}).items():
        if "attachments" not in body:
            continue
        removed=[form for form in prior["equipment"].values() if form and form not in after["equipment"].values()]
        names={p["node"]["name"] for p in body["parts"] if p["form"] in removed and p["node"]}
        new = after.get("bipeds",{}).get(rig,{}).get("attachments",{})
        require(set(new)=={"WEAPON","SHIELD"} and not names.intersection(new["WEAPON"]+new["SHIELD"]),
                f"{rig} missing hand sockets or retired model still attached")


def verify_window_frame(directory, history, worn=None, equipment=None):
    """Bind a single owned-window WGC frame to two matching main-thread samples."""
    meta = load(directory/"capture.json")
    process = history[0]["process"]
    require(meta["status"] == "completed" and len(meta["frames"]) == 1 and
            Path(meta["processImage"]).name.casefold() == "skyrimvr.exe" and
            process["identityAvailable"] and meta["pid"] == process["pid"] and
            meta["processCreationTimeFiletime"] == process["createdFileTime100ns"], "wrong captured game")
    frame = meta["frames"][0]
    crop = meta["crop"]
    require(meta["pixelFormat"]=="B8G8R8A8_UNORM" and frame["offsetBytes"]==0 and
            crop["width"]>0 and crop["height"]>0 and meta["rowStrideBytes"]==4*crop["width"] and
            (directory/"frames.bgra").stat().st_size == meta["rowStrideBytes"]*crop["height"],
            "incomplete window frame")
    stamp = frame["systemRelativeTime100ns"]*100
    related(*history)
    times = [x["sample"]["producerMonotonicNs"] for x in history]
    require(all(a < b for a,b in zip(times,times[1:])) and times[0] <= stamp < times[-1],
            "frame outside observation interval")
    i = next(i for i,t in enumerate(times) if t>stamp)
    require(times[i]-times[i-1] < 1_500_000_000, "insufficient sampling around frame")
    for snap in history[i-1:i+1]:
        require(snap["sample"]["clock"] == "steady_clock" and snap["sameFrame"] and
                snap["actor"]["form"]==20, "frame source mismatch")
        if equipment is not None:
            require(snap["process"]==equipment["process"] and snap["vrifEpoch"]==equipment["vrifEpoch"] and
                    snap["vrifFrame"]>equipment["vrifFrame"] and
                    all(snap[key]==equipment[key] for key in ("equipment","sourceEquipment","privateEquipment")),
                    "captured equipment changed")
            mounted_gear(snap)
        else:
            bag = slot(snap,"potion-bag","bodypouches2")
            require(snap["pouchWorn"] is worn and bag["available"] is worn and
                    bag["presentation"] == (2 if worn else 0), "captured holder state not bracketed")
            scene_model(snap,bag,worn)
    return stamp


def window_pair(run, directory, data):
    steps = load(run/"scenario.json")["steps"]
    def verify_view(label, tag, worn=None):
        idx, = (i for i,s in enumerate(steps) if s["name"] == label)
        stream = load(run/f"step-{idx:03}.json")["result"]
        require(stream["complete"] and stream["count"]==len(stream["samples"])>=2, "incomplete view")
        history = [s["result"] for s in stream["samples"]]
        expected = data["Check "+label] if worn is None else None
        return verify_window_frame(directory/(run.name+"-"+tag),history,worn,expected)
    if "Check Reverse view" in data:
        require(verify_view("Reverse view","reverse")<verify_view("Standard view","standard"),
                "reversed loadout captures")
    elif "Check Single view" in data:
        first=verify_view("Single view","single")
        for label,tag in (("Transfer view","transfer"),("Dual view","dual")):
            if "Check "+label in data:
                require(first<verify_view(label,tag),"reversed equipment captures")
    else:
        require(verify_view("Worn bag view","worn",True) < verify_view("Bare hip view","bare",False),
                "reversed capture sequence")
    print("WGC identity, timing and observed states match. Inspect the two images for visibility.")


def verify_models(data, case):
    """Require explicit adapter feedback at settled observations, after any scene rebuild."""
    def state(step, key, expected, provider="vrif.player"):
        row = data[step]
        current = slot(row, key, provider)
        value = current.get("presentation")
        require(value == expected, f"{step} {key} expected model state {expected}, got {value}")
        scene_model(row,current,expected==2)
    if case == "combined":
        verify_models(data, "loadout")
        verify_models(data, "potion")
        for key in ("Equipped Reverse","Equipped Standard","Restored loadout"):
            state(key,"potion-bag",2,"bodypouches2")
        for key in ("Stow reloaded greatsword","Confirm withdrawal","Confirm inactive bag"):
            state(key,"waist.left",2)
            state(key,"waist.right",2)
        retired_gear(data["Restored loadout"],data["Stow reloaded shield"])
        retired_gear(data["Stow reloaded shield"],data["Stow reloaded greatsword"])
        return
    if case == "loadout":
        if "Stow shield" in data:
            state("Stow shield","waist.left",2)
            state("Stow shield","waist.right",2)
        for label,left,right in (("Equipped Reverse",0,0),("Stow returned shield",2,0),
                                 ("Stow returned greatsword",2,2),("Equipped Standard",0,0)):
            state(label,"waist.left",left)
            state(label,"waist.right",right)
        retired_gear(data["Equipped Reverse"],data["Stow returned shield"])
        retired_gear(data["Stow returned shield"],data["Stow returned greatsword"])
        for name in ("Equipped Reverse","Equipped Standard","Check Reverse view","Check Standard view","Restored loadout"):
            if name in data:
                mounted_gear(data[name])
                if name.startswith("Check "):
                    presented_hands(data[name])
    elif case == "holder":
        for name,expected in (("Confirm runtime bag",0),("Worn bag and slot",2),
                              ("Front bag",2),("Confirm inactive bag",0)):
            state(name,"potion-bag",expected,"bodypouches2")
    elif case == "loose":
        for name in ("Observe after release potion","Observe overlap potion"):
            state(name,"waist.right",2)
        for name in ("Before grab potion","Confirm withdrawal","Reject empty belt"):
            state(name,"waist.right",0)
    elif case == "potion":
        state("Confirm runtime bag","potion-bag",0,"bodypouches2")
        if "Moved filled pouch" in data:
            state("Moved filled pouch","potion-bag",2,"bodypouches2")
        for name in ("Worn bag and slot","Observe after release potion","Observe overlap potion","Confirm withdrawal"):
            state(name,"potion-bag",2,"bodypouches2")
        if "Confirm inactive bag" in data:
            state("Confirm filter reset","potion-bag",2,"bodypouches2")
            state("Confirm inactive bag","potion-bag",0,"bodypouches2")
    elif case == "cancel":
        for hand in ("left","right"):
            state("Unchanged chest "+hand,"chest."+hand,0)
    elif case == "move":
        if "Equipped before moving" in data:
            for name in ("Before move","Inside moved slot","Stowed at new position"):
                state(name,"waist.right",2)
            state("Observe equipped moved sword","waist.right",0)
        state("Inside original slot","waist.right",0)
    else:
        key = "waist.left" if case=="shield" else "waist.right"
        state("Observe belt "+case,key,0)
        state("Observe stow "+case,key,2)
        state("Final equipment",key,0)
        if "Final transfer" in data:
            state("Observe proxy retirement",key,2)
            state("Final transfer",key,0)
            retired_gear(data["Final equipment"], data["Observe proxy retirement"])
        if "Two originals" in data:
            state("Two originals",key,2)
            for name in ("Dual equipment","One original left","No original left"):
                state(name,key,0)
            retired_gear(data["Dual equipment"],data["One original left"])
            retired_gear(data["One original left"],data["No original left"])
        for name in ("Final equipment","Final transfer","Dual equipment","One original left",
                     "Check Single view","Check Transfer view","Check Dual view"):
            if name in data and ("drawn" in data[name] or name.startswith("Check ")):
                mounted_gear(data[name],data["Observe belt "+case])
    print("scene adapter confirmed expected holder or preview states")


# SHA-256 of the public Skyrim VR releases used for the player builds.
NEXUS_DLLS = {
    "VRIK.dll": "37180b446a5b54b2a9e11d0153c7ae761b79125d83c98e962dfd047e5ecd7f16",
    "higgs_vr.dll": "82105ee512767be621eadf73db038adf108c6cb3edb736838c60b78ffbc6a527",
    "activeragdoll.dll": "df207db9e469b0db71a73e4caef70808d80b6056e074652f014bd1404d6854d2",
}


def verify_registrations(data, suite):
    """A save reload or removing armor must not replace the four player slots."""
    full = suite == "full"
    first = data["Initial player"]
    require(first["pouchFlags"] == int(full), "unexpected initial pouch filter or registration")
    for label,row in data.items():
        require(row["eitherHand"] is full and bool(row["pouchFlags"] & 1) is full and
                row["slotCount"] == (5 if full else 4), "companion registration changed at "+label)
        if full:
            require(row["pouchForm"] == first["pouchForm"] and row["pouchForm"] & 0xFFFFFF == 0x803,
                    "bag form changed at "+label)
            require(bool(slot(row,"potion-bag","bodypouches2")["available"]) is row["pouchWorn"],
                    "bag availability disagrees with worn armor at "+label)
        else:
            require(row["pouchFlags"] == row["pouchForm"] == 0 and not row["pouchWorn"], "unexpected bag at "+label)
    print("verified stable player slots and companion registrations in",len(data),"observations")


def verify_suite(run, initial, suite):
    """Correlate the Nexus DLLs, installed modules and live observer with one process."""
    require(suite in ("core", "full"), "unknown plugin combination")
    full = suite == "full"
    require(initial["eitherHand"] is full and bool(initial["pouchFlags"] & 1) is full and
            initial["slotCount"] == (5 if full else 4), "wrong live plugin combination")
    verify_modules(run, initial, full)


def verify_modules(run, initial, full):
    """Check binary provenance separately from the expected slot registrations."""
    process = initial["process"]
    termination = load(run/"result.json")["gameTermination"]
    game = termination["game"]
    require(process["identityAvailable"] and termination["identityVerified"] and
            process["pid"] == game["pid"] and process["createdFileTime100ns"] == game["birth"],
            "observer belongs to a different game process")
    for name, digest in NEXUS_DLLS.items():
        require(vfs_winner(run, "SKSE/Plugins/"+name)["sha256"] == digest, "wrong public release "+name)

    log = (run/"evidence/sksevr.log").read_bytes().decode("utf-8", errors="replace")
    loaded = [s.casefold() for s in re.findall(
        r"^plugin [^\r\n]*[\\/](\w+\.dll) \([^\r\n]+\) loaded correctly\b",log,re.M | re.I)]
    for name in [*NEXUS_DLLS, "BodySlots.dll", "BodyPouches.dll", "EitherHand.dll"]:
        required = full or name not in ("BodyPouches.dll", "EitherHand.dll")
        require(loaded.count(name.casefold()) == int(required), "unexpected SKSE load status "+name)
    print("verified", "full" if full else "core", "modules and public VRIK 0.8.9, HIGGS 1.10.10, PLANCK 0.8.3")


def verify_release(run, directory, initial, editor=None, *, controls_example=False):
    """Match the bytes packaged for MO2 to the actual pre-dispatch VFS winners."""
    packages = {"VRIF-Player-Slots":{"SKSE/Plugins/BodySlots.dll","SKSE/Plugins/BodySlots/player-slots.json",
                                      "SKSE/Plugins/BodySlots/player-controls.json"}}
    if initial["pouchFlags"] & 1:
        packages["Body-Pouches-2"] = {"SKSE/Plugins/BodyPouches.dll","BodyPouches.esp",
                                      "SKSE/Plugins/bodypouches/bodypouches2.json"}
    if initial["eitherHand"]:
        packages["Either-Hand"] = {"SKSE/Plugins/EitherHand.dll","EitherHand.esp"}
    sums = (directory/"SHA256SUMS.txt").read_text(encoding="ascii").splitlines()
    for name,required in packages.items():
        pattern = name+"-[0-9]*.zip"
        matches = list(directory.glob(pattern)) + list((directory/"packages").glob(pattern))
        require(len(matches)==1, "missing or ambiguous package "+name)
        path = matches[0]
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        require(sums.count(digest+"  "+path.relative_to(directory).as_posix()) == 1, "package checksum mismatch "+name)
        with zipfile.ZipFile(path) as archive:
            files = [file for file in archive.namelist() if not file.startswith("docs/")]
            require(set(files)==required and len(files)==len(required), "unexpected package contents "+name)
            for item in files:
                payload = archive.read(item)
                if editor and item.endswith("/player-slots.json"):
                    payload = editor.read_bytes()
                if controls_example and item.endswith("/player-controls.json"):
                    example = "docs/VRIF-Player-Slots/examples/player-controls.json"
                    require(archive.namelist().count(example) == 1, "missing or duplicate bundled preset")
                    payload = archive.read(example)
                require(vfs_winner(run, item)["sha256"] == hashlib.sha256(payload).hexdigest(),
                        "installed bytes differ from selected package or editor export "+item)
        print("matched VFS files for", path.name, digest[:12])


def verify_unchanged(run, relative):
    """Compare the selected VFS winner with the corresponding pre-restore file."""
    before = vfs_winner(run, "SKSE/Plugins/"+relative)
    logs = run/"evidence"
    outputs = [row for row in load(logs/"manifest.json") if row.get("kind") == "declared-output"
               and row["source"].casefold() == before["real"].casefold()]
    require(len(outputs) == 1, "missing or duplicate captured file "+relative)
    name = outputs[0]["name"]
    require(Path(name).name == name and name.casefold().endswith("-"+Path(relative).name.casefold()),
            "unexpected collected settings name "+relative)
    digest = hashlib.sha256((logs/name).read_bytes()).hexdigest()
    require(before["sha256"] == outputs[0]["sha256"] == digest, "settings changed "+relative)
    print("verified identical",relative,"before launch and before restoration",digest)


def verify_native_slots(run):
    verify_unchanged(run,"vrikslots.ini")


def verify_settings(run, initial):
    verify_unchanged(run,"BodySlots/player-slots.json")
    verify_unchanged(run,"BodySlots/player-controls.json")
    if initial["pouchFlags"] & 1:
        verify_unchanged(run,"bodypouches/bodypouches2.json")


def verify_managed(run, path):
    """The queue closes after result.json is finalized. Match the outer runner's receipt."""
    summary = load(path)
    result = load(run/"result.json")
    require(Path(summary["run"]).resolve()==run.resolve() and result["id"]==run.name and
            result["admissionId"] and summary["admissionId"]==result["admissionId"],
            "receipt for a different run")
    require(summary["result"]==result["result"] and summary["launchNoticeClosed"] is True,
            "missing queue closure or inconsistent final result")
    require(summary["restored"] is True and result["restored"] is True and result["restoreErrors"]==[] and
            result["saveCustody"]["status"]=="unchanged", "managed restore not verified")
    print("managed receipt matches the restored run, original saves and closed queue request")


def verify_exit(run):
    result = load(run / "result.json")
    require(result["scenarioResult"] == "passed", str(result.get("scenarioReason")))
    require(result["restored"] and not result["restoreErrors"], "profile restoration failed")
    require(result["collectionComplete"] and not result["collectionErrors"], "incomplete collection")
    require(result["saveCustody"]["status"] == "unchanged", "original save custody not verified")
    print("managed profile restored, evidence collected and original saves unchanged")
    termination = result["gameTermination"]
    require(termination["identityVerified"] and termination["exitCode"] == 0 and not result["forcedGameStop"],
            "abnormal exit " + str(termination.get("exitCodeHex")))
    require(result["result"] == "passed", str(result.get("reason")))
    print("managed scenario passed, game exited normally and profile restored")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    gear = {"sword":0x12EB7, "greatsword":0x1359D, "battleaxe":0x13980, "hammer":0x13981, "shield":0x12EB6}
    parser.add_argument("--case", choices=[*gear, "move", "potion", "loose", "holder", "loadout", "combined", "paired", "overlap", "cancel"], required=True)
    parser.add_argument("--window-proof", type=Path, help="owned WGC captures for bag or equipment views")
    parser.add_argument("--left", action="store_true")
    parser.add_argument("--left-handed", action="store_true", help="expect reversed controller to equipment mapping")
    parser.add_argument("--editor-settings", type=Path, help="verify the exact MorphBench export used for move")
    parser.add_argument("--pelvis", action="store_true", help="require direct scene transforms for the move fixture")
    parser.add_argument("--models", action="store_true", help="require presentation evidence from the scene adapter")
    parser.add_argument("--input", action="store_true", help="require stationary actor and check any outside press")
    parser.add_argument("--checkpoint",action="store_true",help="check saved bindings in the disposable SKSE file")
    parser.add_argument("--preserve-settings", action="store_true", help="compare the staged JSON before restoration")
    parser.add_argument("--receipts", action="store_true", help="require coherent per-hand evidence from observer 1.2")
    parser.add_argument("--managed-result",type=Path,help="outer run --json receipt, including queue closure")
    parser.add_argument("--suite", choices=["core", "full"], help="check public Nexus DLLs and expected SKSE modules")
    parser.add_argument("--release", type=Path, help="directory of the packaged ZIPs and SHA256SUMS.txt")
    args = parser.parse_args()
    if (args.editor_settings or args.pelvis) and args.case != "move":
        parser.error("--editor-settings and --pelvis require --case move")
    if args.left_handed and args.case!="loadout":
        parser.error("--left-handed requires --case loadout")
    if args.checkpoint and args.case not in ("move","loadout","combined"):
        parser.error("--checkpoint requires move, loadout or combined with a new checkpoint")
    if args.managed_result:
        verify_managed(args.run,args.managed_result)
    data = samples(args.run,args.left_handed)
    require(data, "no valid VRIF observations")
    if args.receipts or args.case in ("paired","overlap"):
        verify_receipts(data)
    if args.suite:
        verify_suite(args.run, data["Initial player"], args.suite)
        verify_registrations(data,args.suite)
    if "pouchRecipe" in data["Initial player"]:
        bag_recipe(data["Initial player"])
    verify_native_slots(args.run)
    if args.preserve_settings:
        verify_settings(args.run, data["Initial player"])
    if args.release:
        verify_release(args.run, args.release, data["Initial player"], args.editor_settings)
    trace = args.run/"steps.jsonl"
    if trace.exists():
        with trace.open(encoding="utf-8") as events:
            for name, seconds in draw_intervals(json.loads(line) for line in events if line.strip()):
                print(f"last grip to first motion publication ({name}): {seconds:.3f} s")
    verify_draw_gestures(data)
    hand = "left" if args.left else "right"
    if args.case in ("paired","overlap"):
        require(hand=="right" and args.suite=="full" and any(s["name"]=="Independent Before grab potion"
                for s in load(args.run/"scenario.json")["steps"]),"missing full paired scenario")
        paired_overlap(data,stock=args.case=="overlap")
        potion(args.run,data,hand)
        if args.case=="paired":
            paired_stows(data)
    elif args.case == "combined":
        require(not args.left and not cold_pair(args.run) and "Observe restored state" in data,
                "combined requires a fresh right-handed save cycle")
        require(any(s["name"]=="Independent Before grab potion" for s in load(args.run/"scenario.json")["steps"]),
                "missing independent history for the combined test")
        loadout(data)
        potion(args.run,data,hand)
        combined_stock(data)
    elif args.case == "loadout":
        loadout(data,cold_pair(args.run))
    elif args.case == "cancel":
        cancelled(data)
    elif args.case == "move":
        config = args.editor_settings or (Path(__file__).resolve().parents[2] /
                                            "main/resources/SKSE/Plugins/BodySlots/player-slots.json")
        settings = verify_editor(args.run,config)
        motion(data,settings)
        if args.pelvis or "pelvis" in data["Initial player"]:
            verify_pelvis(data,settings)
    elif args.case in ("potion","loose"):
        potion(args.run, data, hand, args.case=="loose")
    elif args.case == "holder":
        holder(data)
    else:
        weapon(data, gear[args.case], args.case, "iron "+args.case+" "+hand, hand)
        if any(s["name"]=="Final transfer" for s in load(args.run/"scenario.json")["steps"]):
            relay(data,args.case,hand,"waist.left" if args.case=="shield" else "waist.right",gear[args.case])
        if any(s["name"]=="Dual equipment" for s in load(args.run/"scenario.json")["steps"]):
            pair_stock(data,hand,gear[args.case])
    if args.checkpoint:
        verify_checkpoint(args.run,data,args.case, settings if args.case=="move" else None)
    if args.window_proof:
        window_pair(args.run,args.window_proof,data)
    if args.models:
        verify_models(data, args.case)
    if args.input:
        verify_input(data, any(s["name"]=="Before outside press" for s in load(args.run/"scenario.json")["steps"]))
    verify_exit(args.run)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, StopIteration, ValueError, OSError, zipfile.BadZipFile) as exc:
        raise SystemExit(f"NOT VERIFIED: {exc}")
