"""Offline controls for the two independent observation streams. No game or host."""
import contextlib
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from make_scenario import build
from verify_run import independent_potion, check_layout, editor_geometry, verify_models, pair_stock, restored_sample, verify_release
from verify_run import verify_input, check_contact, verify_window_frame, mixed_potion
from verify_run import mounted_gear, retired_gear, loose_potion, wrong_effect, verify_loadout, bag_recipe
from verify_run import cold_pair, cancelled, presented_hands, bag_motion, verify_suite, NEXUS_DLLS

BASE = 0x3EADD

def sample(extension):
    return {"tool":"test-extension","args":{"extension":extension,"operation":"sample",
             "request":{"targetFormId":20}},"assert":[{"path":"result.actor.form","equals":20}]}


def streams(cycle, side):
    """Use two distinct world objects so a verifier cannot assume the old ID."""
    scenario = build(sample("vrif.player-slots"),"potion",side=="left",0xA000803,cycle,sample("autotest.higgs"))
    names = [s["name"][12:] for s in scenario["steps"] if s["name"].startswith("Independent ")]
    assert len(names)==7+cycle
    vrif, provider = {}, {}
    events = []
    epoch = 1
    source = {"baseFormId":BASE, "refFormId":0xFF000801, "handle":101}
    output = dict(source, refFormId=0xFF000802, handle=102)
    for i,key in enumerate(names):
        if key=="Observe restored state":
            events=[]
            epoch+=1
        if key in ("Actual hold potion","Observe after release potion","Observe draw potion","Observe equipped potion"):
            events.append(dict(seq=len(events)+1, lifecycleEpoch=epoch, producerFrame=i+10,
                   physicalHand="right" if i<4 else side, identityKnown=True,
                   kind="grabbed" if key in ("Actual hold potion","Observe draw potion") else "dropped",
                   **(source if i<4 else output)))
        hands={h:{"holding":False,"held":None} for h in ("left","right")}
        if i in (1,2):
            hands["right"]={"holding":True,"held":source}
        if key=="Observe draw potion":
            hands[side]={"holding":True,"held":output}
        count = int(key in ("Observe after release potion","Observe restored state","Observe overlap potion"))
        meta=dict(actor={"form":20},process={"pid":10},lifecycleEpoch=epoch,sample={"producerMonotonicNs":i+1})
        vrif[key]=dict(**meta,hands=hands,counts={str(BASE):count})
        provider["Independent "+key]={"result":deepcopy(dict(**meta,ok=True,readOnly=True,provider="autotest_higgs",
            higgs=dict(**hands,events=events,lastSeq=len(events),count=count,countByBase={str(BASE):count},
                       inventoryStatus="available",complete=True,coherent=True,overflow=0,invalidEvents=0)))}
    return vrif,provider


