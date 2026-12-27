"""Build a standalone SDK v1 add-on without any game data."""
from pathlib import Path
from hashlib import sha256
import json
import zipfile
import argparse

root = Path(__file__).resolve().parent
src = root / "addon"
metadata = json.loads((src / "addon.json").read_bytes())
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, default=root)
parser.add_argument("--kit", action="store_true", help="also export authoring tools and instructions next to the plugin")
options = parser.parse_args()
directory = options.output
directory.mkdir(parents=True, exist_ok=True)
if options.kit and directory.resolve() == root:
    parser.error("Choose a separate --output directory for --kit")
out = directory / ("VRIF-Player-Slots-MorphBench-" + metadata["version"] + ".zip")
with zipfile.ZipFile(out, "x", compression=zipfile.ZIP_DEFLATED) as z:
    for name in ("addon.json", "index.html", "style.css", "slots.js", "scene.js", "view.js", "editor.js"):
        item = zipfile.ZipInfo(name, (2026, 12, 26, 0, 0, 0))
        item.external_attr = 0o100644 << 16
        z.writestr(item, (src / name).read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
with zipfile.ZipFile(out) as z:
    if z.testzip() is not None:
        raise ValueError("Damaged MorphBench ZIP")
print(out.name, sha256(out.read_bytes()).hexdigest())
if options.kit:
    for path in [root / "AUTHORS.md", root / "README.ru.md", root / "export_anchors.py",
                 root.parents[2] / "LICENSE",
                 root.parents[1] / "src/main/resources/SKSE/Plugins/BodySlots/player-slots.json"]:
        data = path.read_bytes()
        with (directory / path.name).open("xb") as dest:
            dest.write(data)
        print(path.name, sha256(data).hexdigest())
