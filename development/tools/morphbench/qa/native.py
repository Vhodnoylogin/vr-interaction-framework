"""Compare MorphBench settings with the actual game configuration loader."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import math
import subprocess
import zipfile


def verify_archive(directory):
    names = ["player-slots.json", "player-controls.json"]
    prefix = "SKSE/Plugins/BodySlots/"
    with zipfile.ZipFile(directory / "VRIF-Player-Slots.zip") as z:
        if sorted(z.namelist()) != sorted(prefix + f for f in names):
            raise ValueError("Expected only the layout and controls files")
        for name in names:
            if z.read(prefix + name) != (directory / name).read_bytes():
                raise ValueError(f"MO2 ZIP and {name} differ")


def check(executable, node, exports=None):
    if exports:
        verify_archive(exports)
        pair = json.loads(subprocess.check_output([node, Path(__file__).with_name("controls.cjs"), "--exports", exports]))
        compare(executable, [pair["layout"]])
        compare_controls(executable, [pair["controls"]])
        print("PASS MorphBench downloads, ZIP, paired reimport and native loader")
        return
    subprocess.run([node, Path(__file__).with_name("scene.cjs")], check=True)
    cases = json.loads(subprocess.check_output([node, Path(__file__).with_name("check.cjs"), "--cases"]))
    compare(executable, cases)
    controls = json.loads(subprocess.check_output([node, Path(__file__).with_name("controls.cjs"), "--cases"]))
    compare_controls(executable, controls)


def compare_controls(executable, cases):
    with TemporaryDirectory(prefix="vrif-buttons-") as tmp:
        document = Path(tmp) / "player-controls.json"
        for i, row in enumerate(cases):
            document.write_bytes(row["text"].encode("utf-8"))
            result = subprocess.run([executable, "--read-controls", document], capture_output=True)
            if not row["valid"]:
                if result.returncode != 1 or not result.stderr.startswith(b"FAIL "):
                    raise ValueError(f"controls {i} expected rejection of {row['text'][:100]!r}")
                continue
            if result.returncode:
                raise ValueError(f"controls {i} failed: {result.stderr[:160]!r}")
            language, *lines = result.stdout.decode("ascii").splitlines()
            bindings = dict(line.split(" ", 1) for line in lines)
            if len(bindings) != len(lines) or dict(language=language, bindings=bindings) != row["expected"]:
                raise ValueError(f"controls {i} had different effective actions or timing")
    print(f"PASS {len(cases)} controls documents against ParseControls")


def compare(executable, cases):
    slots = 0
    with TemporaryDirectory(prefix="vrif-editor-") as tmp:
        document = Path(tmp) / "player-slots.json"
        for i, row in enumerate(cases):
            document.write_bytes(row["text"].encode("utf-8"))
            result = subprocess.run([executable, document], capture_output=True)
            if not row["valid"]:
                if result.returncode != 1 or not result.stderr.startswith(b"FAIL "):
                    raise ValueError(f"case {i} expected controlled rejection, got {result.returncode}")
                continue
            if result.returncode:
                raise ValueError(f"case {i} failed: {result.stderr[:160]!r}")
            lines = result.stdout.decode("ascii").splitlines()
            expected = row["expected"]
            if len(lines) != len(expected)+1 or lines[-1] != f"PASS {len(expected)} player definitions":
                raise ValueError(f"case {i} wrong result count")
            for values, line in zip(expected, lines):
                key, _, x, y, z, _, radius = line.split()
                if key != values[0] or not all(math.isclose(float(got), want, abs_tol=.00005)
                                               for got, want in zip((x,y,z,radius),values[1:])):
                    raise ValueError(f"case {i} transform {line} vs {values}")
                slots += 1
    print(f"PASS {len(cases)} native/editor documents, {slots} transformed slots")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("executable", type=Path, help="VRIF player_tests")
    cli.add_argument("node", nargs="?", default="node", help="Node.js 24 or newer")
    cli.add_argument("--exports", type=Path, help="Verify three downloads from the same editor snapshot")
    args = cli.parse_args()
    check(args.executable.resolve(), args.node, args.exports)
