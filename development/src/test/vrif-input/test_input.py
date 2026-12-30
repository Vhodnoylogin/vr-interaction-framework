"""Deterministic controls for the SDK scenario and the independent callback verifier."""
import copy
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scenario import make
from verify import accepted, verify_publications, verify_trace


def example_trace():
    events = []
    frame = 100
    for button in (1, 2):
        for sequence in [[(1, 0), (2, 140), (3, 140)],
                         [(1, 0), (4, 607), (2, 710)],
                         [(1, 0), (2, 126), (1, 0), (2, 142), (5, 142)],
                         [(1, 0), (6, 203), (2, 301)]]:
            arm, presses, inside = frame, 0, True
            for kind, duration in sequence:
                presses += kind == 1
                if kind == 6:
                    inside = False
                events.append(dict(instance=9, generation=2, epoch=1, button=button, first=arm,
                                   side=2, device=3, kind=kind, equipped=0, action=kind > 2, frame=frame,
                                   presses=presses, ms=duration, point=[3 if inside else 9, 0, 1],
                                   center=[0, 0, 1], inside=int(inside), radius=8))
                frame += 1

    def sample(n):
        actions = [e for e in events[:n] if e["action"]]
        return dict(slot=9, generation=2, epoch=1, current=True, registration=0, frame=frame,
                    overflow=False, stockSequence=0, events=copy.deepcopy(events[:n]), count=n,
                    actions=len(actions), last=actions[-1]["kind"] if actions else 0)

    return [sample(n) for n in (0, 3, 14, 28)]


def packet(name):
    return dict(tool="test-extension", name=name, args=dict(extension=name, operation="sample",
                request={"targetFormId": 20}), **{"assert": []})


class InputControls(unittest.TestCase):
    def test_trace(self):
        self.assertEqual(verify_trace(example_trace()), [140, 607, 142, 203] * 2)

    def test_each_event_identity(self):
        for index in range(28):
            for field in ("first", "epoch", "instance", "generation", "side", "device", "kind",
                          "action", "presses", "inside", "equipped", "button"):
                rows = example_trace()
                rows[-1]["events"][index][field] = 99
                with self.subTest(index=index, field=field), self.assertRaises(ValueError):
                    verify_trace(rows)

    def test_negative_cases(self):
        for index, field, value in [(18, "ms", 599), (16, "ms", 440), (26, "point", [3, 0, 1]),
                                    (26, "point", [math.nan, 0, 1]), (27, "frame", 10**9),
                                    (19, "frame", 1), (18, "radius", -8), (10, "frame", 0)]:
            rows = example_trace()
            rows[-1]["events"][index][field] = value
            with self.subTest(field=field, index=index), self.assertRaises(ValueError):
                verify_trace(rows)
        for field, value in (("overflow", True), ("stockSequence", 1), ("current", False),
                             ("slot", 8), ("registration", 1), ("count", 5), ("actions", 5)):
            rows = example_trace()
            rows[1][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_trace(rows)

    def test_history(self):
        result = dict(actor={"form": 20}, process={"pid": 112}, ok=True, readOnly=True,
                      lifecycleEpoch=8, provider="vrif_input_test")
        history = dict(complete=True, count=2, samples=[dict(result=copy.deepcopy(result)), dict(result=result)],
                       convergence=dict(status="matched", matchedAtSample=2))
        self.assertEqual(accepted(history), result)
        history["samples"][0]["result"]["process"]["pid"] += 1
        with self.assertRaises(ValueError):
            accepted(history)

    def test_publication_not_proof_of_action(self):
        observer, client = packet("vrif.player-slots"), packet("vrif.input-test")
        for preset in (False, True):
            steps = make(observer, None if preset else client)["steps"]
            def receipt(i):
                neutral = not steps[i]["args"]["frame"]["right"]["controller"]["pressed"]
                return dict(published=True, controlsNeutral=neutral, gameConsumptionProven=False,
                            publication=dict(owner="A", command=str(i), sequence=i))
            verify_publications(steps, receipt, preset)
            previous, last = [i for i, step in enumerate(steps) if step["tool"] == "driver"][-2:]
            for key, value in (("owner", "B"), ("command", str(previous)), ("sequence", 1),
                               ("published", False), ("controlsNeutral", False)):
                bad = receipt(last)
                (bad if key in bad else bad["publication"])[key] = value
                with self.subTest(preset=preset, key=key), self.assertRaises(ValueError):
                    verify_publications(steps, lambda i: bad if i == last else receipt(i), preset)
            steps[last]["args"]["frame"]["right"]["controller"]["pressed"] = 4
            with self.assertRaises(ValueError):
                verify_publications(steps, receipt, preset)

    def test_driver_sequences(self):
        observer, client = packet("vrif.player-slots"), packet("vrif.input-test")
        for sdk in (False, True):
            scene = make(observer, client if sdk else None)
            steps = scene["steps"]
            self.assertEqual(len(steps), len({s["name"] for s in steps}))
            self.assertTrue(scene["requireSaveCustody"])
            self.assertFalse(any(s.get("poll") and s["tool"] != "test-extension" for s in steps))
            for name in (("Grip", "Trigger") if sdk else ("Trigger",)):
                mask = 4 if name == "Grip" else 1 << 33
                frames = [s["args"]["frame"] for s in steps if s["name"].startswith(name + " ")
                          and s["tool"] == "driver"]
                for f in frames:
                    self.assertFalse(f["left"]["controller"]["pressed"])
                    right = f["right"]["controller"]
                    self.assertEqual(bool(right["axes"][1][0]), right["pressed"] == 1 << 33)
                edges = []
                for f in frames:
                    state = f["right"]["controller"]["pressed"]
                    if not edges or edges[-1] != state:
                        edges.append(state)
                self.assertEqual(edges, [mask, 0] * (5 if sdk else 1))


if __name__ == "__main__":
    unittest.main()
