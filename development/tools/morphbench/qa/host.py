"""Optional live SDK test. Use the embedded Python from the candidate."""
from pathlib import Path
import argparse
import json
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
home = Path(sys.executable).resolve().parents[2]
sys.path.insert(0, str(home / "app"))
from morphbench import Config, MorphBench
from morphbench.gui.serve import WebServer
from morphbench.journal import Journal


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("hands", type=Path, help="HIMBO malehands_1.nif")
    cli.add_argument("skeleton", type=Path, help="Corresponding XP32 skeleton.nif")
    cli.add_argument("slots", type=Path, help="VRIF's four-slot sample player-slots.json")
    cli.add_argument("--out", required=True, type=Path, help="New private test output directory")
    cli.add_argument("--archive", type=Path, help="ZIP created by pack.py")
    cli.add_argument("--chrome", type=Path, help="Chromium executable (defaults to Chrome or Chromium on PATH)")
    args = cli.parse_args()
    if not args.chrome:
        chrome = shutil.which("chrome") or shutil.which("chromium")
        if not chrome:
            cli.error("Pass --chrome PATH or add a Chromium browser to PATH")
        args.chrome = Path(chrome)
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
        subprocess.run([sys.executable, "-I", "-B", str(root / "export_anchors.py"),
                        str(home), str(args.skeleton.resolve()), "--out", str(temp / "vr.anchors.json")], check=True)
        cfg = Config(temp / "config.json")
        cfg.set("addonDirectory", str(plugins))
        cfg.set("language", "ru")
        bench = MorphBench(cfg)
        bench.open(args.hands.resolve(), "", args.skeleton.resolve())
        addons = bench.addons(rescan=True)
        assert not addons["discoveryErrors"] and len(addons["addons"]) == 1
        assert addons["addons"][0]["id"] == "vrif-player-slots" and addons["addons"][0]["enabled"]
        server = WebServer(bench, host="127.0.0.1", port=0, journal=Journal()).start()
        try:
            subprocess.run(["node", str(root / "qa/browser.mjs"), server.url, str(temp), str(args.chrome.resolve()),
                            str(args.slots.resolve()), str(output)], cwd=root, timeout=90, check=True)
        finally:
            server.stop()
    import zipfile
    with zipfile.ZipFile(output / "VRIF-Player-Slots.zip") as z:
        assert z.namelist() == ["SKSE/Plugins/BodySlots/player-slots.json"]
        assert z.read(z.namelist()[0]) == (output / "player-slots.json").read_bytes()
    assert len(json.loads((output / "player-slots.json").read_bytes())["slots"]) == 4
    print("Exported settings match the MO2 archive.")


if __name__ == "__main__":
    main()
