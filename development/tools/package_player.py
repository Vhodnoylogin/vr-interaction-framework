"""Reproducible, allowlisted archives for VRIF Player Slots and Either Hand."""
from pathlib import Path
import argparse
import hashlib
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from player_records import either_hand

ROOT = Path(__file__).resolve().parents[2]
DEV = ROOT / "development"
PREFIX = "SKSE/Plugins/"
CONFIG = PREFIX + "BodySlots/player-slots.json"
LICENSES = {"commonlibsse": "LICENSE", "fmt": "LICENSE", "spdlog": "LICENSE",
            "rapidcsv": "LICENSE", "nlohmann_json": "LICENSE.MIT"}


def bundle(binary, deps, name, module, guide, files):
    dll = (binary / (module + ".dll")).read_bytes()
    if not dll.startswith(b"MZ") or any(x not in dll for x in (b"SKSEPlugin_Load", b"SKSEPlugin_Query")):
        raise ValueError(f"Invalid SKSE module {module}")
    if module == "BodySlots" and (b"BodySlots_QueryPlayerInterface" not in dll or b"BodySlots_QueryStockGrabInterface" not in dll):
        raise ValueError("Expected the playable stock adapter")
    docs = f"docs/{name}/"
    files[PREFIX+module+".dll"] = dll
    files[docs+"README.ru.md"] = (DEV/"docs"/guide).read_bytes()
    files[docs+"LICENSE.txt"] = (ROOT/"LICENSE").read_bytes()
    for lib, path in LICENSES.items():
        if module == "EitherHand" and lib == "nlohmann_json":
            continue
        files[docs+f"licenses/{lib}.txt"] = (deps/(lib+"-src")/path).read_bytes()
    return files


def packages(binary, deps):
    main = bundle(binary, deps, "VRIF-Player-Slots", "BodySlots", "player-slots.ru.md", {
        CONFIG: (DEV/"src/main/resources"/CONFIG).read_bytes()})
    hands = bundle(binary, deps, "Either-Hand", "EitherHand", "either-hand.ru.md", {
        "EitherHand.esp": either_hand()})
    sdk = {f"include/{name}": (DEV/"include"/name).read_bytes() for name in
           ("body_slots_api.h", "body_slots_player_api.h", "body_slots_client.h")}
    sdk["README.md"] = (DEV/"docs/player-api.md").read_bytes()
    sdk["examples/player_slot.cpp"] = (DEV/"examples/player_slot.cpp").read_bytes()
    sdk["LICENSE"] = (ROOT/"LICENSE").read_bytes()
    return {"VRIF-Player-Slots-0.3.0-alpha": main,
            "Either-Hand-0.1.0-alpha": hands, "VRIF-Player-SDK-0.3.0-alpha": sdk}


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
