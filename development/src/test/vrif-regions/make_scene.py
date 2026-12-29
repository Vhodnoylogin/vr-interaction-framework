"""Reuse only the three read-only start checks of the combined VRIF scenario."""
import argparse
import json
from copy import deepcopy
from pathlib import Path

EXPECTED = dict(finished=True, passed=True, released=True, initialReady=64,
                remainingReady=56, idleStale=8, freshInside=8, allStale=64)


def build(base, packet):
    if (base.get("cell"), base.get("startMode"), base.get("requireSaveCustody")) != (
            "RealmLorkhan", "new-game", True):
        raise ValueError("Use the new-game RealmLorkhan scenario")
    setup = deepcopy(base["steps"][:3])
    if [x.get("tool") for x in setup] != ["inspect", "input", "test-extension"] or (
            setup[0]["args"] != {"kind":"scene"} or
            setup[1]["args"] != {"device":"vrTrackedSet","action":"observe"} or
            setup[2]["name"] != "Initial player"):
        raise ValueError("Unexpected preparation")
    sample = deepcopy(packet["steps"][0])
    for step, plugin in [(setup[2], "vrif.player-slots"), (sample, "vrif.region-test")]:
        args = step["args"]
        if step["tool"] != "test-extension" or (args["extension"], args["operation"], args["request"]) != (
                plugin, "sample", {"targetFormId":20}):
            raise ValueError("Use the prepared player packet for " + plugin)
    if sample["args"]["version"] != "1.1.0":
        raise ValueError("Expected the spread-gated probe")
    spread = dict(name="Spread open hands", tool="platform", timeout=20,
        args=dict(operation="controller.perform",request=dict(
            action="pose_and_grip", hand="right", grip="open", durationSeconds=.8,
            trackingPosition=dict(units="metres",xyz=[.61,1.19,-.19]),
            trackingOrientation=dict(quaternionXYZW=[0,0,0,1]),
            otherHandPosition=dict(units="metres",xyz=[-.61,1.19,-.19]),
            referenceHeadPosition=dict(units="metres",xyz=[0,1.65,0]))))
    spread["assert"] = [dict(path="inputIssued",equals=True)]
    sample.update(name="Observe expiry of regions", poll=True, timeout=20)
    sample["args"]["subjectSampling"] = dict(samples=12, intervalSeconds=.5,
                                             identityPaths={"actor.form":"targetFormId"})
    sample["assert"].extend(dict(path="result."+k, equals=v) for k, v in EXPECTED.items())
    final = deepcopy(setup[2])
    final["name"] = "Player after region test"
    for step in (setup[2], final):
        step["assert"].append(dict(path="result.eventSequence", equals=0))
    return dict(schemaVersion=1, name="VRIF Regions with eight temporary clients", cell=base["cell"],
                startMode=base["startMode"], requireSaveCustody=True, steps=[*setup, spread, sample, final])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path, help="The generated VRIF full scenario")
    parser.add_argument("packet", type=Path, help="The prepared VRIFRegionProbe packet directory")
    parser.add_argument("output", type=Path)
    parser.add_argument("--then-close-hands", action="store_true", help="continue with the prepared close-hands case")
    args = parser.parse_args()
    base = json.loads(args.base.read_bytes())
    scenario = build(base, json.loads((args.packet/"scenario.json").read_bytes()))
    if args.then_close_hands:
        if not any(row["name"] == "Right armed for draw" for row in base["steps"]):
            raise ValueError("Use a generated --close-hands scenario")
        scenario["name"] = "VRIF Regions in gameplay and both hands near the withdrawn potion"
        scenario["steps"].extend(base["steps"][3:])
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(scenario, out, indent=2, allow_nan=False)
        out.write("\n")
