"""Verify real game and test client evidence independently of the exit verdict."""
import argparse
import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "vrif-observer"))
sys.path.insert(0, str(HERE))
import verify_run as slots
from verify_run import load, require
from make_scene import EXPECTED


def verify_readings(raw, players):
    history = raw["samples"]
    require(raw["complete"] and raw["count"] == len(history) and 1 <= len(history) <= 12,
            "incomplete probe samples")
    convergence = raw["convergence"]
    require(convergence["status"] == "matched" and convergence["matchedAtSample"] == len(history),
            "no complete probe observation")
    r = history[-1]["result"]
    for sample in history:
        s = sample["result"]
        require(s["provider"] == "vrif_regions" and s["ok"] and s["readOnly"] and
                s["actor"]["form"] == 20 and s["process"] == r["process"] and
                s["actor"]["runtimeHandle"] == r["actor"]["runtimeHandle"] and
                s["lifecycleEpoch"] == r["lifecycleEpoch"], "different probe subject")
    for key, expected in EXPECTED.items():
        require(type(r[key]) is type(expected) and r[key] == expected, "unexpected " + key)
    require(r["failure"] == "", "probe failed")
    f, scope, expiry = r["frames"], r["scope"], r["expiry"]
    require(0 < f["baseline"] < f["idle"] < f["resume"] < f["lastLive"] < f["stopped"] and
            f["idle"] - f["baseline"] >= 45, "wrong order or too few frames")
    require(.15 < expiry["oneIdleSeconds"] < 10 and .2 <= expiry["allIdleSeconds"] < 10 and
            0 < expiry["oldRevision"] < expiry["newRevision"], "stale version remained readable")
    require(len(set(scope["devices"])) == 2 and min(scope["devices"]) > 0, "lost a device")
    for x in players.values():
        require(x["process"] == r["process"] and x["actor"]["runtimeHandle"] == r["actor"]["runtimeHandle"]
                and x["vrifEpoch"] == scope["world"] and x["vrifGeneration"] == scope["generation"]
                and [x["hands"][k]["device"] for k in ("left","right")] == scope["devices"]
                and x["eventSequence"] == 0 and x["eventsComplete"], "player action or wrong world")
    require(players["Player after region test"]["vrifFrame"] >= f["stopped"], "premature final snapshot")
    print("verified 64 ready, 56 ready + 8 stale, 8 fresh, all 64 stale, clients released", f, expiry)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "managed", "packages", "dll"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    run = args.run
    slots.verify_managed(run, args.managed)
    require(len(load(run/"scenario.json")["steps"]) == 5 and
            {p.name for p in run.glob("step-*.json")} == {f"step-{i:03}.json" for i in range(5)},
            "partial scenario")
    players = slots.samples(run)
    require(set(players) == {"Initial player", "Player after region test"}, "missing player samples")
    initial = players["Initial player"]
    slots.verify_suite(run, initial, "full")
    slots.verify_release(run, args.packages, initial)
    slots.verify_receipts(players)
    slots.verify_registrations(players, "full")
    slots.verify_settings(run, initial)
    slots.verify_native_slots(run)
    probe = slots.vfs_winner(run, "SKSE/Plugins/VRIFRegionProbe.dll")
    require(probe["sha256"] == hashlib.sha256(args.dll.read_bytes()).hexdigest(), "wrong probe")
    verify_readings(load(run/"step-003.json")["result"], players)
    slots.verify_exit(run)


if __name__ == "__main__":
    main()