class Evidence(unittest.TestCase):
    def test_bag_recipe(self):
        recipe=dict(output=0xA000803,quantity=1,workbench=0x7866A,slotMask=1<<30,conditions=False,
                    required=2,ingredients=[dict(id=0xDB5D2,quantity=1),dict(id=0x800E4,quantity=1)])
        row=dict(pouchForm=recipe["output"],pouchRecipe=recipe)
        with contextlib.redirect_stdout(io.StringIO()):
            bag_recipe(row)
            for key in recipe:
                bad=deepcopy(row)
                bad["pouchRecipe"][key]=True if key=="conditions" else [] if key=="ingredients" else 0
                self.assertRaises(ValueError,bag_recipe,bad)
            recipe["ingredients"][0]["quantity"]=2
            self.assertRaises(ValueError,bag_recipe,row)

    def test_loadout(self):
        seq=build(sample("vrif.player-slots"),"loadout",False,None,True,look=True)
        steps=seq["steps"]
        self.assertEqual([s["name"] for s in steps if s["args"].get("sampling")],["Reverse view","Standard view"])
        names=[s["name"] for s in steps]
        self.assertLess(names.index("Save disposable state"),names.index("Stow returned shield"))
        self.assertLess(names.index("Equipped Standard"),names.index("Load disposable state"))
        self.assertEqual(names[-1],"Restored loadout")
        contacts=[(a["path"].split(".")[-1],a["equals"].split(".")[-1]) for step in steps
                  for a in step.get("assert",[]) if a["path"].startswith("result.contact.")]
        self.assertEqual(contacts,[("right","right"),("left","left")]+[("right","left"),("left","right")]*2+
                          [("right","right"),("left","left")])
        positions={x["name"]:x["args"]["request"]["trackingPosition"]["xyz"] for x in steps
                   if x.get("args",{}).get("operation")=="controller.perform"}
        for a,b in (("Reach greatsword","Re-enter offhand greatsword"),
                    ("Reach shield","Re-enter offhand shield"),
                    ("Re-enter main shield","Reach returned shield")):
            self.assertNotEqual(positions[a],positions[b])
            self.assertEqual(positions[b],positions[b.replace("Re-enter","Grip").replace("Reach","Press")])
        info=dict(modelMatches=True,hidden=True,damageMatches=True)
        reverse=dict(privateCount=2,sourceEquipment=dict(left=0x1359D,right=0x12EB6),equipment=dict(left=1,right=2),
                     privateEquipment=dict(left=dict(info,handSlot=0x13F43),right=dict(info,handSlot=0x13F42)))
        standard=dict(privateCount=1,sourceEquipment=dict(left=0x12EB6,right=0x1359D),equipment=dict(left=0x12EB6,right=2),
                      privateEquipment=dict(left=None,right=dict(info,handSlot=0x13F42)))
        for row,switched in ((reverse,True),(standard,False)):
            verify_loadout(row,switched)
            self.assertRaises(ValueError,verify_loadout,row,not switched)
            for key in ("modelMatches","damageMatches","hidden","handSlot"):
                bad=deepcopy(row)
                bad["privateEquipment"]["right"][key]=False
                self.assertRaises(ValueError,verify_loadout,bad,switched)

    def test_separate_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp)
            folder=run/"test-profile"/"saves"
            folder.mkdir(parents=True)
            ess=folder/"Autotest_001_slot_checkpoint.ess"
            ess.write_bytes(b"test ESS")
            params=(sample("vrif.player-slots"),"loadout",False,None,False)
            self.assertRaises(ValueError,build,*params,resume=ess)
            ess.with_suffix(".skse").write_bytes(b"test SKSE")
            self.assertRaises(ValueError,build,*params[:-1],True,resume=ess)
            self.assertRaises(ValueError,build,*params,resume=folder/"unrelated.ess")
            scenario=build(*params,resume=ess,look=True)
            self.assertNotIn("startMode",scenario)
            self.assertFalse(any(s["tool"]=="papyrus" for s in scenario["steps"]))
            self.assertRaises(ValueError,build,*params,left_handed=True,look=True)
            self.assertRaises(ValueError,build,*params,left_handed=True,resume=ess)
            mirror=build(*params,resume=ess,look=True,left_handed=True)
            self.assertEqual(mirror["fixture"],scenario["fixture"])
            def hand_map(scn):
                return [(a["path"],a["equals"]) for step in scn["steps"] for a in step.get("assert",[])
                        if a["path"].startswith("result.contact.")]
            normal,flipped=hand_map(scenario),hand_map(mirror)
            self.assertEqual(len(normal),4)
            self.assertEqual([(a.split(".")[-1],b) for a,b in flipped],
                             [("right" if a.endswith(".left") else "left",b) for a,b in normal])
            def write(data):
                (run/"scenario.json").write_text(json.dumps(data),encoding="utf-8")
            write(scenario)
            self.assertTrue(cold_pair(run))
            for next_path in (ess,ess.with_suffix(".skse")):
                old=next_path.read_bytes()
                next_path.write_bytes(b"changed")
                self.assertRaises(ValueError,cold_pair,run)
                next_path.write_bytes(old)
            scenario["steps"].insert(1,{"name":"simulate re-equip"})
            write(scenario)
            self.assertRaises(ValueError,cold_pair,run)

    def test_palm_comparison(self):
        row=dict(hands=dict(left=dict(position=[-14,0,0]),right=dict(position=[14,0,0])),
                 bipeds={k:dict(WEAPON=dict(position=[14,0,6]),SHIELD=dict(position=[-14,0,6]))
                         for k in ("first","third")},leftHanded=False)
        presented_hands(row)
        row["leftHanded"]=True
        self.assertRaises(ValueError,presented_hands,row)
        row["hands"]["left"],row["hands"]["right"]=row["hands"]["right"],row["hands"]["left"]
        presented_hands(row)
        row["bipeds"]["third"]["WEAPON"]["position"]=[0,0,0]
        self.assertRaises(ValueError,presented_hands,row)

    def test_mirrored_shield(self):
        # Captured native shield normals projected onto the presented
        # palms axis. Verify both physical sides using the same logical hand.
        for left in (False,True):
            x=14 if left else -14
            node=dict(matrix=[0,0,.821 if left else -.821,0,0,.076,0,0,.566])
            row=dict(leftHanded=left,hands=dict(left=dict(position=[-14,0,0]),right=dict(position=[14,0,0])),
                     equipment=dict(right=100),sourceEquipment=dict(right=0x12EB6),
                     bipeds={rig:dict(WEAPON=dict(position=[-x,0,6]),SHIELD=dict(position=[x,0,6]),
                                     parts=[dict(form=100,node=node)]) for rig in ("first","third")})
            presented_hands(row)
            node["matrix"][2]*=-1
            self.assertRaises(ValueError,presented_hands,row)

    def test_cancel(self):
        params=(sample("vrif.player-slots"),"cancel",False,None,False)
        steps=build(*params)["steps"]
        self.assertRaises(ValueError,build,*params,relay=True)
        self.assertRaises(ValueError,build,*params,look=True)
        frames=[s["args"]["frame"] for s in steps if s["tool"]=="driver"]
        self.assertEqual(len(frames),2)
        initial=dict(vrifFrame=1,vrifEpoch=1,vrifGeneration=1,lifecycleEpoch=1,process=5)
        rows={"Initial player":initial}
        for index,side in enumerate(("left","right")):
            buttons=frames[index][side]["controller"]
            self.assertEqual(buttons["pressed"],(1<<2)|(1<<33))
            self.assertEqual(buttons["axes"][1][0],1)
            self.assertEqual(frames[index][("right","left")[index]]["controller"]["pressed"],0)
            slots=[dict(provider="vrif.player",id=key,instance=i+1,center=[22*i,0,0],assignment=0)
                   for i,key in enumerate(("chest.left","chest.right","waist.left","waist.right"))]
            event=dict(action=5,physicalHand=index+1,outcome=1,instance=index+1,frame=3+5*index)
            for i,label in enumerate(("Chest contact","Armed adjustment","Both buttons","After cancel","Unchanged chest")):
                rows[label+" "+side]=dict(initial,vrifFrame=2+i+5*index,slots=slots,pouchFlags=0,eitherHand=False,
                    contact={side:"" if i==3 else "vrif.player/chest."+side},
                    hands={side:dict(grip=i in (1,2),trigger=i==2)},
                    eventSequence=index+(i!=0),lastAction=event if i else {})
        with contextlib.redirect_stdout(io.StringIO()):
            cancelled(rows)
            for label,key,value in (("Both buttons left","hands",dict(left=dict(grip=True,trigger=False))),
                                    ("After cancel right","eventSequence",3),("Unchanged chest right","lastAction",{})):
                wrong=deepcopy(rows)
                wrong[label][key]=value
                self.assertRaises(ValueError,cancelled,wrong)

    def test_wrong_effect(self):
        seq=build(sample("vrif.player-slots"),"potion",False,0x0A000803,True,sample("autotest.higgs"),mismatch=True)
        samples=[s for s in seq["steps"] if s["name"].startswith("Independent ") and s["name"].endswith("magicka")]
        self.assertEqual([s["args"]["request"]["selection"]["baseFormId"] for s in samples],[0x3EAE0]*4)
        steps={s["name"]:s for s in seq["steps"]}
        move=steps["Move clear of bottle"]
        self.assertEqual(move["tool"],"driver")
        for hand in ("left","right"):
            self.assertEqual(move["args"]["frame"][hand]["controller"]["pressed"],0)
        self.assertLess(list(steps).index("Save disposable state"),list(steps).index("Place one magicka"))
        self.assertLess(list(steps).index("Hands away from bottle"),list(steps).index("Load disposable state"))
        ref=dict(refFormId=0xFF0008A7,handle=225,baseFormId=0x3EAE0)
        labels=("Observe after release potion","Before grab magicka","Actual hold magicka",
                "Observe in zone magicka","Observe after release magicka")
        rows={name:dict(vrifFrame=i+1,vrifEpoch=2,vrifGeneration=1,lifecycleEpoch=2,process=10,
                    eventSequence=i,pouchFlags=3,counts={str(BASE):1},
                    slots=[dict(provider="bodypouches2",id="potion-bag",instance=15,insideHands=2)],
                    hands=dict(right=dict(held=ref if i in (2,3) else None,holding=i in (2,3))))
              for i,name in enumerate(labels)}
        rows[labels[-1]].update(lastAction=dict(action=2,outcome=3,physicalHand=2,instance=15,base=0x3EAE0,
            reference=ref["refFormId"]),rejectedWorld=dict(**ref,disabled=False,deleted=False,loaded=True))
        def evidence(name):
            return dict(reference=dict(id="0xFF0008A7"),returned=dict(formId="0xFF0008A7"))
        with contextlib.redirect_stdout(io.StringIO()):
            wrong_effect(rows,evidence)
            mixed=deepcopy(rows)
            for key in labels[1:]:
                mixed[key]["vrifFrame"]+=1
                mixed[key]["counts"][str(0x3EAE0)]=1
            mixed["Mixed bag inventory"]=dict(mixed[labels[1]],vrifFrame=2)
            wrong_effect(mixed,evidence)
            mixed[labels[-1]]["counts"][str(0x3EAE0)]=2
            self.assertRaises(ValueError,wrong_effect,mixed,evidence)
            for change in (dict(loaded=False),dict(disabled=True),dict(deleted=True),dict(handle=223),
                           dict(baseFormId=BASE),dict(refFormId=0xFF0008A8)):
                bad=deepcopy(rows)
                bad[labels[-1]]["rejectedWorld"].update(change)
                self.assertRaises(ValueError,wrong_effect,bad,evidence)
            rows[labels[-1]]["counts"][str(0x3EAE0)]=1
            self.assertRaises(ValueError,wrong_effect,rows,evidence)

    def test_full_bag_motion(self):
        args=(sample("vrif.player-slots"),"potion",True,0xA000803,True,sample("autotest.higgs"))
        seq=build(*args,front_bag=True)
        self.assertRaises(ValueError,build,*args,front_bag=True,mismatch=True)
        names=[s["name"] for s in seq["steps"]]
        check=["Observe after release potion","Moved filled pouch","Save disposable state",
               "Load disposable state","Observe overlap potion","Confirm filter reset"]
        self.assertEqual([n for n in names if n in check],check)
        labels=["Grip filled pouch here","Adjust filled pouch","Moved filled pouch",
                "Observe restored state","Observe overlap potion","Confirm filter reset"]
        rows={}
        for i,label in enumerate(labels):
            gen=2 if i>=3 else 1
            frame=i+1
            # Keep a rigid displacement of the pelvis across the load.
            point=[18,0,-4] if i in (0,1,5) else [0,45,10]
            def row(provider,key,at):
                return dict(provider=provider,id=key,instance=gen,assignment=0,
                            center=[at[0]+gen*50,at[1]+gen*25,at[2]])
            slots=[row("vrif.player","waist.left",[-13,14,0]),row("vrif.player","waist.right",[13,14,0]),
                   row("bodypouches2","potion-bag",point)]
            rows[label]=dict(vrifGeneration=gen,vrifEpoch=gen,lifecycleEpoch=gen,process=1,vrifFrame=frame,
                pouchFlags=3 if i<5 else 1,counts={str(BASE):1},slots=slots,
                lastAction=dict(instance=gen,action=[0,5,6,0,0,7][i],physicalHand=2,outcome=2,base=0,
                                frame=frame,epoch=gen,generation=gen))
        with contextlib.redirect_stdout(io.StringIO()):
            bag_motion(rows)
            for name in labels[2],labels[3],labels[4],labels[5]:
                bad=deepcopy(rows)
                bad[name]["slots"][-1]["center"][0]+=40
                self.assertRaises(ValueError,bag_motion,bad)
            moved=deepcopy(rows)
            for name in labels[2:5]:
                left,right,bag=moved[name]["slots"]
                point=left["center"]
                bag["center"]=[point[0]+20.74,point[1]+24.31,point[2]]
            bag_motion(moved)
            for name in labels[2:5]:
                left,right,bag=moved[name]["slots"]
                point=left["center"]
                bag["center"]=[point[0]+31,point[1]+6,point[2]-4]
            self.assertRaises(ValueError,bag_motion,moved)
            moved[labels[2]]["slots"][1]["center"][0]-=26
            self.assertRaises(ValueError,bag_motion,moved)
            rows[labels[4]]["pouchFlags"]=1
            self.assertRaises(ValueError,bag_motion,rows)

    def test_loose_potion(self):
        seq = build(sample("vrif.player-slots"),"loose",False,None,True,sample("autotest.higgs"))
        self.assertNotIn("BodyPouches.esp",json.dumps(seq))
        self.assertEqual(seq["steps"][-1]["name"],"Reject empty belt")
        self.assertEqual(sum(x["name"].startswith("Independent ") for x in seq["steps"]),8)
        labels=("Before grab potion","Observe after release potion","Observe overlap potion",
                "Observe draw potion","Confirm withdrawal","Reject empty belt")
        rows={}
        for i,key in enumerate(labels):
            belt=dict(provider="vrif.player",id="waist.right",assignment=BASE if i else 0,insideHands=2,instance=1)
            rows[key]=dict(vrifFrame=i+1,vrifGeneration=1,vrifEpoch=1,lifecycleEpoch=1,process=1,
                           eitherHand=False,pouchFlags=0,slots=[belt]+[dict(belt,id=str(n)) for n in range(3)],
                           counts={},hands=dict(right=dict(holding=False)),
                           lastAction=dict(frame=i+1,physicalHand=2,base=BASE,instance=1,action=4,outcome=3))
        with contextlib.redirect_stdout(io.StringIO()):
            loose_potion(rows,"right")
            for change in (dict(pouchFlags=1),dict(eitherHand=True),dict(counts={str(BASE):1})):
                bad=deepcopy(rows)
                bad[labels[-1]].update(change)
                self.assertRaises(ValueError,loose_potion,bad,"right")
            rows[labels[-1]]["slots"][0]["assignment"]=0
            self.assertRaises(ValueError,loose_potion,rows,"right")

    def test_inventory_selection(self):
        seq = build(sample("vrif.player-slots"),"potion",False,0x0A000803,True,sample("autotest.higgs"),mixed=True)
        selections = [s["args"]["request"]["selection"]["baseFormId"] for s in seq["steps"]
                      if s["name"].startswith("Independent ")]
        self.assertEqual(selections,[BASE]*8+[BASE+1]*3)
        self.assertRaises(ValueError,build,sample("vrif.player-slots"),"shield",False,None,False,mixed=True)
        data = {}
        labels = ("Mixed bag inventory","Observe restored state","Observe overlap potion","Observe draw potion",
                  "Confirm withdrawal","Observe overlap stronger bottle","Observe draw stronger bottle",
                  "Observe equipped stronger bottle","Confirm stronger withdrawal","Reject empty bag",
                  "Confirm filter reset","Confirm inactive bag")
        for i,name in enumerate(labels):
            data[name]=dict(counts={str(BASE):int(i<3),str(BASE+1):int(i<6),str(0x3EAE0):1,str(0x3A5A4):1},
                            eventSequence=i,vrifGeneration=2,vrifEpoch=3,lifecycleEpoch=3,vrifFrame=i,process=42,
                            hands=dict(right={"holding":False}))
        data[labels[6]].update(slots=[dict(provider="bodypouches2",id="potion-bag",instance=4)],
            hands=dict(right=dict(holding=True,held=dict(baseFormId=BASE+1,handle=33,refFormId=0xFF000809))),
            lastAction=dict(action=8,outcome=2,base=BASE+1,physicalHand=2,epoch=3,generation=2,
                            frame=6,instance=4,reference=0xFF000809))
        def evidence(_):
            return dict(returned=dict(formId="0xFF000809"))
        with contextlib.redirect_stdout(io.StringIO()):
            mixed_potion(data,"right",evidence)
            for name,base in ((labels[5],BASE),(labels[3],BASE+1),(labels[9],0x3EAE0),(labels[11],0x3A5A4)):
                bad=deepcopy(data)
                bad[name]["counts"][str(base)] ^= 1
                self.assertRaises(ValueError,mixed_potion,bad,"right",evidence)
            self.assertRaises(ValueError,mixed_potion,data,"right",lambda _:dict(returned=None))

    def test_weapon_views(self):
        for case,left,pair in (("shield",False,False),("greatsword",True,True)):
            steps = build(sample("vrif.player-slots"),case,left,None,True,relay=True,pair=pair,look=True)["steps"]
            views = [row["name"] for row in steps if row["args"].get("sampling")]
            self.assertEqual(views,["Single view","Dual view" if pair else "Transfer view"])
            names = [row["name"] for row in steps]
            self.assertLess(names.index("Observe restored equipment"),names.index(views[0]))
            self.assertLess(names.index("Final transfer"),names.index(views[1]))
            self.assertFalse(any(row["tool"]=="capture" for row in steps))

    def test_equipment_sockets(self):
        model = dict(name="private",parent="WEAPON",position=[-1,0,0],hidden=False,radius=21.88,
                     scale=1,center=[-1,2,0],matrix=[.866,0,.5,0,1,0,-.5,0,.866])
        body = dict(parts=[dict(form=2,node=model)],WEAPON=dict(position=[0,0,0],matrix=[1,0,0,0,1,0,0,0,1]),
                    attachments=dict(WEAPON=["private"],SHIELD=[]))
        good = dict(drawn=True,equipment=dict(right=2,left=0),sourceEquipment=dict(right=0x12EB6,left=0),
                    bipeds=dict(first=body,third=deepcopy(body)))
        mounted_gear(good)
        for change in (dict(parent="SHIELD"),dict(hidden=True),dict(position=[20,0,0]),dict(scale=0),
                       dict(radius=40),dict(matrix=[1,0,0,0,1,0,0,0,1]),dict(name="unknown")):
            bad = deepcopy(good)
            bad["bipeds"]["third"]["parts"][0]["node"].update(change)
            self.assertRaises(ValueError,mounted_gear,bad)
        after = deepcopy(good)
        after["equipment"]["right"]=0
        after["bipeds"]["first"]["attachments"]["WEAPON"]=[]
        self.assertRaises(ValueError,retired_gear,good,after)
        after["bipeds"]["third"]["attachments"]["WEAPON"]=[]
        retired_gear(good,after)
        for form,bound in ((0x1359D,56.96),(0x13980,54.86),(0x13981,52.65)):
            good["sourceEquipment"]["right"]=form
            for body in good["bipeds"].values():
                body["parts"][0]["node"]["radius"]=bound
            stock=deepcopy(good)
            stock["equipment"]={"left":form,"right":form}
            for body in stock["bipeds"].values():
                body["parts"][0]["form"]=form
                body["parts"][0]["node"].update(parent="WeaponBack",scale=.75,radius=bound*.75)
            mounted_gear(good,stock)
            stock["bipeds"]["third"]["parts"][0]["node"]["radius"]+=.15
            self.assertRaises(ValueError,mounted_gear,good,stock)
            stock["bipeds"]["third"]["parts"].clear()
            self.assertRaises(ValueError,mounted_gear,good,stock)
            good["bipeds"]["first"]["parts"][0]["node"].update(radius=37.45)
            self.assertRaises(ValueError,mounted_gear,good)

    def test_capture_must_match_process_time_and_state(self):
        meta = dict(pid=44,processImage="SkyrimVR.exe",processCreationTimeFiletime=350,
                    pixelFormat="B8G8R8A8_UNORM",rowStrideBytes=8,crop=dict(width=2,height=2),
                    frames=[dict(offsetBytes=0,systemRelativeTime100ns=150)],status="completed")
        def snap(i):
            return dict(vrifGeneration=1,vrifEpoch=2,lifecycleEpoch=3,vrifFrame=i,
                process=dict(pid=44,identityAvailable=True,createdFileTime100ns=350),
                sample=dict(clock="steady_clock",producerMonotonicNs=i*10000),sameFrame=True,
                actor=dict(form=20),pouchWorn=True,
                slots=[dict(provider="bodypouches2",id="potion-bag",available=True,presentation=2)])
        history = [snap(1),snap(2)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"frames.bgra").write_bytes(bytes(16))
            def verify(fields=meta,rows=history):
                (root/"capture.json").write_text(json.dumps(fields),encoding="utf-8")
                return verify_window_frame(root,rows,True)
            self.assertEqual(verify(),15000)
            gear = dict(equipment={"left":12,"right":0},sourceEquipment={"left":21,"right":0},
                        privateEquipment={"left":{"modelMatches":True},"right":None})
            mock = dict(SHIELD=dict(position=[0,0,0]),parts=[dict(form=12,node=dict(hidden=False,
                       parent="SHIELD",position=[0,0,0],scale=1,radius=22,center=[1,0,0]))])
            armed = [dict(s,**deepcopy(gear),drawn=True,bipeds=dict(first=mock,third=mock)) for s in history]
            prior = dict(snap(0),**gear)
            self.assertEqual(verify_window_frame(root,armed,equipment=prior),15000)
            for field in gear:
                changed = deepcopy(armed)
                changed[0][field]["left"] = 0
                with self.assertRaises(ValueError):
                    verify_window_frame(root,changed,equipment=prior)
            for change in (dict(pid=42),dict(processCreationTimeFiletime=351),
                           dict(frames=[]),dict(frames=[dict(offsetBytes=0,systemRelativeTime100ns=250)])):
                with self.assertRaises(ValueError):
                    verify({**meta,**change})
            for change in (dict(pouchWorn=False),dict(sameFrame=False),dict(vrifFrame=1),dict(vrifEpoch=4)):
                with self.assertRaises(ValueError):
                    verify(rows=[snap(1),dict(snap(2),**change)])
            (root/"frames.bgra").write_bytes(bytes(15))
            with self.assertRaises(ValueError):
                verify()

    def test_scene_wrapper_presence(self):
        def state(attached):
            return dict(sceneLoaded=True,presentations=[dict(instance="11",hidden=not attached,
                        radius=14.0,position=[1,2,3],center=[1,2,14])],
                        slots=[dict(id="potion-bag",provider="bodypouches2",instance=11,center=[1,2,3],radius=9,
                                    presentation=2 if attached else 0)])
        rows = {"Confirm runtime bag":state(False),"Worn bag and slot":state(True),
                "Front bag":state(True),"Confirm inactive bag":state(False)}
        with contextlib.redirect_stdout(io.StringIO()):
            verify_models(rows,"holder")
            for key,value in (("hidden",True),("instance","22"),("radius",0),("center",[0,float("nan"),0]),
                              ("center",[4750,1107,9913])):
                bad=deepcopy(rows)
                bad["Front bag"]["presentations"][0][key]=value
                self.assertRaises(ValueError,verify_models,bad,"holder")
            rows["Confirm inactive bag"]["presentations"][0]["hidden"]=False
            self.assertRaises(ValueError,verify_models,rows,"holder")
            rows["Confirm inactive bag"]=state(False)
            model = dict(hidden=False,physics=False,world=[1,2,3],local=[0,0,0])
            rows["Front bag"]["presentations"][0]["models"]=[model]
            verify_models(rows,"holder")
            for change in (dict(hidden=True),dict(physics=True),dict(local=[3,0,0]),dict(world=[1,2,45])):
                bad=deepcopy(rows)
                bad["Front bag"]["presentations"][0]["models"][0].update(change)
                self.assertRaises(ValueError,verify_models,bad,"holder")

    def test_holder_sequence(self):
        sequence = build(sample("vrif.player-slots"),"holder",False,0x0A000803,False)["steps"]
        names = [step["name"] for step in sequence]
        self.assertLess(names.index("Front bag"),names.index("Worn bag view"))
        self.assertLess(names.index("Worn bag view"),names.index("Remove pouch"))
        self.assertLess(names.index("Remove pouch"),names.index("Bare hip view"))
        for row in sequence:
            for assertion in row.get("assert",[]):
                self.assertEqual(len(set(assertion)-{"path"}),1)

    def test_contact_uses_identity_and_availability(self):
        rows = [dict(provider="vrif.player",id="waist.right",available=True,insideHands=2),
                dict(provider="bodypouches2",id="potion-bag",available=False,insideHands=3)]
        contact = {"left":"","right":"vrif.player/waist.right"}
        data = dict(slots=rows,contact=contact)
        check_contact(data)
        rows.reverse()
        check_contact(data)
        rows[0]["available"]=True
        with self.assertRaises(ValueError):
            check_contact(data)
        contact.update(left="bodypouches2/potion-bag",right="multiple")
        check_contact(data)

    def test_require_contact_before_grip(self):
        for case,left,zone in (("shield",False,"vrif.player/waist.left"),
                               ("greatsword",True,"vrif.player/waist.right"),
                               ("potion",True,"bodypouches2/potion-bag"),
                               ("move",False,"vrif.player/waist.right")):
            steps = build(sample("vrif.player-slots"),case,left,0x0A000803,False,
                          relay=case in ("shield","greatsword"),assigned=case=="move")["steps"]
            guards = 0
            for i,row in enumerate(steps):
                req = row["args"].get("request",{})
                if req.get("grip") != "closed":
                    continue
                if row["name"].startswith(("Draw ","Slide ","Move held ")):
                    continue
                self.assertEqual(steps[i-1]["tool"],"test-extension")
                self.assertIn({"path":"result.contact."+req["hand"],"equals":zone},steps[i-1]["assert"])
                guards += 1
            self.assertGreaterEqual(guards,3)

    def test_hip_view(self):
        seq = build(sample("vrif.player-slots"),"potion",False,0x0A000803,False,look=True)
        views = [s["args"]["frame"] for s in seq["steps"] if s["tool"]=="driver"]
        self.assertEqual(len(views),2)
        self.assertGreater(views[0]["hmd"]["matrix"][6],.95)
        self.assertEqual(views[1]["hmd"]["matrix"][6],0)
        for hand in ("left","right"):
            self.assertEqual(views[0][hand],views[1][hand])
            self.assertFalse(views[0][hand]["controller"]["pressed"])
        self.assertFalse(any(s["tool"]=="capture" for s in seq["steps"]))
        self.assertFalse(any(s.get("poll") for s in seq["steps"] if s["tool"] in ("driver","input")))

    def test_left_belt_tracking(self):
        seq = build(sample("vrif.player-slots"),"shield",False,None,False,relay=True)
        positions = {row["name"]:row["args"]["request"]["trackingPosition"]["xyz"] for row in seq["steps"]
                     if row["args"].get("request",{}).get("action")=="pose_and_grip"}
        self.assertNotEqual(positions["Hand to belt shield"],positions["Re-enter iron shield right"])
        self.assertEqual(positions["Hand to belt shield"],positions["Re-enter other hand"])
        self.assertEqual(positions["Re-enter iron shield right"],positions["Return proxy to same slot"])

    def test_native_grip(self):
        def state(frame,z=200,sneaking=False):
            return dict(process=1,vrifGeneration=1,vrifEpoch=1,lifecycleEpoch=1,vrifFrame=frame,eventSequence=2,
                        actorZ=z,sneaking=sneaking,slots=[dict(insideHands=0)])
        data = {"Initial player":state(1),"Inside":state(2),"Before outside press":state(3),
                "After outside press":state(4,270),"After outside settle":state(5)}
        with contextlib.redirect_stdout(io.StringIO()):
            verify_input(data,True)
            for key,value in (("Inside",state(2,250)),("Inside",state(2,200,True)),
                              ("After outside press",state(4)),("After outside settle",dict(state(5),eventSequence=3))):
                with self.assertRaises(ValueError):
                    verify_input({**data,key:value},True)

    def test_loaded_suite(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            logs = root/"evidence"
            logs.mkdir()
            session = dict(gameTermination=dict(identityVerified=True,game=dict(pid=17,birth=200)))
            (root/"result.json").write_text(json.dumps(session))
            initial = dict(pouchFlags=0,eitherHand=False,slotCount=4,
                           process=dict(identityAvailable=True,pid=17,createdFileTime100ns=200))
            rows = [dict(path="SKSE/Plugins/"+k,sha256=v,status="verified") for k,v in NEXUS_DLLS.items()]
            def dispatch():
                event = dict(kind="skse-predispatch-vfs-verified",observation=dict(files=rows))
                (root/"steps.jsonl").write_text(json.dumps(event)+"\n",encoding="utf-8")
            def loaded(names):
                entries = [f"plugin D:\\VR Test\\Data\\SKSE\\Plugins\\\\{k} (00000001 demo 00000000) loaded correctly (handle 1)" for k in names]
                (logs/"sksevr.log").write_text("\n".join(entries),encoding="utf-8")
            core = [*NEXUS_DLLS,"BodySlots.dll"]
            full = [*core,"EitherHand.dll","BodyPouches.dll"]
            dispatch()
            loaded(core)
            verify_suite(root,initial,"core")
            with self.assertRaises(ValueError):
                verify_suite(root,initial,"full")
            loaded(full)
            with self.assertRaises(ValueError):
                verify_suite(root,initial,"core")
            initial.update(eitherHand=True,pouchFlags=1,slotCount=5)
            verify_suite(root,initial,"full")
            for bad in (full[:-1],full+["VRIK.dll"],full[1:]):
                loaded(bad)
                with self.assertRaises(ValueError):
                    verify_suite(root,initial,"full")
            loaded(full)
            for row in rows:
                digest = row["sha256"]
                row["sha256"] = "0"*64
                dispatch()
                with self.assertRaises(ValueError):
                    verify_suite(root,initial,"full")
                row["sha256"] = digest
            dispatch()
            initial["process"]["createdFileTime100ns"]=201
            with self.assertRaises(ValueError):
                verify_suite(root,initial,"full")

    def test_release_vfs(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            package = root/"VRIF-Player-Slots-1.zip"
            files = {"SKSE/Plugins/BodySlots.dll":b"fixture","SKSE/Plugins/BodySlots/player-slots.json":b"default"}
            with zipfile.ZipFile(package,"x") as archive:
                for path,payload in files.items():
                    archive.writestr(path,payload)
            def digest(payload):
                return hashlib.sha256(payload).hexdigest()
            (root/"SHA256SUMS.txt").write_text(digest(package.read_bytes())+"  "+package.name+"\n",encoding="ascii")
            editor = root/"export.json"
            editor.write_bytes(b"edited")
            rows = [dict(path=k,sha256=digest(v),status="verified") for k,v in files.items()]
            def evidence():
                item = dict(kind="skse-predispatch-vfs-verified",observation=dict(files=rows))
                (root/"steps.jsonl").write_text(json.dumps(item)+"\n",encoding="utf-8")
            initial = dict(pouchFlags=0,eitherHand=False)
            evidence()
            verify_release(root,root,initial)
            (root/"packages").mkdir()
            nested = root/"packages"/package.name
            nested.write_bytes(package.read_bytes())
            with self.assertRaises(ValueError):
                verify_release(root,root,initial)
            package.unlink()
            with self.assertRaises(ValueError):
                verify_release(root,root,initial)
            (root/"SHA256SUMS.txt").write_text(digest(nested.read_bytes())+"  packages/"+nested.name+"\n",encoding="ascii")
            verify_release(root,root,initial)
            with self.assertRaises(ValueError):
                verify_release(root,root,initial,editor)
            rows[1]["sha256"]=digest(editor.read_bytes())
            evidence()
            verify_release(root,root,initial,editor)
            rows[0]["sha256"]=digest(b"wrong DLL")
            evidence()
            with self.assertRaises(ValueError):
                verify_release(root,root,initial,editor)

    def test_poll_only_readiness(self):
        for relay,label in ((False,"Observe restored state"),(True,"Observe restored equipment")):
            steps=build(sample("vrif.player-slots"),"greatsword",True,None,True,relay=relay)["steps"]
            polled = [s for s in steps if s.get("poll")]
            self.assertEqual([s["name"] for s in polled],[label])
            for s in polled:
                self.assertEqual(s["args"]["operation"], "sample")
                self.assertEqual(s["args"]["subjectSampling"]["identityPaths"],{"actor.form":"targetFormId"})

    def test_readiness_sample(self):
        first = dict(provider="vrif_player_slots",ok=True,readOnly=True,process=1,lifecycleEpoch=3,
                     actor={"form":20},eventsComplete=False,serviceStatus=8)
        last = dict(first,eventsComplete=True,serviceStatus=0)
        data = dict(complete=True,count=2,convergence=dict(status="matched",matchedAtSample=2),
                    samples=[dict(result=first),dict(result=last)])
        self.assertEqual(restored_sample(data),last)
        for patch in (dict(complete=False),dict(count=1),dict(convergence=dict(status="exhausted"))):
            with self.assertRaises(ValueError):
                restored_sample(dict(data,**patch))
        for field,value in (("lifecycleEpoch",2),("process",5),("actor",{"form":19}),("readOnly",False)):
            broken = deepcopy(data)
            broken["samples"][0]["result"][field]=value
            with self.assertRaises(ValueError):
                restored_sample(broken)

    def test_real_pair_stock(self):
        base = 0x13981
        def snapshot(n,count,hands):
            equipment, original, private = {},{},{}
            for i,side in enumerate(("right","left")):
                equipment[side] = 0x0B000800+i if side in hands else 0
                original[side] = base if side in hands else 0
                private[side] = (dict(localId=0x800+i,handSlot=0x13F42+i,hidden=True,modelMatches=True,
                                      damageMatches=True) if side in hands else None)
            return dict(process=1,vrifGeneration=1,vrifEpoch=1,lifecycleEpoch=1,vrifFrame=n,eventSequence=n,
                        slots=[dict(provider="vrif.player",id="waist.right",instance=2,assignment=base)],
                        equipment=equipment, sourceEquipment=original, privateEquipment=private,eitherHand=True,
                        counts={str(base):count},privateCount=len(hands),
                        lastAction=dict(action=4,outcome=2,physicalHand=2,base=base,epoch=1,frame=n,generation=1,instance=2))
        data = {"Final transfer":snapshot(1,1,["left"]),"Two originals":snapshot(2,2,["left"]),
                "Dual equipment":snapshot(3,2,["left","right"]),"One original left":snapshot(4,1,["right"]),
                "No original left":snapshot(5,0,[])}
        with contextlib.redirect_stdout(io.StringIO()):
            pair_stock(data,"right",base)
        for name,modified in (("Dual equipment",snapshot(3,1,["left","right"])),
                              ("One original left",snapshot(4,1,["left","right"])),
                              ("No original left",snapshot(5,0,["right"]))):
            with self.assertRaises(ValueError):
                pair_stock({**data,name:modified},"right",base)
        data["Dual equipment"]["equipment"]["right"]=0x0B000801
        with self.assertRaises(ValueError):
            pair_stock(data,"right",base)

    def test_model_evidence(self):
        def snapshot(value):
            return dict(slots=[dict(id="waist.left",provider="vrif.player",presentation=value)])
        data = {"Observe belt shield":snapshot(0),"Observe stow shield":snapshot(2),
                "Final equipment":snapshot(0),"Observe proxy retirement":snapshot(2),"Final transfer":snapshot(0)}
        with contextlib.redirect_stdout(io.StringIO()):
            verify_models(data,"shield")
        for value in (None,0,1,3):
            data["Observe stow shield"]=snapshot(value)
            with self.assertRaises(ValueError):
                verify_models(data,"shield")

    def test_morphbench_export(self):
        left = dict(id="waist.left", anchor="Pelvis", position=[-12.5,14,0], rotation=[0,0,90],
                    regionCenter=[2,0,0], radius=8)
        right = dict(id="waist.right", anchor="Pelvis", position=[13,14,0], radius=8)
        cfg = dict(slots=[left,right])
        # Simulate a quarter turn and scale of two in world space.
        a = dict(id=left["id"], provider="vrif.player", radius=16, center=[100,200,500])
        b = dict(id=right["id"], provider="vrif.player", radius=16, center=[104,251,500])
        row = dict(slots=[a,b])
        self.assertAlmostEqual(editor_geometry(cfg,row), (25.5**2+2**2)**.5)
        for change in (dict(rotation=[0,0,0]),dict(radius=7),dict(anchor="Spine"),dict(regionCenter=[0,0,0])):
            with self.assertRaises(ValueError):
                editor_geometry(dict(slots=[dict(left,**change),right]),row)

    def test_complete(self):
        for cycle in (True,False):
            for hand in ("left","right"):
                vrif,provider=streams(cycle,hand)
                with contextlib.redirect_stdout(io.StringIO()):
                    independent_potion(vrif,hand,provider.__getitem__)

    def test_conflicting_snapshots(self):
        for field,value in (("count",1),("complete",False),("coherent",False),("overflow",1),
                            ("invalidEvents",1),("inventoryStatus","ambiguous_count")):
            with self.subTest(field=field):
                vrif,provider=streams(True,"left")
                provider["Independent Observe draw potion"]["result"]["higgs"][field]=value
                with self.assertRaises(ValueError):
                    independent_potion(vrif,"left",provider.__getitem__)

    def test_wrong_event(self):
        for field,value in (("refFormId",2),("handle",101),("baseFormId",1),("physicalHand","right"),
                            ("kind","grabbed"),("lifecycleEpoch",1),("identityKnown",False),("seq",0)):
            with self.subTest(field=field):
                vrif,provider=streams(True,"left")
                provider["Independent Observe equipped potion"]["result"]["higgs"]["events"][-1][field]=value
                with self.assertRaises(ValueError):
                    independent_potion(vrif,"left",provider.__getitem__)

    def test_wrong_slot_owner(self):
        data=dict(pouchFlags=0,leftHanded=False,slots=[dict(provider="vrif.player",id=k,available=True)
                  for k in ("chest.left","chest.right","waist.left","waist.right")])
        check_layout(data)
        data["slots"][2]["provider"]="other"
        with self.assertRaises(ValueError):
            check_layout(data)

    def test_bad_packets(self):
        v=sample("vrif.player-slots")
        with self.assertRaises(ValueError):
            build(v,"potion",False,0xA000804,False)
        with self.assertRaises(ValueError):
            build(v,"potion",False,0xA000803,False,sample("foreign"))


if __name__=="__main__":
    unittest.main()
