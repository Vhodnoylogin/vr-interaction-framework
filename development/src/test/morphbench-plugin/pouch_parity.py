"""Compare Model Zones with the separate Body Pouches 2 compiler. Both checkouts are optional for normal builds."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

EDITOR = Path(__file__).resolve().parents[2] / "main/morphbench-plugin/web"
CASES = """
const model = "Plants/CoinBagLarge.nif";
const results = [];
for (const [i, bipedSlot] of [60, 30, 55, 61].entries()) {
  const mesh = i ? "Alternate/Bag.nif" : model;
  const project = ModelZones.pouchProject(model, mesh,
    {name: i ? "Bag "+i : "Potion Bag (Body Pouches 2)", bipedSlot},
    {anchor:"NPC Pelvis [Pelv]", position:[18, 0, -20], rotationDegrees:[i*5.137, 0, 0]},
    {key:"potion-opening", center:[i * 0.33, 0, 16], radius:9});
  const files = Object.fromEntries(PotionPouchFiles.entries(project).map(
    ({path, data}) => [path, Array.from(new Uint8Array(data))]));
  results.push({project, files});
}
process.stdout.write(JSON.stringify(results));
"""


def program():
    return "\n".join((EDITOR / name).read_text(encoding="utf-8")
                     for name in ("model-zones.js", "potion-pouch-files.js")) + "\n" + CASES


def compare(checkout, rows):
    compiler = checkout / "development/tools/build_authored_pouch.py"
    paths = {"BodyPouches.esp", "SKSE/Plugins/bodypouches/bodypouches2.json"}
    if [row["project"]["equipment"]["bipedSlot"] for row in rows] != [60, 30, 55, 61]:
        raise ValueError("Missing default or boundary slot cases")
    with TemporaryDirectory(prefix="vrif-pouch-") as tmp:
        root = Path(tmp)
        source = root / "project.json"
        for i, row in enumerate(rows):
            source.write_text(json.dumps(row["project"]), encoding="utf-8")
            target = root / str(i)
            subprocess.run([sys.executable, "-I", "-B", str(compiler), str(source),
                            "--output", str(target)], check=True, stdout=subprocess.DEVNULL)
            if set(row["files"]) != paths or {p.relative_to(target).as_posix() for p in target.rglob("*")
                                              if p.is_file()} != paths:
                raise ValueError("Incorrect overlay paths")
            for name in paths:
                expected, actual = (target / name).read_bytes(), bytes(row["files"][name])
                if name.endswith(".json"):
                    expected, actual = json.loads(expected), json.loads(actual)
                if expected != actual:
                    raise ValueError(f"Case {i}: browser and compiler disagree on {name}")
    print(f"PASS {len(rows)} Model Zones projects, exact ESP and matching BP2 presets")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--body-pouches", type=Path, required=True, help="Body Pouches 2 source checkout")
    args = parser.parse_args()
    rows = subprocess.check_output(["node", "-"], input=program().encode())
    compare(args.body_pouches.resolve(), json.loads(rows))
