"""Verify manager, SDK, content separation and offline module discovery."""
import ctypes as ct
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

DEV = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DEV/"tools"))
from package_player import archive, packages


class PlayerPackages(unittest.TestCase):
    def test_runtime_discovery(self):
        lib=ct.CDLL(str(BIN/"BodySlots.dll"))
        query=lib.BodySlots_QueryPlayerInterface
        query.argtypes=(ct.c_uint,ct.c_uint)
        query.restype=ct.c_void_p
        self.assertTrue(query(1,32))
        self.assertFalse(query(1,40))
        self.assertFalse(query(2,32))
        h=(ct.c_uint32*2).from_address(query(1,32))
        self.assertEqual(list(h),[32,1])

    def test_installation_tree(self):
        bundles=packages(BIN,DEPS)
        self.assertEqual(set(bundles),{"VRIF-Player-Slots-0.3.0-alpha","VRIF-Player-SDK-0.3.0-alpha"})
        installed={}
        with tempfile.TemporaryDirectory() as work:
            for name,files in bundles.items():
                a,b=[Path(work)/(name+k+".zip") for k in ("-a","-b")]
                self.assertEqual(archive(files,a),archive(files,b))
                if "SDK" in name:
                    self.assertEqual(set(files),{"README.md","LICENSE","examples/player_slot.cpp",
                        "include/body_slots_client.h","include/body_slots_api.h","include/body_slots_player_api.h"})
                    continue
                with zipfile.ZipFile(a) as z:
                    self.assertEqual(len([k for k in z.namelist() if k.endswith(".dll")]),1)
                    for path in z.namelist():
                        lower=path.lower()
                        self.assertNotIn(lower,installed)
                        self.assertFalse(lower.startswith("data/"))
                        self.assertNotIn("vrikslots",lower)
                        self.assertNotIn("autotest",lower)
                        self.assertFalse(lower.endswith((".nif",".pex",".pdb",".ini",".dds")))
                        installed[lower]=name
        self.assertFalse(any(k.endswith(".esp") or "eitherhand" in k for k in installed))
        self.assertIn("skse/plugins/bodyslots.dll",installed)
        self.assertIn("skse/plugins/bodyslots/player-slots.json",installed)
        self.assertFalse(any("bodypouches" in k for k in installed))


if __name__ == "__main__":
    BIN,DEPS=map(lambda s: Path(s).resolve(),sys.argv[1:3])
    unittest.main(argv=[sys.argv[0]],verbosity=2)
