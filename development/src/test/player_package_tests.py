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
    def test_packager_rejects_incomplete_binary(self):
        # Older builds still support the original Player v1 clients, but
        # should not be bundled with this build's receipt documentation.
        with tempfile.TemporaryDirectory() as tmp:
            previous=Path(tmp)
            image=(BIN/"BodySlots.dll").read_bytes()
            for symbol in (b"BodySlots_CopyPlayerReceipts", b"BodySlots_QueryPlayerInputInterface"):
                with self.subTest(symbol=symbol):
                    (previous/"BodySlots.dll").write_bytes(image.replace(symbol,bytes(len(symbol))))
                    self.assertRaises(ValueError,packages,previous,DEPS)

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

    def test_optional_input_discovery(self):
        lib=ct.CDLL(str(BIN/"BodySlots.dll"))
        query=lib.BodySlots_QueryPlayerInputInterface
        query.argtypes=(ct.c_uint,ct.c_uint)
        query.restype=ct.c_void_p
        self.assertFalse(query(1,32))
        self.assertFalse(query(0,16))
        self.assertFalse(query(2,16))
        self.assertTrue(query(1,16))
        self.assertEqual(list((ct.c_uint32*2).from_address(query(1,16))), [16,1])

    def test_receipts_before_first_frame(self):
        lib=ct.CDLL(str(BIN/"BodySlots.dll"))
        copy=lib.BodySlots_CopyPlayerReceipts
        copy.argtypes=(ct.c_void_p,)
        copy.restype=ct.c_uint32
        self.assertEqual(copy(None),1)
        # Two 32-bit header words, three 64-bit stamps, two 88-byte records.
        size=208
        for length,version in ((0,1),(200,1),(216,1),(size,2),(size,1)):
            with self.subTest(length=length,version=version):
                buf=(ct.c_uint64*(size//8+2))()
                ct.memset(buf,0xA5,ct.sizeof(buf))
                ptr=ct.addressof(buf)+8
                (ct.c_uint32*2).from_address(ptr)[:]=[length,version]
                before=bytes(buf)
                if length!=size or version!=1:
                    self.assertEqual(copy(ptr),1)  # InvalidArgument
                    self.assertEqual(bytes(buf),before)
                else:
                    self.assertEqual(copy(ptr),8)  # Unavailable, no live frame
                    self.assertEqual(bytes(buf),before[:16]+bytes(size-8)+before[-8:])

    def test_installation_tree(self):
        bundles=packages(BIN,DEPS)
        self.assertEqual(set(bundles),{"VRIF-Player-Slots-0.4.0-alpha.1","VRIF-Player-SDK-0.4.0-alpha.1"})
        installed={}
        with tempfile.TemporaryDirectory() as work:
            for name,files in bundles.items():
                a,b=[Path(work)/(name+k+".zip") for k in ("-a","-b")]
                self.assertEqual(archive(files,a),archive(files,b))
                if "SDK" in name:
                    self.assertEqual(set(files),{"README.md","LICENSE","examples/player_slot.cpp",
                        "include/body_slots_client.h","include/body_slots_api.h","include/body_slots_player_api.h",
                        "examples/player_input.cpp","include/body_slots_input_client.h","include/body_slots_player_input_api.h"})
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
        self.assertIn("skse/plugins/bodyslots/player-controls.json",installed)
        self.assertIn("docs/vrif-player-slots/examples/player-controls.json",installed)
        self.assertFalse(any("bodypouches" in k for k in installed))


if __name__ == "__main__":
    BIN,DEPS=map(lambda s: Path(s).resolve(),sys.argv[1:3])
    unittest.main(argv=[sys.argv[0]],verbosity=2)
