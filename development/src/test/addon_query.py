import ctypes as ct
import sys
from pathlib import Path

class PluginInfo(ct.Structure):
    _fields_ = [("info_version", ct.c_uint32), ("name", ct.c_char_p), ("version", ct.c_uint32)]

def probe(path, expected):
    dll = ct.CDLL(str(path.resolve()))
    query = dll.SKSEPlugin_Query
    query.argtypes = [ct.c_void_p, ct.POINTER(PluginInfo)]
    query.restype = ct.c_bool
    for packed, editor, allowed in ((0x010400F1,0,True),(0x010400F0,0,False),(0x010400F1,1,False),(0x01050610,0,False)):
        request = (ct.c_uint32*24)(0x020000C0, packed, 0, editor)
        info = PluginInfo()
        result = query(ct.byref(request),ct.byref(info))
        if info.name != expected.encode() or info.info_version != 1 or not info.version or result != allowed:
            raise RuntimeError(f"{path.name}: SKSEQuery 0x{packed:x} editor={editor}, got {result}, expected {allowed}")
    print("PASS", path.name, "SKSEVR query and edition guards")

if __name__ == "__main__":
    probe(Path(sys.argv[1])/"EitherHand.dll","EitherHand")
