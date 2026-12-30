"""Offline controls for the two independent observation streams. No game or host."""
import contextlib
from copy import deepcopy
import hashlib
import io
import struct
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from make_scenario import build, expect_suite
from verify_run import verify_receipts, paired_stows, paired_overlap, potion_receipt, stock_intersection, nearby_capture
from verify_run import independent_potion, check_layout, editor_geometry, verify_models, pair_stock, restored_sample, verify_release
from verify_run import skse_records, check_saved_slots, verify_checkpoint
from verify_run import verify_settings, verify_native_slots, draw_intervals, verify_registrations, verify_pelvis, verify_belt_motion, verify_managed, verify_draw_gestures
from verify_run import verify_input, check_contact, verify_window_frame, mixed_potion
from verify_run import mounted_gear, retired_gear, loose_potion, wrong_effect, verify_loadout, bag_recipe
from verify_run import cold_pair, cancelled, presented_hands, bag_motion, verify_suite, NEXUS_DLLS, combined_stock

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
    def test_receipt_must_match_the_measured_bottle(self):
        for hand,captured,side in (("right",False,2),("left",True,1),("right",True,2)):
            obj=dict(baseFormId=BASE,refFormId=0xFF000806,handle=315)
            r=dict(sequence=5,physicalHand=side,base=BASE,reference=obj["refFormId"],handle=obj["handle"],
                   action=8 if captured else 2,outcome=2,heldBy=side if captured else 0,reason=0)
            row=dict(eventSequence=5,receipts={hand:r})
            potion_receipt(row,hand,obj,captured)
            for field in r:
                bad=deepcopy(row)
                bad["receipts"][hand][field]+=1
                with self.subTest(hand=hand,captured=captured,field=field):
                    self.assertRaises(ValueError,potion_receipt,bad,hand,obj,captured)

    def test_both_hands_and_operation_receipts(self):
        left=dict(physicalHand=1,base=22,instance=1,handle=41,reference=61,sequence=3,operation=3,
                  generation=1,epoch=1,action=4,outcome=4,heldBy=0,reason=0)
        right=dict(left,physicalHand=2,instance=2,sequence=4,operation=4,handle=0,reference=0,
                   base=10,action=3,outcome=2)
        caught=dict(left,sequence=5,action=8,outcome=2,heldBy=1)
        def frame(first,latest):
            return dict(receiptsCoherent=True,vrifGeneration=1,eventSequence=latest["sequence"],
                        receipts=dict(left=first,right=right),lastAction=dict(base=latest["base"],action=latest["action"]))
        data=dict(wait=frame(left,right),done=frame(caught,caught))
        verify_receipts(data)
        for field,value in (("handle",42),("physicalHand",2),("heldBy",2),("operation",5),("sequence",4)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_receipts(dict(data,done=frame(dict(caught,**{field:value}),caught)))
        with self.assertRaises(ValueError):
            verify_receipts(dict(data,done=dict(data["done"],receiptsCoherent=False)))
        with self.assertRaises(ValueError):
            verify_receipts(dict(data,done=dict(data["done"],lastAction=dict(action=4))))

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

    def test_driver_timing_pairs_only_adjacent_gestures(self):
        def phase(name):
            return dict(kind="phase",name="scenario: "+name)
        def frame(t):
            return dict(kind="driver",at=t)
        trace = [phase("Grip shield"),frame(1),frame(1.25),phase("Draw shield"),
                 dict(kind="status"),frame(1.75),frame(2),phase("Release shield"),frame(3),
                 phase("Grip sword"),frame(4),phase("Draw greatsword"),frame(5),
                 phase("Grip potion"),frame(6),phase("Stop"),phase("Draw potion"),frame(7),
                 phase("Grip bottle"),frame(8),phase("Draw bottle"),frame(8.125),
                 phase("Grip interrupted"),frame(9)]
        self.assertEqual(list(draw_intervals(trace)),[("shield",.5),("bottle",.125)])

    def test_long_grip_during_draw(self):
        common=dict(vrifGeneration=1,vrifEpoch=1,lifecycleEpoch=1,process={"pid":1})
        before=dict(common,eventSequence=1,vrifFrame=2,lastAction={"action":3})
        drawn=dict(common,eventSequence=2,vrifFrame=3,lastAction={"action":4})
        released=dict(common,eventSequence=2,vrifFrame=4,lastAction={"action":4})
        data={"Observe overlap sword":before,"Observe draw sword":drawn,"Observe equipped sword":released}
        verify_draw_gestures(data)
        for gesture in (5,6,7):
            drawn["lastAction"]["action"]=gesture
            self.assertRaisesRegex(ValueError,"instead of withdrawal",verify_draw_gestures,data)
        drawn["lastAction"]["action"]=4
        released["lastAction"]["action"]=6
        self.assertRaisesRegex(ValueError,"instead of withdrawal",verify_draw_gestures,data)

    def test_direct_grip_preserves_contact(self):
        vrif=sample("vrif.player-slots")
        higgs=sample("autotest.higgs")
        cases=[("loadout",4,{}),
               ("greatsword",4,dict(offhand=True,relay=True,pair=True)),
               ("combined",6,dict(independent=higgs,bag_form=0xA000803)),
               ("potion",3,dict(independent=higgs,bag_form=0xA000803,mixed=True,mismatch=True)),
               ("potion",3,dict(independent=higgs,bag_form=0xA000803,mixed=True,offhand=True,front_bag=True)),
               ("loose",2,dict(independent=higgs))]
        for kind,count,extra in cases:
            with self.subTest(kind=kind,offhand=extra.get("offhand",False)):
                options=dict(offhand=False,bag_form=None,cycle=True)
                options.update(extra)
                standard=build(vrif,kind,**options)
                direct=build(vrif,kind,direct_grip=True,**options)
                self.check_grip_changes(standard,direct,count)
        self.assertRaises(ValueError,build,vrif,"cancel",False,None,False,direct_grip=True)

    def check_grip_changes(self,standard,direct,count):
        import math
        grips=0
        for i,(a,b) in enumerate(zip(standard["steps"],direct["steps"],strict=True)):
            if a==b:
                continue
            grips+=1
            self.assertTrue(a["name"].startswith("Grip "))
            self.assertEqual(a["name"],b["name"])
            self.assertEqual((b["tool"],b["args"]["action"]),("driver","publish"))
            frame=b["args"]["frame"]
            req=a["args"]["request"]
            hand=req["hand"]
            other="right" if hand=="left" else "left"
            for key,field in ((hand,"trackingPosition"),(other,"otherHandPosition"),("hmd","referenceHeadPosition")):
                pose=frame[key]
                expected=req[field]["xyz"]
                self.assertEqual(pose["matrix"][3::4],list(expected))
                self.assertEqual(pose["controller"]["pressed"],4 if key==hand else 0)
                self.assertEqual(pose["controller"]["touched"],0)
                self.assertTrue(all(math.isfinite(x) for x in pose["matrix"]))
            contact=i-1
            if direct["steps"][contact]["args"].get("extension")=="autotest.higgs":
                self.assertEqual(direct["steps"][contact]["tool"],"test-extension")
                contact-=1
            previous=direct["steps"][contact]
            self.assertEqual(previous["args"]["extension"],"vrif.player-slots")
            self.assertIn("result.contact."+hand,[x["path"] for x in previous["assert"]])
            approach=direct["steps"][contact-1]["args"]["request"]
            self.assertEqual(approach["grip"],"open")
            for field in ("hand","trackingPosition","trackingOrientation","otherHandPosition","referenceHeadPosition"):
                self.assertEqual(approach[field],req[field])
            following=direct["steps"][i+1]
            self.assertEqual(following["tool"],"platform")
            self.assertEqual(following["args"]["request"]["grip"],"closed")
            self.assertEqual(following["args"]["request"]["hand"],hand)
        self.assertEqual(grips,count)

    def test_close_controllers(self):
        args=sample("vrif.player-slots"),"potion",False,0x9000803,False,sample("autotest.higgs")
        case=build(*args,direct_grip=True,close_hands=True)
        steps={s["name"]:s for s in case["steps"]}
        self.assertIn("Independent Observe draw potion",steps)
        self.assertIn("Right armed for draw",steps)
        self.assertNotIn("Confirm withdrawal",steps)
        for name,buttons in (("Grip potion",[0,4]),("Draw potion",[4,4]),("Release potion",[0,0])):
            frame=steps[name]["args"]["frame"]
            self.assertEqual([frame[k]["controller"]["pressed"] for k in ("left","right")],buttons)
        self.assertEqual(steps["Read left HIGGS potion"]["args"]["args"],[True])
        self.assertRaises(ValueError,build,*args,close_hands=True)
        self.assertRaises(ValueError,build,*args,close_hands=True,direct_grip=True,mixed=True)

    def test_catcher_can_differ_from_requester(self):
        obj=dict(baseFormId=BASE,refFormId=0xff000871,handle=1112344)
        r=dict(sequence=3,operation=2,physicalHand=2,base=BASE,reference=obj["refFormId"],handle=obj["handle"],
               frame=10,action=8,outcome=6,heldBy=1,reason=3)
        def frame(index,left,right,holder=None):
            return dict(vrifFrame=index,process=1,vrifGeneration=1,vrifEpoch=1,lifecycleEpoch=1,
                        contact=dict(right="bodypouches2/potion-bag"),eventSequence=1 if index==9 else 3,
                        receipts=dict(right=deepcopy(r)),
                        hands={k:dict(holding=holder==k,grip=down,poseValid=True)
                               for k,down in (("left",left),("right",right))})
        start=frame(9,False,True)
        end=frame(15,False,False)
        draw=frame(12,True,True,"left")
        self.assertEqual(nearby_capture(start,draw,end),"left")
        potion_receipt(draw,"right",obj,True,True)
        for change in (dict(heldBy=2),dict(reason=0),dict(outcome=5),dict(physicalHand=1)):
            bad=deepcopy(draw)
            bad["receipts"]["right"].update(change)
            self.assertRaises(ValueError,potion_receipt,bad,"right",obj,True,True)
        self.assertRaises(ValueError,nearby_capture,start,frame(12,True,True),end)
        self.assertRaises(ValueError,nearby_capture,start,draw,dict(end,eventSequence=4))
        self.assertRaises(ValueError,nearby_capture,start,draw,frame(15,False,False,"left"))

    def test_paired_scenario(self):
        case=build(sample("vrif.player-slots"),"paired",False,0x9000803,False,
                   sample("autotest.higgs"),direct_grip=True)
        rows={s["name"]:s for s in case["steps"]}
        self.assertEqual(len(rows),len(case["steps"]))
        for name,button in (("Both grips down",4),("Both grips up",0)):
            frame=rows[name]["args"]["frame"]
            self.assertEqual([frame[hand]["controller"]["pressed"] for hand in ("left","right")],[button,button])
        for name in ("Two zones with sword","Observe in zone potion"):
            self.assertIn(dict(path="result.contact.right",equals="multiple"),rows[name]["assert"])
        with self.assertRaises(ValueError):
            expect_suite(case,"core","paired",False)

    def test_narrow_stock_intersection(self):
        case=build(sample("vrif.player-slots"),"overlap",False,0x9000803,False,
                   sample("autotest.higgs"),direct_grip=True)
        rows={s["name"]:s for s in case["steps"]}
        self.assertNotIn("Move belt to hip",rows)
        self.assertNotIn("Two stows",rows)
        for name in ("Two zones with sword","Observe in zone potion"):
            self.assertIn(dict(path="result.contact.right",equals="multiple"),rows[name]["assert"])
        self.assertRaises(ValueError,expect_suite,case,"core","overlap",False)
        row=dict(pelvis=dict(name="NPC Pelvis [Pelv]",position=[0,0,0],scale=1,matrix=[1,0,0,0,1,0,0,0,1]),
                 slots=[dict(provider="vrif.player",id="waist.left",center=[-13,14,0],radius=8),
                        dict(provider="vrif.player",id="waist.right",center=[13,14,0],radius=8),
                        dict(provider="bodypouches2",id="potion-bag",center=[18,0,-4],radius=9)],
                 hands=dict(right=dict(poseValid=True,position=[15.5,7,-2])))
        self.assertEqual(stock_intersection(row),[7.6974,7.6974])
        for target in [1,2]:
            for update in [dict(center=[15,7,-2]),dict(radius=10)]:
                changed=deepcopy(row)
                changed["slots"][target].update(update)
                self.assertRaises(ValueError,stock_intersection,changed)
        row["hands"]["right"]["position"]=[18,0,-4]
        self.assertRaises(ValueError,stock_intersection,row)

    def test_paired_verifier(self):
        def scene(frame):
            return dict(vrifGeneration=1,vrifEpoch=1,vrifFrame=frame,lifecycleEpoch=1,process=dict(pid=30),eventSequence=0,
                        slots=[dict(provider="vrif.player",id="waist."+hand,insideHands=i,assignment=0,instance=i)
                               for i,hand in enumerate(("left","right"),1)],
                        equipment=dict(left=0x12EB6,right=0x12EB7),hands=dict(left=dict(grip=False),right=dict(grip=False)))
        def action(frame,side,instance,kind,base):
            return dict(sequence=side,action=kind,base=base,instance=instance,frame=frame,physicalHand=side,
                        outcome=2,generation=1,epoch=1)
        pressed=scene(2)
        pressed["hands"]=dict(left=dict(grip=True),right=dict(grip=True))
        stored=scene(6)
        stored.update(receipts={},equipment=dict(left=0,right=0))
        for i,hand in enumerate(("left","right"),1):
            base=pressed["equipment"][hand]
            stored["receipts"][hand]=action(3,i,i,3,base)
            stored["slots"][i-1]["assignment"]=base
        data={"Two belt contacts":scene(1),"Both pressed":pressed,"Two stows":stored}
        paired_stows(data)
        stored["receipts"]["right"]["frame"]=4
        with self.assertRaises(ValueError):
            paired_stows(data)
        labels=("Right belt at hip","Two zones with sword","Sword on belt","Observe in zone potion","Observe after release potion")
        d={key:scene(i) for i,key in enumerate(labels,10)}
        moved,armed,stowed,held,deposited=d.values()
        moved.update(lastAction=action(10,2,2,6,0))
        for row in list(d.values())[1:]:
            row.update(contact=dict(right="multiple"))
            row["slots"].append(dict(provider="bodypouches2",id="potion-bag",insideHands=2,instance=3))
            row["slots"][1]["assignment"]=0x12EB7
        stowed.update(lastAction=action(12,2,2,3,0x12EB7),pouchFlags=1,equipment=dict(right=0))
        deposited.update(lastAction=action(14,2,3,2,0x3EADD),pouchFlags=3)
        paired_overlap(d)
        held["slots"][1]["insideHands"]=0
        with self.assertRaises(ValueError):
            paired_overlap(d)

    def test_combined_scenario(self):
        vrif=sample("vrif.player-slots")
        observer=sample("autotest.higgs")
        case=build(vrif,"combined",False,0xA000803,True,observer)
        names=[q["name"] for q in case["steps"]]
        self.assertEqual(len(set(names)),len(names))
        ordered=["Worn bag and slot","Stow greatsword","Stow shield","Independent Observe after release potion",
                 "Equipped Reverse","Save disposable state","Equipped Standard","Load disposable state",
                 "Independent Observe restored state","Restored loadout","Stow reloaded shield",
                 "Stow reloaded greatsword","Independent Observe draw potion","Confirm withdrawal",
                 "Confirm filter reset","Confirm inactive bag"]
        self.assertEqual([k for k in names if k in ordered],ordered)
        contacts={q["name"]:item["equals"] for q in case["steps"] for item in q.get("assert",[])
                  if ".contact." in item["path"]}
        self.assertEqual(contacts["Observe in zone potion"],"bodypouches2/potion-bag")
        self.assertEqual(contacts["Observe overlap main shield"],"vrif.player/waist.left")
        self.assertEqual(contacts["Contact reloaded greatsword"],"vrif.player/waist.right")
        self.assertEqual(contacts["Observe overlap potion"],"bodypouches2/potion-bag")
        for form,cycle,higgs in ((None,True,observer),(0xA000803,False,observer),(0xA000803,True,None)):
            self.assertRaises(ValueError,build,vrif,"combined",False,form,cycle,higgs)

    def test_combined_stock(self):
        bag,shield,blade=0xA000803,0x12EB6,0x1359D
        data={"Initial player":{"pouchForm":bag}}
        names=("Observe after release potion","Equipped Reverse","Equipped Standard","Restored loadout",
               "Stow reloaded shield","Stow reloaded greatsword","Observe overlap potion",
               "Confirm withdrawal","Confirm filter reset","Confirm inactive bag")
        for i,key in enumerate(names):
            epoch=1+int(i>=3)
            data[key]=dict(eitherHand=True,pouchForm=bag,pouchWorn=i<9,pouchFlags=3 if i<8 else 1,
                           slots=[dict(provider="vrif.player",id="waist."+side,instance=n,assignment=form)
                                  for n,side,form in ((11,"left",shield),(12,"right",blade))],
                           counts={str(bag):1,str(shield):1,str(blade):1,str(0x3EADD):int(i<7)},
                           equipment={"left":0,"right":0},privateCount=0,process={"pid":12},
                           vrifEpoch=epoch,vrifGeneration=epoch,lifecycleEpoch=epoch,vrifFrame=i+20)
        for key,hand,base,instance in ((names[4],2,shield,11),(names[5],1,blade,12)):
            data[key]["lastAction"]=dict(action=3,outcome=2,physicalHand=hand,base=base,instance=instance,
                                        epoch=2,generation=2,frame=22)
        with contextlib.redirect_stdout(io.StringIO()):
            combined_stock(data)
        for i,field,value in ((6,"pouchWorn",False),(2,"eitherHand",False),(3,"pouchForm",bag+1),
                              (3,"pouchFlags",1),(8,"privateCount",1),(9,"pouchWorn",True),(7,"vrifFrame",18)):
            bad=deepcopy(data)
            bad[names[i]][field]=value
            self.assertRaises(ValueError,combined_stock,bad)
        for form in (bag,shield,blade,0x3EADD):
            bad=deepcopy(data)
            bad["Equipped Standard"]["counts"][str(form)]=0
            self.assertRaises(ValueError,combined_stock,bad)
        bad=deepcopy(data)
        bad["Confirm withdrawal"]["slots"][0]["assignment"]=0
        self.assertRaises(ValueError,combined_stock,bad)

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

    def test_transient_native_grip(self):
        names=["Initial player","Before outside press","During outside press","Before outside release",
               "Early outside release","After outside press","After outside settle"]
        rows={key:dict(process=1,vrifEpoch=1,vrifGeneration=1,lifecycleEpoch=1,vrifFrame=i+20,
                       eventSequence=7,actorZ=4506,sneaking=i==3,slots=[dict(insideHands=0)],
                       hands=dict(left=dict(grip=i in (2,3)))) for i,key in enumerate(names)}
        verify_input(rows,True)
        for key,value in (("hands",dict(left=dict(grip=False))),("sneaking",False),("eventSequence",8),
                          ("slots",[dict(insideHands=1)])):
            bad=deepcopy(rows)
            bad[names[3]][key]=value
            with self.assertRaises(ValueError):
                verify_input(bad,True)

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

    def test_suite_preflight(self):
        for suite,full in (("core",False),("full",True)):
            fixture=build(sample("vrif.player-slots"),"sword",False,None,False)
            expect_suite(fixture,suite)
            first=next(row for row in fixture["steps"] if row["name"]=="Initial player")
            checks={item["path"]:item["equals"] for item in first["assert"]}
            self.assertEqual(checks["result.slotCount"],4+full)
            self.assertEqual(checks["result.pouchFlags"],int(full))
            self.assertIs(checks["result.eitherHand"],full)
            self.assertEqual(checks["result.availableSlots"],4)
        self.assertRaises(ValueError,expect_suite,fixture,"other")

    def test_reject_incompatible_suite_before_launch(self):
        for case in ("cancel","loose"):
            self.assertRaisesRegex(ValueError,"standalone",expect_suite,{},"full",case)
        for case in ("potion","holder","combined","loadout","greatsword","battleaxe","hammer","shield"):
            self.assertRaisesRegex(ValueError,"companion",expect_suite,{},"core",case)
        shield=build(sample("vrif.player-slots"),"shield",True,None,False)
        expect_suite(shield,"core","shield",True)

    def test_queue_receipt(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root=Path(tmp).resolve()
            receipt=root/"managed.json"
            result=dict(id=root.name,admissionId="same",result="failed",restored=True,restoreErrors=[],
                        saveCustody={"status":"unchanged"})
            (root/"result.json").write_text(json.dumps(result))
            summary=dict(run=str(root),admissionId="same",result="failed",restored=True,launchNoticeClosed=True)
            receipt.write_text(json.dumps(summary))
            verify_managed(root,receipt)
            for changed in ({"launchNoticeClosed":False},{"restored":False},{"result":"passed"},
                            {"run":str(root.parent)},{"admissionId":"other"}):
                receipt.write_text(json.dumps({**summary,**changed}))
                self.assertRaises(ValueError,verify_managed,root,receipt)
            receipt.write_text(json.dumps(summary))
            for changed in ({"restoreErrors":["error"]},{"saveCustody":{"status":"pending"}}):
                (root/"result.json").write_text(json.dumps({**result,**changed}))
                self.assertRaises(ValueError,verify_managed,root,receipt)

    def test_consumer_registrations_survive_reload(self):
        off=dict(eitherHand=True,slotCount=5,pouchFlags=1,pouchForm=0x0A000803,pouchWorn=False,
                 slots=[dict(provider="bodypouches2",id="potion-bag",available=False)])
        on=deepcopy(off)
        on.update(pouchWorn=True,pouchFlags=3)
        on["slots"][0]["available"]=True
        snapshots={"Initial player":off,"Observe restored state":on,"Confirm inactive bag":off}
        with contextlib.redirect_stdout(io.StringIO()):
            verify_registrations(snapshots,"full")
        for change in (dict(pouchFlags=0),dict(slotCount=4),dict(eitherHand=False),dict(pouchForm=0xB000803),
                       dict(pouchWorn=False)):
            bad=deepcopy(snapshots)
            bad["Observe restored state"].update(change)
            self.assertRaises(ValueError,verify_registrations,bad,"full")
        core=dict(eitherHand=False,slotCount=4,pouchFlags=0,pouchForm=0,pouchWorn=False)
        with contextlib.redirect_stdout(io.StringIO()):
            verify_registrations({"Initial player":core},"core")
        self.assertRaises(ValueError,verify_registrations,{"Initial player":core,"Equipped":on},"core")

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

    def test_skse_record_boundaries(self):
        # Synthetic headers with one unrelated owner and a single BSPL binding.
        binding=struct.pack("<64sI",b"waist.right",0x12EB7)
        chunk=b"BSPL"+struct.pack("<II",1,68)+binding
        owner=b"BSLS"+struct.pack("<II",1,len(chunk))+chunk
        prefix=struct.pack("<4s4I",b"SKSE",1,0x020000C0,0x010400F1,2)
        raw=prefix+struct.pack("<3I",0,0,0)+owner
        self.assertEqual(skse_records(raw),{(0x534C5342,0x4C505342):(1,binding)})
        for length in range(len(raw)):
            self.assertRaises(ValueError,skse_records,raw[:length])
        for bad in (b"x"+raw[1:],raw+b"x",prefix+owner+owner,raw.replace(b"BSPL\x01\0\0\0D",b"BSPL\x01\0\0\0E"),
                    raw[:-len(owner)]+b"BSLS"+struct.pack("<II",2,2*len(chunk))+2*chunk):
            self.assertRaises(ValueError,skse_records,bad)

    def test_disposable_checkpoint_pair(self):
        data={"Equipped Reverse":dict(equipment=dict(left=0xA000801,right=0xA000800),
                                      sourceEquipment=dict(left=0x1359D,right=0x12EB6))}
        def plugin(owner,kind,content):
            chunk=struct.pack("<III",kind,1,len(content))+content
            return struct.pack("<III",owner,1,len(chunk))+chunk
        head=struct.pack("<4s4I",b"SKSE",1,0x020000C0,0x010400F1,2)
        belt=struct.pack("<64sI64sI",b"waist.left",0x12EB6,b"waist.right",0x1359D)
        gear=struct.pack("<4I",0x12EB6,0x1359D,0,0)
        fixture=head+plugin(0x534C5342,0x4C505342,belt)+plugin(0x444E4845,0x58485045,gear)
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            run=Path(tmp)/"20260101-120100-abcdef"
            saves=run/"test-profile"/"saves"
            saves.mkdir(parents=True)
            stem=saves/"Autotest_20260101_120100_abcdef_slot_checkpoint"
            stem.with_suffix(".ess").write_bytes(b"test")
            (saves/"other.skse").write_bytes(fixture)
            self.assertRaisesRegex(ValueError,"missing disposable",verify_checkpoint,run,data,"loadout")
            stem.with_suffix(".skse").write_bytes(fixture)
            verify_checkpoint(run,data,"loadout")
            stem.with_suffix(".ess").write_bytes(b"")
            self.assertRaisesRegex(ValueError,"missing disposable",verify_checkpoint,run,data,"loadout")

    def test_saved_editor_position(self):
        head=struct.pack("<4sIII",b"BSCI",1,400,1)
        entry=struct.pack("<II64s64s64s64s64s3f60x",400,1,b"vrif.player",b"wearer",b"waist.right",
                          b"vrif.player",b"waist.right",22,19,6)
        saved={(0x534C5342,0x49435342):(1,head+entry),
               (0x534C5342,0x4C505342):(1,struct.pack("<64sI",b"waist.right",0x12EB7))}
        settings=dict(slots=[dict(id="waist.right",position=[13,14,0],rotation=[0,0,90],regionCenter=[2,0,0])])
        bone=dict(name="NPC Pelvis [Pelv]",position=[10,15,0],matrix=[1,0,0,0,1,0,0,0,1],scale=1)
        row=dict(pelvis=bone,slots=[dict(provider="vrif.player",id="waist.left",center=[-3,29,0]),
                     dict(provider="vrif.player",id="waist.right",center=[32,36,6],assignment=0x12EB7)])
        data={"After move":row,"Inside moved slot":deepcopy(row)}
        with contextlib.redirect_stdout(io.StringIO()):
            check_saved_slots(saved,data,"move",settings)
            data["Inside moved slot"]["slots"][1]["center"][1]-=2
            self.assertRaisesRegex(ValueError,"placement",check_saved_slots,saved,data,"move",settings)
        for bad in (head+entry[:-1],head+entry.replace(b"wearer",b"pocket"),head+entry*2):
            altered=dict(saved)
            altered[0x534C5342,0x49435342]=(1,bad)
            self.assertRaisesRegex(ValueError,"identity",check_saved_slots,altered,data,"move",settings)

    def test_saved_companions(self):
        belt=struct.pack("<64sI64sI",b"waist.right",0x1359D,b"waist.left",0x12EB6)
        ids=struct.pack("<4I",0,0x1359D,0x12EB6,0)
        effect=struct.pack("<7I10s",1,1,0,0,1,0x3EB15,10,b"Skyrim.esm")
        records={(0x534C5342,0x4C505342):(1,belt),(0x444E4845,0x58485045):(1,ids),
                 (0x42504348,0x42503241):(1,effect)}
        data={"Equipped Reverse":dict(equipment=dict(left=0xB000801,right=0xB000802),
                                      sourceEquipment=dict(left=0x1359D,right=0x12EB6))}
        with contextlib.redirect_stdout(io.StringIO()):
            check_saved_slots(records,data,"combined")
        for key,(_,payload) in records.items():
            for v,bad in ((1,payload+b"x"),(2,payload),(1,payload[::-1])):
                changed=dict(records)
                changed[key]=(v,bad)
                self.assertRaises(ValueError,check_saved_slots,changed,data,"combined")
        wrong=dict(records)
        wrong[0x42504348,0x42503241]=(1,struct.pack("<7I10s",1,1,0,0,1,0x3EB17,10,b"Skyrim.esm"))
        self.assertRaisesRegex(ValueError,"effect",check_saved_slots,wrong,data,"combined")
        data["Equipped Reverse"]["equipment"]["right"]=0xB000800
        self.assertRaisesRegex(ValueError,"originals",check_saved_slots,records,data,"combined")

    def test_preserved_slot_definitions(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root=Path(tmp)
            logs=root/"evidence"
            logs.mkdir()
            files=[]
            manifest=[]
            for i,path in enumerate(("vrikslots.ini","BodySlots/player-slots.json",
                                     "BodySlots/player-controls.json","bodypouches/bodypouches2.json")):
                name=f"output-{i:03}-"+Path(path).name
                blob=b"test"+bytes([i])
                digest=hashlib.sha256(blob).hexdigest()
                files.append(dict(path="SKSE/Plugins/"+path,real="MO2/"+path,status="verified",sha256=digest))
                manifest.append(dict(source="mo2/"+path,kind="declared-output",name=name,sha256=digest))
                (logs/name).write_bytes(blob)
            (root/"steps.jsonl").write_text(json.dumps(dict(kind="skse-predispatch-vfs-verified",
                observation=dict(files=files))),encoding="utf-8")
            def records(rows):
                (logs/"manifest.json").write_text(json.dumps(rows),encoding="utf-8")
            records(manifest)
            full=dict(pouchFlags=1)
            verify_native_slots(root)
            verify_settings(root,full)
            for item in manifest:
                verify,args=(verify_native_slots,()) if item==manifest[0] else (verify_settings,(full,))
                output=logs/item["name"]
                old=output.read_bytes()
                output.write_bytes(b"changed")
                self.assertRaisesRegex(ValueError,"settings changed",verify,root,*args)
                output.write_bytes(old)
                records(manifest+[item])
                self.assertRaisesRegex(ValueError,"duplicate",verify,root,*args)
                records(manifest)
            records(manifest[:-1])
            verify_settings(root,dict(pouchFlags=0))
            self.assertRaisesRegex(ValueError,"missing",verify_settings,root,full)

    def test_release_vfs(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            package = root/"VRIF-Player-Slots-1.zip"
            files = {"SKSE/Plugins/BodySlots.dll":b"fixture","SKSE/Plugins/BodySlots/player-slots.json":b"default",
                     "SKSE/Plugins/BodySlots/player-controls.json":b"control-map"}
            with zipfile.ZipFile(package,"x") as archive:
                for path,payload in files.items():
                    archive.writestr(path,payload)
                archive.writestr("docs/VRIF-Player-Slots/examples/player-controls.json",b"preset")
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
            with self.assertRaises(ValueError):
                verify_release(root,root,initial,controls_example=True)
            rows[2]["sha256"]=digest(b"preset")
            evidence()
            verify_release(root,root,initial,controls_example=True)
            with self.assertRaises(ValueError):
                verify_release(root,root,initial)
            rows[2]["sha256"]=digest(b"control-map")
            evidence()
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
            rows[2]["sha256"]=digest(b"changed controls")
            evidence()
            with self.assertRaises(ValueError):
                verify_release(root,root,initial,editor)
            rows[2]["sha256"]=digest(b"control-map")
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

    def test_equipped_readiness_keeps_one_input_and_strict_contact(self):
        steps=build(sample("vrif.player-slots"),"move",False,None,True,assigned=True)["steps"]
        self.assertEqual(sum(r["name"]=="Ready sword" for r in steps),1)
        self.assertEqual(sum(r["name"]=="Equip at belt" for r in steps),1)
        self.assertFalse(any(r.get("poll") and r["tool"]!="test-extension" for r in steps))
        snapshot,=[r for r in steps if r["name"]=="Equipped before moving"]
        self.assertTrue(snapshot["poll"])
        self.assertEqual(snapshot["args"]["operation"],"sample")
        self.assertEqual(snapshot["args"]["subjectSampling"],
                         dict(samples=6,intervalSeconds=.2,identityPaths={"actor.form":"targetFormId"}))
        rules={r["path"]:r["equals"] for r in snapshot["assert"] if "equals" in r}
        self.assertEqual(rules["result.serviceStatus"],0)
        self.assertIs(rules["result.sameFrame"],True)
        self.assertEqual(rules["result.contact.right"],"vrif.player/waist.right")
        self.assertEqual(rules["result.equipment.right"],0x12EB7)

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

    def test_reset_relative_to_bone(self):
        # A horizontal 90 degree rotation, scale and vertical displacement.
        # The old absolute comparison failed on the displaced pelvis.
        settings={"slots":[dict(id="waist."+side,position=[x,14,0],radius=8,anchor="NPC Pelvis [Pelv]")
                           for side,x in (("left",-13),("right",13))]}
        def frame(z,right=13):
            return dict(pelvis=dict(name="NPC Pelvis [Pelv]",position=[150,20,z],scale=2,
                                     matrix=[0,-1,0,1,0,0,0,0,1]),
                        slots=[dict(id="waist."+side,provider="vrif.player",center=[122,20+x*2,z],radius=16)
                               for side,x in (("left",-13),("right",right))])
        a,b,c,d=frame(100),frame(97,24),frame(95,24),frame(94)
        data=dict(zip(("Before move","After move","Inside moved slot","Inside original slot"),(a,b,c,d)))
        with contextlib.redirect_stdout(io.StringIO()):
            verify_belt_motion(a,c,d,settings)
            verify_pelvis(data,settings)
            rotated=deepcopy(data)
            reset=rotated["Inside original slot"]
            reset["pelvis"]["matrix"]=[1,0,0,0,1,0,0,0,1]
            for entry,x in zip(reset["slots"],(-13,13)):
                entry["center"]=[150+2*x,48,94]
            verify_belt_motion(a,c,reset,settings)
            verify_pelvis(rotated,settings)
            legacy=deepcopy(data)
            for row in legacy.values():
                del row["pelvis"]
            verify_belt_motion(legacy["Before move"],legacy["Inside moved slot"],legacy["Inside original slot"],settings)
        # Translating the entire actor cannot masquerade as moving one slot.
        self.assertRaises(ValueError,verify_belt_motion,a,frame(70),d,settings)
        self.assertRaises(ValueError,verify_belt_motion,a,c,frame(94,16),settings)
        self.assertRaises(ValueError,verify_belt_motion,a,c,frame(94,-39),settings)
        for change in ({"scale":0},{"scale":float("nan")},{"name":"wrong bone"},
                       {"matrix":[1,0,0,0,1,0,0,0,-1]},{"matrix":[0]*9},{"position":[0,0,0]}):
            bad=deepcopy(data)
            bad["Inside original slot"]["pelvis"].update(change)
            self.assertRaises(ValueError,verify_pelvis,bad,settings)
        bad=deepcopy(data)
        # A common unrequested offset keeps the spacing, but the absolute
        # calibration against the independent bone matrix must still fail.
        for row in bad["Inside original slot"]["slots"]:
            row["center"][0]+=3
        self.assertRaises(ValueError,verify_pelvis,bad,settings)
        bad=deepcopy(data)
        bad["Inside moved slot"]["slots"][1]["center"][1]+=3
        self.assertRaises(ValueError,verify_pelvis,bad,settings)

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
