"""Write a small VRIF reference file from the exact NIF selected by the user."""
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
import argparse
import json
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("home", type=Path, help="Morphbench folder containing app and launcher")
    parser.add_argument("nif", type=Path, help="Authorized skeleton NIF")
    parser.add_argument("--out", type=Path, help="New *.anchors.json (defaults to current folder)")
    args = parser.parse_args()
    home = args.home.resolve(strict=True)
    nif = args.nif.resolve(strict=True)
    out = args.out or Path.cwd() / (nif.stem + ".anchors.json")
    if not (home / "app/morphbench/__init__.py").is_file() or nif.suffix.lower() != ".nif":
        parser.error("Expected a Morphbench home and a skeleton NIF")
    if not out.name.endswith(".anchors.json") or out.exists():
        parser.error("Use a new *.anchors.json output path")
    sys.path[:0] = [str(home / "app"), str(home / "launcher/vendor")]
    from morphbench import MorphBench, Config
    digest = sha256(nif.read_bytes()).hexdigest()
    with TemporaryDirectory() as d:
        bench = MorphBench(Config(Path(d) / "config.json"))
        bench.open_skeleton(nif)
        nodes = bench.slots_anchors()
    if not nodes or sha256(nif.read_bytes()).hexdigest() != digest:
        parser.error("Empty or modified skeleton")
    doc = {"format": "vrif-slot-anchors", "version": 1, "source": nif.name,
           "sha256": digest, "nodeMatrices": nodes}
    data = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(data) > 4 * 1024 * 1024:
        parser.error("File exceeds the 4 MiB add-on limit")
    with out.open("xb") as stream:
        stream.write(data)
    print(out, len(nodes), digest)


if __name__ == "__main__":
    main()
