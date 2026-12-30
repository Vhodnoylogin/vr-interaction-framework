"""Generate private VRIF gesture and player preset scenarios for Autotest VR."""
import argparse
import json
import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vrif-observer"))
from make_scenario import AWAY, POSE, build, expect_suite


def read_template(packet, extension):
    row, = json.loads((packet / "scenario.json").read_bytes())["steps"]
    if (row["tool"] != "test-extension" or row["args"]["extension"] != extension
            or row["args"]["operation"] != "sample" or row["args"]["request"] != {"targetFormId": 20}):
        raise ValueError("expected a prepared player sample for " + extension)
    return row


def observe(sample, label, **checks):
    step = deepcopy(sample)
    step.update(name=label, poll=True)
    step["args"]["subjectSampling"] = dict(samples=12, intervalSeconds=.2,
                                           identityPaths={"actor.form": "targetFormId"})
    step["assert"].extend(dict(path="result." + field, equals=value) for field, value in checks.items())
    return step


def button(template, label, pressed, point=POSE):
    """Publish a real controller state. The publisher's acknowledgement is not a slot event."""
    row = deepcopy(template)
    row["name"] = label
    right = row["args"]["frame"]["right"]
    right["matrix"][3::4] = point
    right["controller"]["pressed"] = pressed
    right["controller"]["axes"][1] = [int(pressed == 1 << 33), 0]
    return row


def make(observer, consumer=None):
    game = build(observer, "sword", False, None, False, direct_grip=True)
    expect_suite(game, "core")
    original = game["steps"]
    lookup = {s["name"]: s for s in original}
    frame = lookup["Grip iron sword right"]
    if consumer is None:
        game["name"] = "VRIF example controls, grip stow and trigger equip"
        game["steps"] = original[:original.index(lookup["Observe stow sword"]) + 1]
        game["steps"].extend([
            observe(observer, "Before trigger", **{"contact.right": "vrif.player/waist.right",
                                                   "sourceEquipment.right": 0, "sameFrame": True}),
            button(frame, "Trigger down", 1 << 33),
            button(frame, "Trigger sustained", 1 << 33),
            button(frame, "Trigger up", 0),
            observe(lookup["Final equipment"], "Trigger equipped"),
            lookup["Final equipment"],
        ])
        return game

    game["name"] = "VRIF SDK, action-only zone overlapping the right belt"
    steps = game["steps"] = original[:2]
    initial = observe(observer, "Five registered zones", slotCount=5, availableSlots=5,
                      sameFrame=True, pouchFlags=0)
    steps.append(initial)

    def check(label, count, actions, last, inside=2):
        steps.append(observe(consumer, label, registration=0, current=True, overflow=False,
                             inside=inside, count=count, actions=actions, last=last))

    for i, (name, mask) in enumerate((("Grip", 4), ("Trigger", 1 << 33))):
        n, actions = 14 * i, 4 * i
        neutral = deepcopy(lookup["Hand to belt sword"])
        neutral["name"] = name + " enter"
        steps.append(neutral)
        check(name + " ready", n, actions, 6 if i else 0)

        def send(label, pressed, point=POSE):
            steps.append(button(frame, name + " " + label, mask if pressed else 0, point))

        send("tap down", True)
        send("tap sustained", True)
        send("tap up", False)
        check(name + " single only", n + 3, actions + 1, 3)

        send("hold down", True)
        check(name + " hold before release", n + 5, actions + 2, 4)
        send("hold up", False)
        check(name + " no tap after hold", n + 6, actions + 2, 4)

        send("first down", True)
        send("first sustained", True)
        send("first up", False)
        # A single remote read can exceed the whole hold threshold. Publish
        # each state twice and check all four physical edges after the last up.
        send("first neutral", False)
        send("second down", True)
        send("second sustained", True)
        send("second up", False)
        check(name + " double only", n + 11, actions + 3, 5)

        send("pull down", True)
        send("pull sustained", True)
        send("pull out", True, AWAY[1])
        check(name + " outside while pressed", n + 13, actions + 4, 6, 0)
        send("pull up", False, AWAY[1])
        check(name + " complete", n + 14, actions + 4, 6, 0)

    steps.append(observe(initial, "No inventory action", eventSequence=0))
    return game


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observer", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--consumer", type=Path, help="SDK packet, omit for the player preset")
    args = parser.parse_args()
    scenario = make(read_template(args.observer, "vrif.player-slots"),
                    read_template(args.consumer, "vrif.input-test") if args.consumer else None)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(scenario, out, indent=2)
    print(scenario["name"], len(scenario["steps"]), "steps")


if __name__ == "__main__":
    main()
