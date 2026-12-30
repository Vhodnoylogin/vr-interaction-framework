"""Prepare a private Skyrim Autotest scenario for the default VRIF layout."""
from argparse import ArgumentParser
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import math
import re

POSE = (.17, .80, -.10)
# VRIK turns the pelvis relative to the HMD as a hand reaches across the
# body. Use separately measured poses for reaching the same left slot.
LEFT_BELT = (-.085, .778, -.241)
LEFT_BELT_CROSS = (-.245, .79, -.115)
# Drawn equipment changes the standing torso orientation. These are the
# same two belt zones and unchanged radii with the other hand occupied.
RIGHT_BELT_CROSS_ARMED = (.27, .78, -.09)
LEFT_BELT_ARMED = (-.025, .756, -.222)
LEFT_BELT_CROSS_ARMED = (-.212, .77, -.116)
HIP = (.115, .737, .135)
# Aim near (15.34, 7.45, -1.87) in the current pelvis basis. The two
# unedited spheres overlap by just 1.605 GU. Always verify both live contacts.
INTERSECTION = (.134, .764, .030)
# Reaching across turns the VRIK pelvis. Recheck contact before each grip.
FRONT_BAG = {"right":(0.,.95,-.50), "left":(.295,.951,-.418)}
AWAY = ((-.32, 1.08, -.34), (.32, 1.08, -.34))
CHEST = ((-.125, 1.11, -.16), (.125, 1.11, -.16))
GEAR = {"sword":0x12EB7, "greatsword":0x1359D, "battleaxe":0x13980, "hammer":0x13981, "shield":0x12EB6}


def checkpoint_pair(ess):
    """Use a previously collected disposable save, never a live player profile."""
    if not re.fullmatch(r"Autotest_[A-Za-z0-9_]+_slot_checkpoint\.ess",ess.name):
        raise ValueError("expected an Autotest slot_checkpoint ESS")
    fixture = dict(saveStem=ess.stem)
    for ext in ("ess","skse"):
        path = ess.with_suffix("."+ext)
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError("missing checkpoint file "+path.name)
        fixture[ext+"Sha256"]=hashlib.sha256(path.read_bytes()).hexdigest()
    return fixture


