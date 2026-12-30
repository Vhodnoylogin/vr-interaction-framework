"""Offline negative controls for the gameplay interval and each reported counter."""
from pathlib import Path
import contextlib
import copy
import io
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_scene import verify_readings


def example():
    first = dict(vrifEpoch=2, vrifFrame=100, vrifGeneration=3, eventSequence=0,
                 process={"pid":20,"createdFileTime100ns":15}, actor={"form":20, "runtimeHandle":4},
                 lifecycleEpoch=1, eventsComplete=True,
                 hands={k:dict(device=i, position=[x,0,0], grip=False, holding=False, poseValid=True)
                        for k, i, x in (("left",2,-40), ("right",3,40))})
    last = copy.deepcopy(first)
    last["vrifFrame"] = 220
    report = dict(process=first["process"].copy(), actor=first["actor"].copy(),
                  lifecycleEpoch=1, ok=True, readOnly=True, provider="vrif_regions",
                  scope=dict(world=2, generation=3, devices=[2,3]),
                  frames=dict(baseline=111, idle=156, resume=157, lastLive=166, stopped=189),
                  expiry=dict(oneIdleSeconds=.5, allIdleSeconds=.25, oldRevision=3, newRevision=4),
                  finished=True, passed=True, failure="", released=True,
                  initialReady=64, remainingReady=56, idleStale=8, freshInside=8, allStale=64)
    previous = copy.deepcopy(report)
    previous.update(finished=False, passed=False, released=False)
    raw = dict(count=2, complete=True, samples=[{"result":previous}, {"result":report}],
               convergence=dict(status="matched", matchedAtSample=2))
    return raw, {"Initial player":first, "Player after region test":last}


class RegionEvidence(unittest.TestCase):
    def test_accepted(self):
        with contextlib.redirect_stdout(io.StringIO()):
            verify_readings(*example())

    def test_counters_and_scope(self):
        for path, value in (("initialReady",63), ("remainingReady",55), ("idleStale",0),
                            ("freshInside",0), ("allStale",56), ("released",False),
                            ("finished",1), ("passed",False), ("failure","scope"), ("readOnly",False),
                            ("scope.devices",[3,2]), ("scope.devices",[2,2]), ("scope.generation",2),
                            ("scope.world",1), ("process.createdFileTime100ns",12),
                            ("frames.baseline",100), ("frames.idle",155), ("frames.stopped",221),
                            ("frames.resume",156), ("expiry.oneIdleSeconds",.15),
                            ("expiry.allIdleSeconds",.19), ("expiry.newRevision",3)):
            with self.subTest(path=path):
                raw, players = example()
                target = raw["samples"][-1]["result"]
                keys = path.split(".")
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
                with self.assertRaises(ValueError):
                    verify_readings(raw, players)

    def test_interrupted_poll(self):
        raw, players = example()
        raw["samples"][0]["result"]["lifecycleEpoch"] = 9
        with self.assertRaises(ValueError):
            verify_readings(raw, players)

    def test_wrong_pose(self):
        for key, value in (("holding",True),("grip",True),("poseValid",False),("position",[-35,0,0])):
            raw, players = example()
            players["Player after region test"]["hands"]["right"][key] = value
            with self.assertRaises(ValueError):
                verify_readings(raw, players)


if __name__ == "__main__":
    unittest.main()
