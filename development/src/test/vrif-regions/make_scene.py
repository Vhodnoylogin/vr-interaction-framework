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
    sample.update(name="Observe expiry of regions", poll=True, timeout=20)
    sample["args"]["subjectSampling"] = dict(samples=12, intervalSeconds=.5,
                                             identityPaths={"actor.form":"targetFormId"})
    sample["assert"].extend(dict(path="result."+k, equals=v) for k, v in EXPECTED.items())
    final = deepcopy(setup[2])
    final["name"] = "Player after region test"
    for step in (setup[2], final):
        step["assert"].append(dict(path="result.eventSequence", equals=0))
    return dict(schemaVersion=1, name="VRIF Regions with eight temporary clients", cell=base["cell"],
                startMode=base["startMode"], requireSaveCustody=True, steps=[*setup, sample, final])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path, help="The generated VRIF full scenario")
    parser.add_argument("packet", type=Path, help="The prepared VRIFRegionProbe packet directory")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    scenario = build(json.loads(args.base.read_bytes()), json.loads((args.packet/"scenario.json").read_bytes()))
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(scenario, out, indent=2, allow_nan=False)
        out.write("\n")