def build(sample, kind, offhand, bag_form, cycle, independent=None, relay=False, assigned=False, pair=False,
          outside=False, look=False, mixed=False, mismatch=False, resume=None, left_handed=False, front_bag=False,
          direct_grip=False, close_hands=False):
    forms = {"left": 1, "right": 2}
    side = "left" if offhand else "right"
    if close_hands and (kind!="potion" or offhand or cycle or mixed or mismatch or front_bag or look
                        or not direct_grip or independent is None):
        raise ValueError("close hands requires one right-hand potion, direct grip and independent HIGGS")
    if direct_grip and (kind in ("holder","cancel") or kind=="move" and not assigned):
        raise ValueError("direct grip requires a withdrawal")
    if kind in ("paired","overlap") and (offhand or cycle or relay or look or independent is None):
        raise ValueError("belt and pouch checks require independent HIGGS samples in one world")
    if kind=="combined" and (offhand or not cycle or relay or look or independent is None):
        raise ValueError("combined requires a new two-hand loadout, a save cycle and independent HIGGS samples")
    if kind=="loadout" and (offhand or relay or bag_form):
        raise ValueError("loadout drives both hands and both belt slots")
    if kind=="cancel" and (offhand or cycle or relay or bag_form or look):
        raise ValueError("cancel uses both empty hands in the default standalone setup")
    if resume and (kind!="loadout" or cycle):
        raise ValueError("a separate process resumes the saved reverse loadout without another save")
    if left_handed and not (resume and look):
        raise ValueError("left-handed control requires the same saved loadout and visible equipment views")
    if mixed and kind != "potion":
        raise ValueError("mixed inventory requires the potion case")
    if front_bag and (kind!="potion" or mismatch):
        raise ValueError("use the filled pouch alone for a placement comparison")
    if mismatch and (kind!="potion" or independent is None):
        raise ValueError("the wrong-effect control needs the pouch and independent HIGGS history")
    if assigned and (kind!="move" or offhand):
        raise ValueError("the assigned motion fixture uses the right belt slot")
    if relay and (kind in ("sword","move","potion","loose","holder") or (kind=="shield" and offhand)):
        raise ValueError("relay requires a two-handed weapon or a right-hand shield")
    if pair and (not relay or kind not in ("greatsword","battleaxe","hammer")):
        raise ValueError("pair requires relay with a two-handed weapon")
    if outside and kind != "move":
        raise ValueError("the native input control follows the movement and reset case")
    if kind == "holder" and (cycle or offhand):
        raise ValueError("the holder comparison uses an uninterrupted right-hand reach")
    if look and kind in ("move","loose"):
        raise ValueError("the paired views are available for bags and equipment")
    if sample["tool"] != "test-extension" or sample["args"]["extension"] != "vrif.player-slots":
        raise ValueError("expected the prepared VRIF observer packet")
    if sample["args"]["request"] != {"targetFormId":20}:
        raise ValueError("expected the player")
    if independent is not None:
        if kind not in ("potion","loose","combined","paired","overlap") or independent["tool"] != "test-extension" or (
                independent["args"]["extension"], independent["args"]["operation"],
                independent["args"]["request"]) != ("autotest.higgs","sample",{"targetFormId":20}):
            raise ValueError("expected a prepared AutotestHiggs player sample for the potion case")
    scn = dict(schemaVersion=1, name="VRIF Player Slots " + kind, cell="RealmLorkhan",
               startMode="new-game", requireSaveCustody=True, steps=[])
    if resume:
        del scn["startMode"]
        scn["fixture"]=checkpoint_pair(resume)
    steps = scn["steps"]
    steps.append({"name":"Verify the alternate start", "tool":"inspect", "args":{"kind":"scene"},
                  "assert":[{"path":"playerLoaded","equals":True},{"path":"cell.editorId","equals":"RealmLorkhan"}]})
    steps.append({"name":"Check tracked hands","tool":"input","args":{"device":"vrTrackedSet","action":"observe"},
                  "assert":[dict(path=f"frame.{role}.valid",equals=True) for role in ("hmd","left","right")]})
    def check(name, **values):
        snap = deepcopy(sample)
        snap.update(name=name, timeout=20)
        snap.pop("poll", None)
        expected = dict(serviceStatus=0, grabStatus=0, sameFrame=True)
        # After loading a world or equipping the first sword, the HIGGS
        # observation may precede the matching player frame. Keep the input
        # single-shot and wait only on the stationary read-only observation.
        if name in ("Observe restored state", "Observe restored equipment", "Equipped before moving"):
            snap["poll"] = True
            initial = name == "Equipped before moving"
            snap["args"]["subjectSampling"] = dict(samples=6 if initial else 12,
                                                   intervalSeconds=.2 if initial else .5,
                                                   identityPaths={"actor.form":"targetFormId"})
        expected.update(values)
        snap["assert"].extend(dict(path="result."+key, equals=value) for key,value in expected.items())
        steps.append(snap)
        if independent is not None and name in (
            "Before grab potion", "Actual hold potion", "Observe in zone potion",
            "Before grab magicka", "Actual hold magicka", "Observe in zone magicka", "Observe after release magicka",
            "Observe after release potion", "Observe restored state", "Observe overlap potion",
            "Observe draw potion", "Observe equipped potion", "Observe overlap stronger bottle",
            "Observe draw stronger bottle", "Observe equipped stronger bottle"):
            witness = deepcopy(independent)
            witness["name"] = "Independent " + name
            form = 0x3EAE0 if name.endswith("magicka") else 0x3EADE if name.endswith("stronger bottle") else 0x3EADD
            witness["args"]["request"]["selection"] = {"baseFormId":form}
            witness["assert"].extend([
                dict(path="result.higgs.coherent", equals=True),
                dict(path="result.higgs.complete", equals=True),
                dict(path="result.higgs.inventoryStatus", equals="available")])
            steps.append(witness)
    def action(name, tool, args, path="", value=None, limit=20):
        row = {"name":name, "tool":tool, "args":args, "timeout":limit}
        if path:
            row["assert"] = [dict(path=path, equals=value)]
        else:
            row["observe"] = True
        steps.append(row)
    def pose(name, left=AWAY[0], right=AWAY[1], hand="right", grip=False, s=.35):
        def pos(xyz):
            return dict(units="metres", xyz=xyz)
        req = dict(action="pose_and_grip", hand=hand, grip="closed" if grip else "open", durationSeconds=s,
                   trackingPosition=pos(left if hand=="left" else right),
                   trackingOrientation=dict(quaternionXYZW=[0,0,0,1]),
                   otherHandPosition=pos(right if hand=="left" else left),
                   referenceHeadPosition=pos([0,1.65,0]))
        action(name,"platform",dict(operation="controller.perform",request=req),"inputIssued",True)
    def stock(name, plugin, local, count):
        req = dict(action="set_fixture_inventory_quantity", item=dict(plugin=plugin,localId=f"{local:06X}"),
                   owner="player",quantityItems=count)
        action(name,"platform",dict(operation="object.perform",request=req),"inventory.quantity.items",count)
    def series(label, count, interval, worn=None, timeout=25):
        view = deepcopy(sample)
        view.update(name=label,timeout=timeout)
        view["args"]["sampling"]=dict(samples=count,intervalSeconds=interval,
            witness=dict(identityPaths=["actor.form"],requireEvidence=[dict(path="actor.form",equals=20)]))
        view["assert"]=[dict(path="result.complete",equals=True),dict(path="result.count",equals=count)]
        if worn is not None:
            view["assert"].append(dict(path=f"result.samples.{count-1}.result.pouchWorn",equals=worn))
        steps.append(view)
    def frame_at(positions, angle=0):
        # Publish to the disposable Vive file driver only. The mirror can be
        # inspected separately with owned-window capture. No native screenshot.
        def device(x,y,z,angle=0):
            c,s = math.cos(angle), math.sin(angle)
            return dict(matrix=[1,0,0,x,0,c,-s,y,0,s,c,z],
                        controller=dict(pressed=0,touched=0,axes=[[0,0] for _ in range(5)]))
        return dict(seq=1,tMs=0,originCode=1,hmd=device(0,1.65,0,angle),
                    left=device(*positions[0]),right=device(*positions[1]))
    def inspect_hip(down, pitch=73, label=None):
        angle = math.radians(-pitch) if down else 0
        frame = frame_at(((-.52,1.25,-.28),(.52,1.25,-.28)),angle)
        name = label or ("Look at hip" if down else "Look forward")
        action(name,"driver",dict(action="publish",holdSeconds=30,frame=frame),"published",True)
        series("Settle "+name,3,.35)
        steps.append({"name":"Verify "+name, "tool":"input", "args":{"device":"vrTrackedSet","action":"observe"},
                      "timeout":10,"assert":[dict(path="frame.hmd.valid",equals=True),
                          {"path":"frame.hmd.matrix.6","min":-math.sin(angle)-.01},
                          {"path":"frame.hmd.matrix.6","max":-math.sin(angle)+.01}]})
    def item(name, plugin, local, base):
        stock("Prepare "+name,plugin,local,1)
        action("Ready "+name,"papyrus",dict(action="call",script="Actor",function="EquipItem",
               self=dict(form="0x14"),args=[dict(form=f"0x{base:08X}"),False,True],timeoutMs=3000),"called",True)
    save_request = dict(saveTag="slot-checkpoint",scope="owned-disposable-profile")
    def save_state():
        action("Save disposable state","platform",dict(operation="input.perform",request=dict(save_request,action="save_game")),
               "save.completed",True,60)
    def load_state(label="Observe restored state"):
        action("Load disposable state","platform",dict(operation="input.perform",request=dict(save_request,action="load_game")),
               "lifecycle.generationChanged",True,120)
        pose("Reacquire scene",s=.7)
        check(label)
    def checkpoint(label="Observe restored state"):
        save_state()
        load_state(label)
    # Controller coordinates are requests. Only the live contact sample can
    # establish that this press starts inside the intended zone.
    contact = ("bodypouches2/potion-bag" if kind in ("potion","holder","combined","overlap") else
               "vrif.player/waist.left" if kind == "shield" else "vrif.player/waist.right")
    def inside(name, hand, **expected):
        check(name, **{"contact."+hand:contact}, **expected)
    def draw(name, position, hand=side):
        loc = (position, AWAY[1]) if hand=="left" else (AWAY[0],position)
        pose("Re-enter "+name,*loc,hand)
        inside("Observe overlap "+name, hand)
        if direct_grip:
            # Change only the Vive grip bit at the measured contact. A second
            # no-motion platform interpolation can stretch a short grip into
            # the 1.5 s adjustment gesture under I/O load. Keep the ordinary
            # bounded controller motion (1 cm per frame) and release below.
            frame = frame_at(loc)
            frame[hand]["controller"]["pressed"] = 1 << 2
            action("Grip "+name,"driver",dict(action="publish",frame=frame,holdSeconds=10),"published",True)
        else:
            pose("Grip "+name,*loc,hand,grip=True,s=.10)
        if close_hands:
            # Bring the controllers together and press the other grip only
            # after the initiating right grip was actually observed in-game.
            check("Right armed for draw",**{"hands.right.grip":True})
            def together(label, pressed):
                frame = frame_at(((.030,.99,-.265),(.060,.99,-.265)))
                for role in ("left","right"):
                    frame[role]["controller"]["pressed"]=4 if pressed else 0
                action(label,"driver",dict(action="publish",holdSeconds=10,frame=frame),"published",True)
            together("Draw potion",True)
            series("Observe close hands",4,.2,timeout=20)
            check("Observe draw potion",**{"hands.left.grip":True,"hands.right.grip":True})
            for role, left in (("returned",False), ("left",True)):
                action("Read "+role+" HIGGS potion","papyrus",dict(action="call",script="HiggsVR",
                       function="GetGrabbedObject",args=[left],timeoutMs=3000))
            together("Release potion",False)
            series("Observe release",4,.2,timeout=20)
            check("Observe equipped potion")
            return
        pose("Draw "+name,*AWAY,hand,grip=True,s=.45)
        check("Observe draw "+name)
        release = AWAY
        if name in ("potion","stronger bottle"):
            action("Read returned HIGGS "+name,"papyrus",dict(action="call",script="HiggsVR",
                   function="GetGrabbedObject",args=[hand=="left"],timeoutMs=3000))
            if mixed:
                # Keep both loose bottles out of the path back to the bag.
                # A reachable item in front of the palm can be selected on
                # the next grip even though the bag's stock is already zero.
                away=(.56 if name=="potion" else .65,1.03,-.51)
                release=((-away[0],*away[1:]),AWAY[1]) if hand=="left" else (AWAY[0],away)
                pose("Set aside "+name,*release,hand,grip=True,s=.75)
                check("Still held "+name,**{"hands."+hand+".holding":True,"contact."+hand:""})
        pose("Release "+name,*release,hand)
        check("Observe equipped "+name)
    def deposit(tag,base,target,**result):
        point = (.29,1.06,-.32)
        pose("Free right hand "+tag,right=point)
        req = dict(action="create_fixture_reference", item=dict(plugin="Skyrim.esm",localId=f"{base:06X}"),
                   quantityItems=1, referenceTag=tag, placement="settled reachable surface")
        action("Place one "+tag,"platform",dict(operation="object.perform",request=req),limit=30)
        check("Before grab "+tag)
        # DevBench 1.43 reports no refs.quantityItems in VR. Require an
        # exact reference and verify transfer quantities via the observer.
        req = dict(action="place_fixture_reference_in_hand", hand="right", referenceTag=tag,
                   keepGripClosed=True, settleSeconds=.7, requireQuantity=False)
        action("Request HIGGS grip "+tag,"platform",dict(operation="object.perform",request=req),
               "hand.matchesRequestedReference", True)
        action("Read HIGGS hold "+tag,"papyrus",dict(action="call",script="HiggsVR",function="GetGrabbedObject",
               args=[False],timeoutMs=3000))
        check("Actual hold "+tag)
        pose("Move held bottle "+tag,right=target,grip=True,s=.5)
        inside("Observe in zone "+tag,"right")
        pose("Release held object "+tag,right=target,s=.55)
        check("Observe after release "+tag,**result)
    check("Initial player",availableSlots=4,leftHanded=left_handed)
    if kind=="paired":
        # Keep stock settings. Use the actual in-game move gesture before
        # wearing BP2, then require both zones to contain the right hand.
        item("sword","Skyrim.esm",GEAR["sword"],GEAR["sword"])
        item("shield","Skyrim.esm",GEAR["shield"],GEAR["shield"])
        # Positions near the measured centers with both arms lowered.
        # The two contact assertions below are authoritative on each run.
        belts=((-0.112,.782,-.225),(.169,.792,-.110))
        pose("Both at belts",*belts,s=.8)
        check("Two belt contacts",receiptsCoherent=True,**{
            "contact.left":"vrif.player/waist.left","contact.right":"vrif.player/waist.right",
            "sourceEquipment.left":GEAR["shield"],"sourceEquipment.right":GEAR["sword"]})
        def publish_pair(name,down):
            frame=frame_at(belts)
            for role in ("left","right"):
                frame[role]["controller"]["pressed"]=4 if down else 0
            action(name,"driver",dict(action="publish",holdSeconds=2,frame=frame),"published",True)
        publish_pair("Both grips down",True)
        check("Both pressed",**{"hands.left.grip":True,"hands.right.grip":True})
        publish_pair("Both grips up",False)
        pose("Settle both releases",*belts,s=.55)
        check("Two stows",receiptsCoherent=True,**{"equipment.left":0,"equipment.right":0,
              "receipts.left.outcome":2,"receipts.right.outcome":2})
        pose("Return to belt alone",right=POSE,s=.65)
        inside("Belt before move","right")
        pose("Start moving assigned belt",right=POSE,grip=True,s=1.85)
        check("Moving right belt",**{"lastAction.action":5,"lastAction.physicalHand":2})
        pose("Move belt to hip",right=HIP,grip=True,s=.6)
        pose("End belt move",right=HIP,s=.6)
        inside("Right belt at hip","right",**{"lastAction.action":6,"lastAction.outcome":2})
        contact="multiple"
    if kind in ("potion","holder","combined","paired","overlap"):
        if not bag_form or bag_form & 0xFFFFFF != 0x803:
            raise ValueError("supply the full BodyPouches.esp:803 FormID in this disposable load order")
        check("Confirm runtime bag",pouchForm=bag_form)
        item("bag","BodyPouches.esp",0x803,bag_form)
        pose("Wait for the holder",right=HIP,s=.6)
        inside("Worn bag and slot","right",pouchWorn=True,availableSlots=5,pouchFlags=1)
    if kind in ("paired","overlap"):
        contact="multiple"
        point=INTERSECTION if kind=="overlap" else HIP
        item("second sword" if kind=="paired" else "sword","Skyrim.esm",GEAR["sword"],GEAR["sword"])
        pose("Reach intersection",right=point,s=.55)
        inside("Two zones with sword","right",**{"equipment.right":GEAR["sword"]})
        pose("Sword tap in intersection",right=point,grip=True,s=.1)
        pose("Release in intersection",right=point,s=.5)
        check("Sword on belt",pouchFlags=1,**{"equipment.right":0,"lastAction.action":3,"lastAction.outcome":2})
    def remove_bag(pitch=None):
        if pitch:
            inspect_hip(True,pitch)
            series("Worn bag view",20,.6,True)
        action("Remove pouch","papyrus",dict(action="call",script="Actor",function="UnequipItem",
               self=dict(form="0x14"),args=[dict(form=f"0x{bag_form:08X}"),False,True],timeoutMs=3000),"called",True)
        if pitch:
            series("Bare hip view",20,.6,False)
            inspect_hip(False)
        pose("Wait for holder removal",s=.75)
        check("Confirm inactive bag",pouchFlags=1,pouchWorn=False,availableSlots=4)
    def finish_pouch(reach_point):
        draw("empty bag",reach_point)
        check("Reject empty bag",pouchFlags=3,**{"lastAction.action":4,"lastAction.outcome":3,
              "lastAction.physicalHand":forms[side],"lastAction.base":0})
        reset_point=FRONT_BAG["right"] if front_bag else HIP
        pose("Return to worn bag",right=reset_point,s=.5)
        inside("Check filter contact","right")
        pose("Hold for a new filter",right=reset_point,grip=True,s=3.4)
        pose("Clear filter",right=reset_point,s=.5)
        check("Confirm filter reset",pouchFlags=1,pouchWorn=True,
              **{"lastAction.action":7,"lastAction.outcome":2})
        remove_bag(73 if look else None)
    if kind == "cancel":
        for hand in ("left","right"):
            contact="vrif.player/chest."+hand
            pose("Reach chest "+hand,*CHEST,hand,s=.75)
            inside("Chest contact "+hand,hand,pouchFlags=0,eitherHand=False,slotCount=4)
            pose("Begin adjustment "+hand,*CHEST,hand,grip=True,s=1.85)
            check("Armed adjustment "+hand,**{"lastAction.action":5,"lastAction.physicalHand":forms[hand]})
            frame=frame_at(CHEST)
            # Vive grip plus trigger, with the grip continuously held.
            controller=frame[hand]["controller"]
            controller["pressed"]=controller["touched"]=(1<<2)|(1<<33)
            controller["axes"][1][0]=1
            action("Press trigger "+hand,"driver",dict(action="publish",holdSeconds=10,frame=frame),"published",True)
            series("Settle trigger "+hand,3,.25)
            check("Both buttons "+hand,**{"hands."+hand+".grip":True,"hands."+hand+".trigger":True})
            pose("Move cancelled "+hand,*AWAY,hand,grip=True,s=.55)
            pose("Release cancelled "+hand,*AWAY,hand,s=.55)
            check("After cancel "+hand,**{"contact."+hand:"","hands."+hand+".grip":False})
            pose("Return to chest "+hand,*CHEST,hand,s=.55)
            inside("Unchanged chest "+hand,hand)
    elif kind in ("loadout","combined"):
        # Stow in two persistent VRIF zones, equip in reverse, then put the
        # same originals back and switch hands. No test-side re-equipping.
        def put(label,gear,logical,position):
            nonlocal contact
            hand=("left" if logical=="right" else "right") if left_handed else logical
            contact="vrif.player/waist."+("left" if gear=="shield" else "right")
            where=(position,AWAY[1]) if hand=="left" else (AWAY[0],position)
            pose("Reach "+label,*where,hand,s=.6)
            inside("Contact "+label,hand,**{"sourceEquipment."+logical:GEAR[gear]})
            pose("Press "+label,*where,hand,grip=True,s=.10)
            pose("Release "+label,*where,hand,s=.7)
            check("Stow "+label,**{"lastAction.action":3,"lastAction.outcome":2,
                  "lastAction.base":GEAR[gear],"lastAction.physicalHand":forms[hand],"equipment."+logical:0})
        def held(label,left,right):
            expected={"sourceEquipment.left":GEAR[left],"sourceEquipment.right":GEAR[right]}
            check("Equipped "+label,**expected)
            if label=="Reverse" and cycle:
                save_state()
            if look:
                pose("Present "+label,(-.175,1.43,-.58),(.175,1.43,-.58),s=.9)
                check("Check "+label+" view",**expected)
                series(label+" view",20,.6)
                pose("Lower "+label,s=.8)
        if resume:
            pose("Settle cold load",s=1.)
        else:
            for gear,hand,position in (("greatsword","right",POSE),("shield","left",LEFT_BELT)):
                item(gear,"Skyrim.esm",GEAR[gear],GEAR[gear])
                put(gear,gear,hand,position)
            if kind=="combined":
                # Both hands are free. Bind both weapons before storing the bottle so
                # the three bindings must survive the same save and load.
                contact="bodypouches2/potion-bag"
                deposit("potion",0x3EADD,HIP,pouchFlags=3)
                pose("Leave filled pouch",s=.6)
                contact="vrif.player/waist.left"
            draw("main shield",LEFT_BELT_CROSS,"right")
            contact="vrif.player/waist.right"
            draw("offhand greatsword",RIGHT_BELT_CROSS_ARMED,"left")
        held("Reverse","greatsword","shield")
        put("returned shield","shield","right",LEFT_BELT_ARMED if left_handed else LEFT_BELT_CROSS_ARMED)
        put("returned greatsword","greatsword","left",POSE)
        draw("main greatsword",POSE,"left" if left_handed else "right")
        contact="vrif.player/waist.left"
        draw("offhand shield",LEFT_BELT_CROSS_ARMED if left_handed else LEFT_BELT_ARMED,
             "right" if left_handed else "left")
        held("Standard","shield","greatsword")
        if cycle:
            # Exercise restoration after the same private WEAP has been
            # repurposed for a different model, unlike an immediate reload.
            load_state()
            pose("Settle restored loadout",s=1.)
            check("Restored loadout",**{"sourceEquipment.left":GEAR["greatsword"],
                  "sourceEquipment.right":GEAR["shield"]})
            if kind=="combined":
                put("reloaded shield","shield","right",LEFT_BELT_CROSS_ARMED)
                put("reloaded greatsword","greatsword","left",POSE)
                contact="bodypouches2/potion-bag"
                draw("potion",HIP)
                check("Confirm withdrawal",pouchWorn=True,pouchFlags=3,privateCount=0,
                      **{"lastAction.action":8,"lastAction.outcome":2,
                         "lastAction.physicalHand":2,"lastAction.base":0x3EADD})
                finish_pouch(HIP)
    elif kind == "move":
        moved = (.35,.92,-.17)
        if assigned:
            base=GEAR["sword"]
            item("sword","Skyrim.esm",base,base)
            pose("Equip at belt",right=POSE,s=.5)
            inside("Equipped before moving","right",**{"equipment.right":base})
            pose("Grip to assign",right=POSE,grip=True,s=.10)
            pose("Assign before moving",right=POSE,s=.55)
        pose("Enter belt",right=POSE)
        inside("Before move","right")
        pose("Hold to adjust",right=POSE,grip=True,s=1.8)
        check("Moving", **{"lastAction.action": 5})
        pose("Slide right",right=moved,grip=True)
        pose("Commit position",right=moved)
        check("After move", **{"lastAction.action": 6, "lastAction.outcome": 2})
        if cycle:
            checkpoint()
        pose("Find new position",right=moved)
        inside("Inside moved slot","right")
        if assigned:
            draw("moved sword",moved)
            pose("Return sword to new location",right=moved,s=.5)
            inside("Check reassignment contact","right")
            pose("Grip to stow again",right=moved,grip=True,s=.1)
            pose("Stow inside moved slot",right=moved,s=.55)
            inside("Stowed at new position","right",**{"lastAction.action":3,"lastAction.outcome":2,"lastAction.base":base})
        pose("Hold to reset",right=moved,grip=True,s=3.3)
        pose("Reset slot",right=moved)
        check("After reset", **{"lastAction.action": 7,"lastAction.outcome": 2})
        pose("Return to belt",right=POSE)
        inside("Inside original slot","right")
        if outside:
            pose("Both hands away",s=.7)
            check("Before outside press",**{"contact.left":"","contact.right":""})
            pose("Native secondary grip",hand="left",grip=True,s=.12)
            check("During outside press",**{"hands.left.grip":True})
            pose("Hold native grip",hand="left",grip=True,s=.45)
            check("Before outside release",**{"hands.left.grip":True})
            pose("Native secondary release",hand="left",s=.08)
            check("Early outside release",**{"hands.left.grip":False})
            pose("Settle outside release",hand="left",s=.40)
            check("After outside press")
            pose("Pause after outside press",s=1.5)
            check("After outside settle")
    elif kind == "holder":
        # Deliberately move the *actual worn holder* into clear space ahead
        # of the torso. The ordinary downward view can occlude the hip.
        moved = (.18,1.08,-.56)
        pose("Hold bag to adjust",right=HIP,grip=True,s=1.8)
        check("Moving bag",**{"lastAction.action":5,"lastAction.physicalHand":2})
        pose("Slide bag forward",right=moved,grip=True)
        pose("Commit bag position",right=moved,s=.65)
        inside("Front bag","right",pouchWorn=True,**{"lastAction.action":6,"lastAction.outcome":2})
        remove_bag(44)
    elif kind in ("potion","loose","paired","overlap"):
        target = POSE if kind=="loose" else HIP
        expected = dict(pouchFlags=3) if kind!="loose" else dict(pouchFlags=0,eitherHand=False,slotCount=4)
        deposit("potion",0x3EADD,INTERSECTION if kind=="overlap" else target,**expected)
        if kind=="overlap":
            contact="bodypouches2/potion-bag"
        if front_bag:
            inside("Grip filled pouch here","right",pouchFlags=3)
            pose("Hold filled pouch",right=HIP,grip=True,s=1.9)
            check("Adjust filled pouch",pouchFlags=3,**{"lastAction.action":5})
            pose("Bring filled pouch forward",right=FRONT_BAG["right"],grip=True,s=.6)
            pose("Release filled pouch",right=FRONT_BAG["right"],s=.65)
            inside("Moved filled pouch","right",pouchFlags=3,**{"lastAction.action":6,"lastAction.outcome":2})
            pose("Leave relocated pouch",s=.5)
        if mixed:
            for label,base in (("stronger healing",0x3EADE),("magicka",0x3EAE0),("poison",0x3A5A4)):
                stock("Add "+label,"Skyrim.esm",base,1)
            check("Mixed bag inventory",pouchFlags=3)
        if cycle:
            # The negative control intentionally leaves the exact rejected
            # object on the ground. Keep the positive withdrawal fixture
            # independent of any later interaction with that loose bottle.
            save_state()
        if mismatch:
            deposit("magicka",0x3EAE0,target,**expected,**{"lastAction.action":2,"lastAction.outcome":3,
                                         "lastAction.base":0x3EAE0,"rejectedWorld.loaded":True})
            # The loose bottle at the palm can leave WSActivateRollover
            # open. Move both unpressed hands clear. Never dismiss the
            # prompt or suppress the normal readiness checks before load.
            inspect_hip(False,label="Move clear of bottle")
            check("Hands away from bottle",**{"contact.left":"","contact.right":"",
                  "hands.left.holding":False,"hands.right.holding":False,"pouchFlags":3})
        if cycle:
            load_state()
        reach_point = FRONT_BAG[side] if front_bag else target
        draw("potion",reach_point)
        if close_hands:
            return scn
        check("Confirm withdrawal", **expected, **{"lastAction.action":8,"lastAction.outcome":2,
             "lastAction.physicalHand":forms[side],"lastAction.base":0x3EADD})
        if kind=="loose":
            draw("empty belt",target)
            check("Reject empty belt",**expected,**{"lastAction.action":4,"lastAction.outcome":3,
                  "lastAction.physicalHand":forms[side],"lastAction.base":0x3EADD})
            return scn
        if mixed:
            draw("stronger bottle",reach_point)
            check("Confirm stronger withdrawal", pouchFlags=3, **{"lastAction.action":8,"lastAction.outcome":2,
                 "lastAction.physicalHand":forms[side],"lastAction.base":0x3EADE})
        finish_pouch(reach_point)
    else:
        base = GEAR[kind]
        item(kind,"Skyrim.esm",base,base)
        source = "left" if kind == "shield" else "right"
        def reach(hand,other_armed=False):
            if source == "right":
                return RIGHT_BELT_CROSS_ARMED if other_armed and hand=="left" else POSE
            return LEFT_BELT if hand == "left" else LEFT_BELT_CROSS
        position = reach(source)
        loc = (position, AWAY[1]) if source == "left" else (AWAY[0],position)
        pose("Hand to belt "+kind,*loc,source,s=.55)
        inside("Observe belt "+kind,source)
        pose("Close "+source+" "+kind,*loc,source,grip=True,s=.10)
        pose("Open "+source+" "+kind,*loc,source,s=.55)
        check("Observe stow "+kind, **{"lastAction.action":3,"lastAction.outcome":2,"lastAction.base":base})
        if cycle and not relay:
            checkpoint()
        position = reach(side)
        draw("iron "+kind+" "+side,position)
        check("Final equipment", **{"sourceEquipment."+side:base,"lastAction.action":4,
              "lastAction.outcome":2,"lastAction.physicalHand":forms[side]})
        def show(label, active):
            if not look:
                return
            pose("Present "+label,(-.25,1.43,-.54),(.25,1.43,-.54),s=.9)
            check("Check "+label, **{"sourceEquipment."+h:base if h in active else 0 for h in forms})
            series(label,20,.6)
            pose("Lower "+label,s=.8)
        if not (relay and cycle):
            show("Single view",(side,))
        if relay:
            other = "right" if offhand else "left"
            if cycle:
                checkpoint("Observe restored equipment")
                show("Single view",(side,))
            draw("blocked duplicate",reach(other,True),other)
            check("Reject second copy", **{"sourceEquipment."+side:base, "sourceEquipment."+other:0,
                  "lastAction.action":4,"lastAction.outcome":3,"lastAction.physicalHand":forms[other]})
            loc = (position,AWAY[1]) if offhand else (AWAY[0],position)
            pose("Return proxy to same slot",*loc,side,s=.45)
            inside("Check proxy contact",side)
            pose("Close on proxy",*loc,side,grip=True,s=.10)
            pose("Open on proxy",*loc,side,s=.6)
            check("Observe proxy retirement",**{"lastAction.action":3,"lastAction.outcome":2,
                  "lastAction.base":base,"equipment.left":0,"equipment.right":0})
            draw("other hand",reach(other),other)
            check("Final transfer",**{"sourceEquipment."+side:0,"sourceEquipment."+other:base,
                  "lastAction.action":4,"lastAction.outcome":2,"lastAction.physicalHand":forms[other]})
            if not pair:
                show("Transfer view",(other,))
            if pair:
                stock("Add identical weapon","Skyrim.esm",base,2)
                pose("Wait for spare preview",s=.7)
                check("Two originals", privateCount=1)
                draw("second real copy",reach(side,True),side)
                check("Dual equipment",privateCount=2,**{"sourceEquipment.left":base,"sourceEquipment.right":base,
                      "lastAction.action":4,"lastAction.outcome":2,"lastAction.physicalHand":forms[side]})
                show("Dual view",("left","right"))
                stock("Remove one original","Skyrim.esm",base,1)
                pose("Audit single remaining weapon",s=.8)
                check("One original left",privateCount=1)
                stock("Remove last original","Skyrim.esm",base,0)
                pose("Audit no remaining weapons",s=.8)
                check("No original left",privateCount=0,**{"equipment.left":0,"equipment.right":0})
    return scn


