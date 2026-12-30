"""Reproducible, allowlisted archives for VRIF Player Slots and the public SDK."""
from pathlib import Path
import argparse
import hashlib
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
DEV = ROOT / "development"
PREFIX = "SKSE/Plugins/"
CONFIG = PREFIX + "BodySlots/player-slots.json"
CONTROLS = PREFIX + "BodySlots/player-controls.json"
LICENSES = {"commonlibsse": "LICENSE", "fmt": "LICENSE", "spdlog": "LICENSE",
            "rapidcsv": "LICENSE", "nlohmann_json": "LICENSE.MIT"}


def packages(binary, deps):
    dll = (binary/"BodySlots.dll").read_bytes()
    required = (b"SKSEPlugin_Load", b"SKSEPlugin_Query", b"BodySlots_QueryPlayerInterface",
                b"BodySlots_QueryStockGrabInterface", b"BodySlots_CopyPlayerReceipts",
                b"BodySlots_QueryPlayerInputInterface")
    if not dll.startswith(b"MZ") or any(key not in dll for key in required):
        raise ValueError("Expected the playable stock adapter")
    docs = "docs/VRIF-Player-Slots/"
    main = {CONFIG: (DEV/"src/main/resources"/CONFIG).read_bytes(),
            CONTROLS: (DEV/"src/main/resources"/CONTROLS).read_bytes(),
            docs+"examples/player-controls.json": (DEV/"examples/player-controls.json").read_bytes(),
            PREFIX+"BodySlots.dll": dll,
            docs+"README.md": (DEV/"docs/player-slots.md").read_bytes(),
            docs+"README.ru.md": (DEV/"docs/player-slots.ru.md").read_bytes(),
            docs+"LICENSE.txt": (ROOT/"LICENSE").read_bytes()}
    for lib, path in LICENSES.items():
        notice = (deps/(lib+"-src")/path).read_bytes()
        main[docs+f"licenses/{lib}.txt"] = notice.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    sdk = {f"include/{name}": (DEV/"include"/name).read_bytes() for name in
           ("body_slots_api.h", "body_slots_player_api.h", "body_slots_client.h",
            "body_slots_player_input_api.h", "body_slots_input_client.h")}
    sdk["README.md"] = (DEV/"docs/player-api.md").read_bytes()
    for path in ("examples/player_slot.cpp", "examples/player_input.cpp"):
        sdk[path] = (DEV/path).read_bytes()
    sdk["LICENSE"] = (ROOT/"LICENSE").read_bytes()
    return {"VRIF-Player-Slots-0.4.0-alpha.1": main,
            "VRIF-Player-SDK-0.4.0-alpha.1": sdk}


def archive(files, path):
    with zipfile.ZipFile(path, "x") as output:
        for name, contents in sorted(files.items()):
            entry = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            entry.create_system = 0
            entry.external_attr = 0x20
            output.writestr(entry, contents, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(path) as check:
        if check.testzip() or set(check.namelist()) != set(files) or any(check.read(k) != v for k,v in files.items()):
            raise ValueError(f"Archive validation failed: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, required=True)
    parser.add_argument("--deps", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    bundles = packages(args.bin, args.deps)
    args.output.mkdir(parents=True, exist_ok=False)
    checksums = []
    for name, files in bundles.items():
        path = args.output/(name+".zip")
        line = archive(files, path) + "  " + path.name
        checksums.append(line)
        print(line)
    (args.output/"SHA256SUMS.txt").write_text("\n".join(checksums)+"\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
