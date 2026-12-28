"""Exercise the ordinary inventory adapter with real VRIF and HIGGS core code."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
ROOT = next(root for root in HERE.parents if (root / "cmake/HiggsServices.cmake").is_file())
sys.path.insert(0, str(ROOT / "tools"))
from build import core_sources, vs_environment


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--higgs-root", type=Path, required=True)
    parser.add_argument("--build-dir", type=Path, required=True)
    args = parser.parse_args()
    project, core = core_sources()
    out = args.build_dir.resolve()
    higgs = args.higgs_root.resolve()
    if out.is_relative_to(project) or out.is_relative_to(higgs):
        parser.error("Use a build directory outside the VRIF and HIGGS sources")
    out.mkdir(parents=True, exist_ok=True)
    env = vs_environment()
    cl = shutil.which("cl.exe", path=env.get("Path", env.get("PATH")))
    if not cl:
        raise RuntimeError("x64 compiler not found")

    # Follow the same source manifest and isolated public include set as CMake.
    closure = ROOT / "cmake/HiggsServices.cmake"
    manifest = closure.read_text(encoding="utf-8")
    services = [higgs / p for p in re.findall(r'"\$\{HIGGS_SERVICE_ROOT\}/(src/[^"\n]+\.cpp)"', manifest)]
    cmake = project / "CMakeLists.txt"
    declarations = re.search(r"list\(APPEND BS_HIGGS_CONTRACTS\s+([^)]+)\)", cmake.read_text(encoding="utf-8"))
    if not services or not declarations:
        raise RuntimeError("Review the HIGGS test sources and public include list")
    headers = declarations[1].split()
    if any(not re.fullmatch(r"higgs[a-z0-9_]+\.h", name) for name in headers):
        raise RuntimeError("Invalid HIGGS contract file name")
    helper = ROOT / "examples/ordinary_inventory_provider.cpp"
    test = HERE.with_name("inventory_provider_tests.cpp")
    if not test.is_file():
        # The development base still carries the protocol source in tests/.
        test = ROOT / "tests" / test.name
    paths = [*core, *services, closure, helper, helper.with_suffix(".h"), test, cmake,
             HERE, ROOT / "tools/build.py", *(ROOT / "include").glob("*.h"),
             *(ROOT / "src").rglob("*.h"), *(higgs / "include").glob("*.h")]
    pins = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    commands = []

    def run(name, argv):
        argv = list(map(str, argv))
        result = subprocess.run(argv, cwd=out, env=env, capture_output=True)
        log = out / (name + ".log")
        log.write_bytes(result.stdout + result.stderr)
        commands.append({"argv": argv, "exitCode": result.returncode})
        if result.returncode:
            raise RuntimeError(f"{name} failed. See {log}")
        print(f"{name} passed", flush=True)

    contracts = out / "public-higgs-contracts"
    contracts.mkdir(exist_ok=True)
    if any(path.name not in headers for path in contracts.iterdir()):
        raise RuntimeError("Unexpected files in the isolated contract directory")
    for name in headers:
        shutil.copyfile(higgs / "include" / name, contracts / name)
    # Compile the consumer without access to internal HIGGS or game headers.
    common = [cl, "/nologo", "/std:c++20", "/utf-8", "/EHsc", "/O2", "/W4", "/permissive-",
              f'/I{ROOT / "include"}', f'/I{ROOT / "examples"}']
    obj = out / "ordinary_provider.obj"
    run("sdk-compile", [*common, "/WX", f"/I{contracts}", "/c", helper, f"/Fo{obj}"])
    exe = out / "inventory_provider_tests.exe"
    run("compile", [*common, "/D_CRT_SECURE_NO_WARNINGS", f'/I{ROOT / "src"}', f'/I{ROOT / "src/main"}',
                    f'/I{higgs / "include"}', *core, *services, test, obj, f"/Fe{exe}", "/link", "/STACK:8388608"])
    run("protocol", [exe])
    for path in paths:
        if hashlib.sha256(path.read_bytes()).hexdigest() != pins[str(path)]:
            raise RuntimeError(f"Source changed during the check. Inspect {path}")
    receipt = {
        "commands": commands, "sourceSha256": pins, "gameStarts": 0,
        "qualification": "Real provider and transaction services. Native engine and physical observations are fixtures."
    }
    (out / "inventory-provider-manifest.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
