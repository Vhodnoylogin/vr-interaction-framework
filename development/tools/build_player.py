"""Build and test the released-provider player branch from an offline dependency tree."""
from pathlib import Path
import argparse
import hashlib
import subprocess
import sys
import shutil

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT/"development/tools"
PINS = {"vrikinterface001.h":"959d343714d947b8b6b70cde184f29fcd9daf17e63472441e9854b68a5c1bf14",
        "higgsinterface001.h":"badada73592dca2f1f339e0ea1c25a2e0618ffadafd8078c56290a75727e4158"}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cmake",type=Path,default=shutil.which("cmake") or "cmake")
    parser.add_argument("--generator",default="Visual Studio 18 2026")
    parser.add_argument("--pcvr",type=Path,help="Build the optional hand-claim reader with the public Nexus 4.0.1 header")
    for name in ("output","skse","vrik","higgs","deps"):
        parser.add_argument("--"+name,type=Path,required=True)
    args=parser.parse_args()
    out=args.output.resolve()
    deps=args.deps.resolve()
    if out.is_relative_to(ROOT):
        parser.error("choose an external build directory")
    for p in (args.vrik/"vrikinterface001.h",args.higgs/"include/higgsinterface001.h"):
        if hashlib.sha256(p.read_bytes()).hexdigest()!=PINS[p.name]:
            parser.error(f"first verify the published API version and update the header pin for {p.name}")
    cmake=args.cmake
    tree=out/"native"
    def run(*cmd):
        subprocess.run([str(arg) for arg in cmd],cwd=ROOT,check=True)
    run(cmake,"-S",ROOT,"-B",tree,"-G",args.generator,"-A","x64",
        f"-DPython3_EXECUTABLE={sys.executable}",
        "-DBODY_SLOTS_STOCK_HIGGS=ON","-DBODY_SLOTS_PLAYER=ON","-DFETCHCONTENT_FULLY_DISCONNECTED=ON",
        "-DBODY_SLOTS_PLANCK_SDK=","-DBODY_SLOTS_PPB_SDK=","-DBODY_SLOTS_PLANCK_POSE_SDK=",
        "-DBODY_SLOTS_HIGGS_GRIP_SDK=",
        f"-DBODY_SLOTS_SKSE_SDK={args.skse.resolve()}",
        f"-DBODY_SLOTS_HIGGS_SDK={args.higgs.resolve()}",
        f"-DBODY_SLOTS_VRIK_SDK={args.vrik.resolve()}",
        f"-DBODY_SLOTS_PCVR_SDK={args.pcvr.resolve(strict=True) if args.pcvr else ''}",
        f"-DBODY_SLOTS_JSON_INCLUDE={deps/'nlohmann_json-src/single_include'}",
        *(f"-DFETCHCONTENT_SOURCE_DIR_{name.upper()}={deps/(name+'-src')}"
          for name in ("fmt","spdlog","rapidcsv","commonlibsse")))
    run(cmake,"--build",tree,"--config","Release","-j","5")
    run(cmake.with_name("ctest.exe"),"--test-dir",tree,"-C","Release","--output-on-failure")
    run(sys.executable,"-B",TOOLS/"probe_game_dll.py",tree/"Release/BodySlots.dll","--stock-higgs")
    run(sys.executable,"-I","-B",ROOT/"development/src/test/player_package_tests.py",tree/"Release",deps)


if __name__=="__main__":
    main()
