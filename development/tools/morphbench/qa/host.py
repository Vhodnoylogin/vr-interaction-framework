"""Optional live SDK test. Use the embedded Python from the candidate."""
from pathlib import Path
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time

root = Path(__file__).resolve().parents[1]
home = Path(sys.executable).resolve().parents[2]
sys.path.insert(0, str(root / "qa"))
from native import verify_archive

sys.path.insert(0, str(home / "app"))
from morphbench import Config, MorphBench
from morphbench.gui.serve import WebServer
from morphbench.journal import Journal


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("hands", type=Path, nargs="?", help="HIMBO malehands_1.nif. Omit both models for an empty scene")
    cli.add_argument("skeleton", type=Path, nargs="?", help="Corresponding XP32 skeleton.nif")
    cli.add_argument("slots", type=Path, nargs="?", help="VRIF's four-slot sample player-slots.json for --chrome")
    cli.add_argument("--out", required=True, type=Path, help="New private test output directory")
    cli.add_argument("--archive", type=Path, help="ZIP created by pack.py")
    cli.add_argument("--chrome", type=Path, help="Opt in to the separate automated Chromium fixture instead of manual testing")
    args = cli.parse_args()
    if bool(args.hands) != bool(args.skeleton):
        cli.error("Supply both mesh and skeleton or omit both")
    if args.chrome and not (args.hands and args.slots):
        cli.error("The automated fixture needs the mesh, skeleton and slot sample")
    output = args.out.resolve()
    output.mkdir()
    archive = args.archive
    if archive is None:
        archive, = root.glob("VRIF-Player-Slots-MorphBench-*.zip")
    with tempfile.TemporaryDirectory(dir=output) as work:
        temp = Path(work)
        plugins = temp / "plugins"
        plugins.mkdir()
        shutil.copyfile(archive, plugins / archive.name)
        cfg = Config(temp / "config.json")
        cfg.set("addonDirectory", str(plugins))
        cfg.set("language", "ru")
        bench = MorphBench(cfg)
        if args.hands:
            subprocess.run([sys.executable, "-I", "-B", str(root / "export_anchors.py"),
                            str(home), str(args.skeleton.resolve()), "--out", str(temp / "vr.anchors.json")], check=True)
            bench.open(args.hands.resolve(), "", args.skeleton.resolve())
        addons = bench.addons(rescan=True)
        assert not addons["discoveryErrors"] and len(addons["addons"]) == 1
        assert addons["addons"][0]["id"] == "vrif-player-slots" and addons["addons"][0]["enabled"]
        metadata = json.loads((root / "addon/addon.json").read_bytes())
        assert addons["addons"][0]["version"] == metadata["version"]
        server = WebServer(bench, host="127.0.0.1", port=0, journal=Journal()).start()
        try:
            if not args.chrome:
                # Use an existing built-in browser. The host never opens a browser
                # or writes into the user's installed plugins or preset directories.
                print("MorphBench", metadata["id"], metadata["version"], server.url, flush=True)
                finish = output / "stop"
                deadline = time.monotonic() + 1800
                while not finish.exists() and time.monotonic() < deadline:
                    time.sleep(0.25)
                return
            subprocess.run(["node", str(root / "qa/browser.mjs"), server.url, str(temp), str(args.chrome.resolve()),
                            str(args.slots.resolve()), str(output)], cwd=root, timeout=90, check=True)
        finally:
            server.stop()
    verify_archive(output)
    assert len(json.loads((output / "player-slots.json").read_bytes())["slots"]) == 4
    print("Exported settings match the MO2 archive.")


if __name__ == "__main__":
    main()
