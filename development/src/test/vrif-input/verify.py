"""Validate a completed input scenario. Keep gameplay and shutdown conclusions separate."""
import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vrif-observer"))
import verify_run as vr
from verify_run import require


def accepted(row):
    history = row["samples"]
    summary = row["convergence"]
    require(row["complete"] and row["count"] == len(history) and 1 <= len(history) <= 12,
            "missing readiness evidence")
    require(summary["status"] == "matched" and summary["matchedAtSample"] == len(history),
            "sample did not converge")
    last = history[-1]["result"]
    for sample in history:
        data = sample["result"]
        require(data["ok"] and data["readOnly"] and data["actor"]["form"] == 20 and
                all(data[key] == last[key] for key in ("provider", "process", "lifecycleEpoch")),
                "subject changed during sampling")
    return last


def verify_trace(rows):
    """Use actual callback arguments, including event order and the position at dispatch."""
    first = rows[0]
    key = (first["slot"], first["generation"], first["epoch"])
    require(all(key), "missing VRIF identity")
    log = []
    for row in rows:
        require(row["registration"] == 0 and row["current"] and not row["overflow"] and
                not row["stockSequence"], "invalid registration, lost input or leaked storage command")
        require((row["slot"], row["generation"], row["epoch"]) == key, "zone identity changed")
        events = row["events"]
        require(events[:len(log)] == log and row["count"] == len(events), "rewritten event history")
        actions = [e["kind"] for e in events if e["action"]]
        require(len(actions) == row["actions"] and (actions or [0])[-1] == row["last"],
                "missing or duplicated callback")
        require(all(e["frame"] <= row["frame"] for e in events), "future event")
        log = events

    # Press, Release, Tap, Hold, DoubleTap, Pull have ABI values 1 through 6.
    sequences = ((1, 2, 3), (1, 4, 2), (1, 2, 1, 2, 5), (1, 6, 2))
    require(len(log) == 28, "expected two complete sets of four gestures")
    require(len({e["device"] for e in log}) == 1, "physical device changed")
    start, last_frame = 0, 0
    for button in (1, 2):
        for kinds in sequences:
            batch = log[start:start + len(kinds)]
            start += len(kinds)
            require(tuple(e["kind"] for e in batch) == kinds, "unexpected gesture order")
            presses = 0
            for index, e in enumerate(batch):
                presses += int(e["kind"] == 1)
                require((e["instance"], e["generation"], e["epoch"]) == key and
                        e["first"] == batch[0]["frame"] and e["button"] == button and
                        e["side"] == 2 and e["presses"] == presses and not e["equipped"],
                        "wrong arm, hand or equipped item")
                require(e["action"] is (e["kind"] > 2), "edge dispatched as an action or vice versa")
                require(e["frame"] > last_frame or (e["kind"] == 5 and e["frame"] == last_frame),
                        "unordered callback frames")
                last_frame = e["frame"]
                inside = not (kinds[1] == 6 and index)
                require(len(e["point"]) == len(e["center"]) == 3 and
                        all(math.isfinite(x) for x in e["point"] + e["center"]) and
                        math.isfinite(e["radius"]) and e["radius"] > 0 and
                        e["inside"] == int(inside) and
                        (math.dist(e["point"], e["center"]) <= e["radius"]) == inside,
                        "callback outside its expected physical region")
                if e["kind"] == 1:
                    require(e["ms"] == 0, "nonzero press age")
                elif e["kind"] == 4:
                    require(e["ms"] >= 600, "hold was premature")
                elif e["kind"] in (3, 5):
                    require(0 <= e["ms"] <= 600 and e["ms"] == batch[index - 1]["ms"],
                            "tap included recognition delay")
    return [e["ms"] for e in log if e["action"]]


def verify_publications(steps, receipt, preset):
    """Check the requested masks and publication receipts. Only game observations prove the effect."""
    grip, trigger = 4, 1 << 33
    pulse = [1, 1, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1, 1, 1, 0]
    expected = [trigger, trigger, 0] if preset else [b * on for b in (grip, trigger) for on in pulse]
    actual, commands, owner, sequence = [], set(), None, -1
    for i, step in enumerate(steps):
        if step["tool"] != "driver":
            continue
        args = step["args"]
        frame = args["frame"]
        right = frame["right"]["controller"]
        mask = right["pressed"]
        require(args["action"] == "publish" and not frame["left"]["controller"]["pressed"] and
                right["axes"][1] == [int(mask == trigger), 0], "unexpected input device or axis")
        data = receipt(i)
        publication = data["publication"]
        if owner is None:
            owner = publication["owner"]
        require(data["published"] is True and data["controlsNeutral"] is (not mask) and owner and
                owner == publication["owner"] and publication["command"] and
                publication["command"] not in commands and publication["sequence"] > sequence,
                "missing, foreign or repeated driver publication")
        sequence = publication["sequence"]
        commands.add(publication["command"])
        actual.append(mask)
    require(actual == expected, "unexpected right-hand button sequence")