def expect_suite(scenario, suite, case=None, left=False):
    """Fail before fixture creation if the selected profile has the wrong consumers."""
    if suite not in ("core", "full"):
        raise ValueError("unknown plugin combination")
    full = suite == "full"
    if full and case in ("cancel","loose"):
        raise ValueError(case+" requires the standalone suite")
    if not full and (case in ("potion","holder","loadout","combined","paired","overlap","greatsword","battleaxe","hammer")
                     or case=="shield" and not left):
        raise ValueError(case+" requires a companion in this configuration")
    initial = next(row for row in scenario["steps"] if row["name"]=="Initial player")
    for key, value in (("slotCount",5 if full else 4), ("pouchFlags",int(full)), ("eitherHand",full)):
        initial["assert"].append(dict(path="result."+key,equals=value))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("packet",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--case",choices=[*GEAR, "move", "potion", "loose", "holder", "loadout", "combined", "paired", "overlap", "cancel"],required=True)
    parser.add_argument("--suite", choices=["core","full"], help="check companion registrations before any items are added")
    parser.add_argument("--left",action="store_true")
    parser.add_argument("--cycle",action="store_true")
    parser.add_argument("--resume",type=Path,help="loadout only, use prior disposable ESS with SKSE sidecar")
    parser.add_argument("--left-handed",action="store_true",help="resume a loadout in a separate left-handed profile")
    parser.add_argument("--relay",action="store_true",help="try to draw an unavailable second copy, stow, then change hands")
    parser.add_argument("--assigned",action="store_true",help="move an assigned sword slot, draw, stow and reset")
    parser.add_argument("--pair",action="store_true",help="after relay add a second original and check loss of stock")
    parser.add_argument("--outside",action="store_true",help="test stock secondary Vive grip away from the slots after move")
    parser.add_argument("--look",action="store_true",help="hold paired views of the bag or equipped weapons")
    parser.add_argument("--mixed",action="store_true",help="verify effect matching, weakest first, magicka and poison left alone")
    parser.add_argument("--front-bag",action="store_true",help="move the filled pouch forward using an actual grip before saving")
    parser.add_argument("--mismatch",action="store_true",help="release a magicka bottle after assigning healing")
    parser.add_argument("--direct-grip",action="store_true",
                        help="press the Vive grip at confirmed contact and immediately start the bounded draw")
    parser.add_argument("--bag-form",type=lambda x:int(x,0))
    parser.add_argument("--higgs-packet",type=Path,help="also sample an independent prepared AutotestHiggs plugin")
    parser.add_argument("--close-hands",action="store_true",help="bring both gripping hands to the drawn bottle")
    args = parser.parse_args()
    sample = json.loads((args.packet/"scenario.json").read_bytes())["steps"][0]
    independent = json.loads((args.higgs_packet/"scenario.json").read_bytes())["steps"][0] if args.higgs_packet else None
    result = build(sample,args.case,args.left,args.bag_form,args.cycle,independent,args.relay,args.assigned,
                   args.pair,args.outside,args.look,args.mixed,args.mismatch,args.resume,args.left_handed,args.front_bag,
                   args.direct_grip,args.close_hands)
    if args.suite:
        expect_suite(result,args.suite,args.case,args.left)
    with args.output.open("x",encoding="utf-8",newline="\n") as file:
        json.dump(result,file,indent=2)
        file.write("\n")


if __name__ == "__main__":
    main()
