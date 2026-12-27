"""Verify ESP layout, content separation and offline module discovery."""
import ctypes as ct
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zipfile

DEV = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DEV/"tools"))
from player_records import either_hand, SELF
from package_player import archive, packages


def read_record(blob, pos):
    name, size, flags, form, _, _, version, _ = struct.unpack_from("<4sIIIHHHH", blob, pos)
    if version != 44 or flags or len(blob) < pos+24+size:
        raise ValueError("invalid record")
    pos += 24
    fields, end = {}, pos+size
    while pos < end:
        key, n = struct.unpack_from("<4sH", blob, pos)
        pos += 6
        if pos+n > end:
            raise ValueError("invalid subrecord")
        fields.setdefault(key, []).append(blob[pos:pos+n])
        pos += n
    return end, name, form, fields


def parse(blob):
    pos, kind, ident, header = read_record(blob, 0)
    if (kind,ident,header[b"MAST"]) != (b"TES4",0,[b"Skyrim.esm\x00"]):
        raise ValueError("unexpected master")
    version, count, next_id = struct.unpack("<fII",header[b"HEDR"][0])
    groups = 0
    result = {}
    while pos < len(blob):
        name,size,tag,level,_,_,_ = struct.unpack_from("<4sI4siHHI",blob,pos)
        if name!=b"GRUP" or level or size<=24 or pos+size>len(blob):
            raise ValueError("invalid group")
        groups += 1
        end=pos+size
        pos+=24
        while pos<end:
            pos,k,form,fields=read_record(blob,pos)
            if pos>end or k!=tag or form>>24!=1 or form in result:
                raise ValueError("invalid ownership")
            result[form]=(k,fields)
    if count!=groups+len(result) or next_id!=(max(result)&0xFFFFFF)+1 or abs(version-1.7)>.0001:
        raise ValueError("invalid HEDR")
    return result


def u32(value):
    return struct.unpack("<I", value)[0]


class PluginData(unittest.TestCase):
    def test_private_hand_records(self):
        rows=parse(either_hand())
        self.assertEqual(len(rows),8)
        for i in range(4):
            tag,weapon=rows[SELF+0x800+i]
            self.assertEqual(tag,b"WEAP")
            self.assertEqual(u32(weapon[b"ETYP"][0]),0x13F42+i%2)
            tag, first_person = rows[u32(weapon[b"WNAM"][0])]
            self.assertEqual(tag,b"STAT")
            self.assertEqual(first_person[b"MODL"],[b"Weapons\\Iron\\1stPersonLongSword.nif\0"])
            self.assertEqual(weapon[b"MODL"],[b"Weapons\\Iron\\LongSword.nif\0"])
            self.assertEqual(struct.unpack("<IfH",weapon[b"DATA"][0]),(0,0.,0))
            self.assertEqual(len(weapon[b"DNAM"][0]),100)
            self.assertEqual(weapon[b"DNAM"][0][12],0x88)
        self.assertNotIn(b"vrik",either_hand().lower())

    def test_truncated_rejected(self):
        with self.assertRaises(ValueError): parse(either_hand()[:-1])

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
        data=(BIN/"EitherHand.dll").read_bytes()
        self.assertIn(b"BodySlots_QueryPlayerInterface",data)
        self.assertNotIn(b"BodySlots_QueryStockGrabInterface",data)
        self.assertNotIn(b"vrikslots.ini",data)
        self.assertNotIn(b"higgs_vr.dll",data)
        self.assertNotIn(b"RegisterSlot(",(DEV/"addons/either-hand/plugin.cpp").read_bytes())

    def test_installation_tree(self):
        bundles=packages(BIN,DEPS)
        self.assertEqual(len(bundles),3)
        installed={}
        with tempfile.TemporaryDirectory() as work:
            for name,files in bundles.items():
                a,b=[Path(work)/(name+k+".zip") for k in ("-a","-b")]
                self.assertEqual(archive(files,a),archive(files,b))
                if "SDK" in name: continue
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
        self.assertEqual({k for k in installed if k.endswith(".esp")},{"eitherhand.esp"})
        self.assertIn("skse/plugins/bodyslots/player-slots.json",installed)
        self.assertFalse(any("bodypouches" in k for k in installed))


if __name__ == "__main__":
    BIN,DEPS=map(lambda s: Path(s).resolve(),sys.argv[1:3])
    unittest.main(argv=[sys.argv[0]],verbosity=2)
