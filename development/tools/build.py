#!/usr/bin/env python3
"""Build VR Interaction Framework with installed x64 Visual Studio tools; no CMake/downloads."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def core_sources():
    """Read the literal core list shared by both repository layouts."""
    project = ROOT if (ROOT / "CMakeLists.txt").is_file() else ROOT.parent
    source = (project / "CMakeLists.txt").read_text(encoding="utf-8")
    match = re.search(r"set\(BS_CORE\s+([^)]+)\)", source)
    if not match:
        raise RuntimeError("missing BS_CORE source list")
    files = [project / name for name in match.group(1).split()]
    if not files or len(set(files)) != len(files) or any(
        path.suffix != ".cpp" or not path.resolve().is_relative_to(ROOT / "src") or not path.is_file()
        for path in files
    ):
        raise RuntimeError("invalid BS_CORE source list")
    return project, files


def vs_environment():
    if shutil.which("cl.exe"):
        return os.environ.copy()
    vswhere = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Microsoft Visual Studio/Installer/vswhere.exe"
    if not vswhere.is_file():
        raise RuntimeError("Visual Studio locator not installed; run from an x64 VS tools prompt")
    location = subprocess.check_output([str(vswhere), "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"], text=True).strip()
    if not location:
        raise RuntimeError("installed Visual Studio x64 C++ tools not found")
    setup = Path(location) / "VC/Auxiliary/Build/vcvars64.bat"
    # The only shell command sets the installed compiler environment; builds use argv.
    result = subprocess.run(f'cmd.exe /d /s /c "call "{setup}" >nul && set"', capture_output=True, text=True, check=True)
    env = os.environ.copy()
    for line in result.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            if key:
                env[key] = value
    return env


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk-root", type=Path, required=True, help="directory containing public common/ and sksevr/ headers")
    parser.add_argument("--output", type=Path, required=True, help="build/evidence directory outside the source repository")
    parser.add_argument("--skip-tests", action="store_true")
    args = parser.parse_args()
    output = args.output.resolve()
    project, core = core_sources()
    src = next(path.parent for path in core if path.name == "registry.cpp")
    tests = ROOT / "src/test" if (ROOT / "src/test/runtime_tests.cpp").is_file() else ROOT / "tests"
    if output.is_relative_to(project):
        parser.error("--output must be outside the Git source repository")
    sdk = args.sdk_root.resolve()
    for file in (sdk / "common/ITypes.h", sdk / "sksevr/skse64/PluginAPI.h", sdk / "sksevr/skse64_common/skse_version.h"):
        if not file.is_file():
            parser.error(f"public SDK header not found: {file}")
    output.mkdir(parents=True, exist_ok=True)
    log = output / "build.log"
    env = vs_environment()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    compiler = shutil.which("cl.exe", path=env.get("Path", env.get("PATH")))
    if not compiler:
        raise RuntimeError("x64 compiler not found after environment setup")
    log.write_text("VR Interaction Framework standalone authored definitions and saved configuration build\n", encoding="utf-8")
    commands = []
    activation_results = []
    source_paths = sorted({*(ROOT / "src").rglob("*.cpp"), *(ROOT / "src").rglob("*.h"),
                           *tests.glob("*.cpp"), *(ROOT / "include").glob("*.h"),
                           ROOT / "tools/build.py", ROOT / "tools/author.py", tests / "test_author.py",
                           ROOT / "examples/potion-belt.json", ROOT / "docs/instance-activation.md",
                           project / "CMakeLists.txt", project / "README.md"})
    source_pins = {str(p.relative_to(project)): hashlib.sha256(p.read_bytes()).hexdigest() for p in source_paths}

    def run(command):
        argv = [str(value) for value in command]
        result = subprocess.run(argv, cwd=output, env=env, capture_output=True, text=True, errors="replace", timeout=180)
        commands.append({"argv": argv, "exitCode": result.returncode, "timeoutSeconds": 180})
        text = result.stdout + result.stderr
        with log.open("a", encoding="utf-8") as stream:
            stream.write("\n$ " + subprocess.list2cmdline([str(v) for v in command]) + "\n" + text)
        print(text, end="")
        if result.returncode:
            raise RuntimeError(f"command failed ({result.returncode}); see {log}")
        return text

    options = [compiler, "/nologo", "/std:c++20", "/EHsc", "/MD", "/O2", "/W4", "/permissive-",
               "/utf-8", "/DUNICODE", "/D_UNICODE", "/D_CRT_SECURE_NO_WARNINGS",
               "/I" + str(ROOT / "include"), "/I" + str(ROOT / "src"), "/I" + str(src),
               "/I" + str(sdk), "/I" + str(sdk / "sksevr")]
    obj = output / "obj" / "core"
    obj.mkdir(parents=True, exist_ok=True)
    objects = {path.stem: obj / (path.stem + ".obj") for path in core}
    if len(objects) != len(core):
        raise RuntimeError("The core sources must have unique object filenames")
    run([*options, "/c", "/Fo" + str(obj) + os.sep, *core])

    def compile_target(name, source, linked=(), *, dll=False):
        objects_dir = output / "obj" / name
        objects_dir.mkdir(parents=True, exist_ok=True)
        target = output / (name + (".dll" if dll else ".exe"))
        command = [*options, "/Fo" + str(objects_dir) + os.sep, "/Fe:" + str(target)]
        if dll:
            command.append("/LD")
        command.append(source)
        command.extend(objects[unit] for unit in linked)
        command.extend(["/link", "/INCREMENTAL:NO", "/MACHINE:X64"])
        if dll:
            command.append("/IMPLIB:" + str(output / (name + ".lib")))
        else:
            # Tests hold several maximum-size snapshots simultaneously.
            command.append("/STACK:8388608")
        run(command)
        return target

    dll = compile_target("BodySlots", src / "plugin.cpp", objects, dll=True)
    package = output / "examples/potion-belt.bslots"
    run([sys.executable, "-B", ROOT / "tools/author.py", ROOT / "examples/potion-belt.json", "--output", package])
    if not args.skip_tests:
        def build_test(name, linked=()):
            return compile_target(name, tests / (name + ".cpp"), linked)

        # DLL consumers link only their local codecs. The registry, runtime and
        # zone tests deliberately exercise the production implementation directly.
        compile_target("consumer_fixture", tests / "consumer_fixture.cpp", dll=True)
        native = build_test("native_tests", ["validation", "package"])
        configuration = build_test("configuration_tests", objects)
        instances = build_test("instance_tests")
        activation = build_test("instance_activation_tests")
        activation_store = build_test("instance_activation_store_tests", ["instances", "validation"])
        instance_configuration = build_test("instance_configuration_tests",
                                            ["instance_configuration", "configuration_serialization", "validation"])
        native_placement = build_test("native_placement_tests")
        native_policy = build_test("native_policy_tests")
        run([build_test("runtime_tests", objects)])
        run([build_test("zone_tests", objects)])
        run([sys.executable, "-B", tests / "test_author.py"])
        run([native, dll, package, output])
        run([configuration])
        run([instances, dll])
        activation_results.append(run([activation, dll]))
        activation_results.append(run([activation_store]))
        run([instance_configuration, dll])
        run([native_placement, dll])
        run([native_policy, dll])
        # A disposable synthetic host proves SDK guards/phase ordering without Skyrim.
        fixture = output / "game-fixture"
        fixture.mkdir(exist_ok=True)
        host = fixture / "SkyrimVR.exe"
        shutil.copy2(native, host)
        packages = fixture / "Data/SKSE/Plugins/BodySlots"
        packages.mkdir(parents=True, exist_ok=True)
        shutil.copy2(package, packages / "example.bslots")
        (packages / "invalid.bslots").write_bytes(b"not a valid package")
        run([host, "--skse", dll, package])
    artifacts = {}
    for path in (dll, package):
        artifacts[path.name] = {"path": str(path), "bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    for path in source_paths:
        if hashlib.sha256(path.read_bytes()).hexdigest() != source_pins[str(path.relative_to(project))]:
            raise RuntimeError(f"source changed during build: {path}")
    activation_manifest = {"sourcePins": source_pins, "commands": commands, "compiler": compiler,
        "compilerSha256": hashlib.sha256(Path(compiler).read_bytes()).hexdigest(),
        "dll": artifacts[dll.name], "activationApiVersion": 1, "activationApiSizeX64": 24,
        "activationChangeSize": 24, "activationCapability": 1, "committedViewSize": 48,
        "maxActivationChanges": 256, "testsRun": not args.skip_tests, "subjectResults": activation_results,
        "qualification": "Actual production DLL subject tests plus actual-store private counter fixture. Existing synthetic SKSE host is separate; no Skyrim game or install.", "gameStarts": 0}
    (output / "activation-manifest.json").write_text(json.dumps(activation_manifest, indent=2) + "\n", encoding="utf-8")
    (output / "artifacts.json").write_text(json.dumps({"apiVersion": 1, "configurationApiVersion": 1, "instanceApiVersion": 1, "instanceSpecSize": 280, "instanceRecordSize": 784, "instanceViewSize": 48, "instanceApiSizeX64": 48, "instanceCapabilities": 3, "instanceConfigurationApiVersion": 1, "instanceConfigurationApiSizeX64": 56, "instanceCustomizationSize": 400, "instanceCustomizationRecordSize": 408, "configuredInstanceRecordSize": 792, "instanceCustomizationMaxBytes": 102416, "nativePlacementApiVersion": 1, "nativePlacementSnapshotSize": 688, "nativePlacementApiSizeX64": 48, "nativePolicyApiVersion": 1, "nativePolicyFieldCount": 9, "nativePolicySize": 72, "nativePolicySnapshotSize": 1024, "nativePolicyApiSizeX64": 48, "nativePolicyCapability": 2, "definitionSize": 408, "slotRecordSize": 424, "apiSizeX64": 80, "configurationApiSizeX64": 72, "effectiveSlotRecordSize": 440, "testsRun": not args.skip_tests, "artifacts": artifacts}, indent=2) + "\n", encoding="utf-8")
    print(f"BUILD COMPLETE: {dll}\nEVIDENCE: {log}")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print(f"BUILD FAILED: {error}", file=sys.stderr)
        raise SystemExit(1)