def sdk(run):
    steps = vr.load(run / "scenario.json")["steps"]
    rows, zones = [], []
    for i, step in enumerate(steps):
        if step["tool"] != "test-extension":
            continue
        result = vr.load(run / f"step-{i:03}.json")["result"]
        data = accepted(result)
        if step["args"]["extension"] == "vrif.input-test":
            require(data["provider"] == "vrif_input_test", "wrong callback observer")
            rows.append(data)
        else:
            require(data["provider"] == "vrif_player_slots" and data["eventsComplete"] and data["sameFrame"]
                    and data["serviceStatus"] == data["grabStatus"] == 0, "invalid frame")
            zones.append(data)
    before, after = zones
    vr.related(before, after)
    expected = {("vrif.player", k) for k in ("waist.left", "waist.right", "chest.left", "chest.right")}
    expected.add(("vrif.test.input", "signals"))
    for data in zones:
        require(not data["eitherHand"] and not data["pouchFlags"] and not data["leftHanded"]
                and data["slotCount"] == data["availableSlots"] == len(data["slots"]) == 5
                and {(s["provider"], s["id"]) for s in data["slots"]} == expected
                and all(s["available"] and not s["assignment"] for s in data["slots"]),
                "expected the four original slots and a single unassigned test zone")
        require(not data["eventSequence"] and data["equipment"] == before["equipment"]
                and data["counts"] == before["counts"], "unexpected stock mutation")
        vr.check_contact(data)
    zone = vr.slot(before, "signals", "vrif.test.input")
    belt = vr.slot(before, "waist.right")
    require(math.dist(belt["center"], zone["center"]) < .001 and zone["radius"] == belt["radius"],
            "missing deliberate overlap")
    require(vr.slot(after, "signals", "vrif.test.input")["instance"] == zone["instance"], "replaced zone")
    for row in rows:
        require(row["process"] == before["process"] and row["slot"] == zone["instance"]
                and row["generation"] == before["vrifGeneration"] and row["epoch"] == before["vrifEpoch"]
                and before["vrifFrame"] <= row["frame"] <= after["vrifFrame"], "unrelated sample")
    require(rows, "no test zone evidence")
    times = verify_trace(rows)
    vr.verify_modules(run, before, False)
    print("20 raw edges and 8 callbacks in one overlapping zone, Grip and Trigger durations (ms)", times)
    return before


def preset(run):
    data = vr.samples(run)
    initial = data["Initial player"]
    vr.verify_suite(run, initial, "core")
    vr.verify_receipts(data)
    vr.verify_input(data, False)
    belt, stow, ready, drawn, final = [data[name] for name in (
        "Observe belt sword", "Observe stow sword", "Before trigger",
        "Trigger equipped", "Final equipment")]
    vr.related(initial, belt, stow, ready, drawn, final)
    key, sword = "waist.right", 0x12EB7
    require(belt["sourceEquipment"]["right"] == sword and belt["eventSequence"] == 0,
            "wrong initial right-hand equipment")
    for row in (stow, ready, drawn, final):
        slot = vr.slot(row, key)
        drawing = row is drawn or row is final
        require(slot["insideHands"] & 2 and slot["assignment"] == sword and
                row["counts"].get(str(sword)) == 1 and row["eventSequence"] == (2 if drawing else 1)
                and row["sourceEquipment"]["right"] == (sword if drawing else 0), "stock or hand mismatch")
        vr.event(row, 4 if drawing else 3, 2, sword, slot)
    require(all(not row["hands"]["right"]["grip"] for row in (ready, drawn, final)),
            "grip contributed to the trigger action")
    vr.representation(final, "right", sword, True)
    print("bundled controls equipped one iron sword on Trigger release inside waist.right")
    return initial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--managed-result", type=Path, required=True)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--preset", action="store_true")
    args = parser.parse_args()
    run = args.run
    vr.verify_managed(run, args.managed_result)
    result = vr.load(run / "result.json")
    require(result["scenarioResult"] == "passed", str(result.get("scenarioReason")))
    verify_publications(vr.load(run / "scenario.json")["steps"],
                        lambda i: vr.load(run / f"step-{i:03}.json"), args.preset)
    initial = preset(run) if args.preset else sdk(run)
    vr.verify_native_slots(run)
    vr.verify_settings(run, initial)
    vr.verify_release(run, args.release, initial, controls_example=args.preset)
    vr.verify_exit(run)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, IndexError, ValueError, StopIteration, OSError) as error:
        raise SystemExit(f"NOT VERIFIED: {error}") from error
