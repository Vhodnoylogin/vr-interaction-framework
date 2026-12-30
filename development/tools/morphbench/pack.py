"""Build a standalone SDK v1 add-on without any game data."""
from pathlib import Path
from hashlib import sha256
import html
import json
import zipfile
import argparse

root = Path(__file__).resolve().parent
src = root / "addon"
configs = root.parents[1] / "src/main/resources/SKSE/Plugins/BodySlots"
layout = configs / "player-slots.json"
controls = configs / "player-controls.json"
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
    for name in ("addon.json", "index.html", "style.css", "slots.js", "controls.js", "actions.js",
                 "scene.js", "view.js", "editor.js"):
        item = zipfile.ZipInfo(name, (2026, 12, 26, 0, 0, 0))
        item.external_attr = 0o100644 << 16
        data = (src / name).read_bytes()
        if name == "index.html":
            # Keep a single authoritative layout. A packaged editor can start
            # from the same four slots even without a file picker or a model.
            marker = b'<template id="starter">'
            if data.count(marker) != 1:
                raise ValueError("Missing slot template")
            template = html.escape(layout.read_text(encoding="utf-8"), quote=False).encode("utf-8")
            data = data.replace(marker, marker + template)
        z.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED)
with zipfile.ZipFile(out) as z:
    if z.testzip() is not None:
        raise ValueError("Damaged MorphBench ZIP")
print(out.name, sha256(out.read_bytes()).hexdigest())
if options.kit:
    for path in [root / "AUTHORS.md", root / "README.ru.md", root / "export_anchors.py",
                 root.parents[2] / "LICENSE",
                 layout, controls]:
        data = path.read_bytes()
        with (directory / path.name).open("xb") as dest:
            dest.write(data)
        print(path.name, sha256(data).hexdigest())
