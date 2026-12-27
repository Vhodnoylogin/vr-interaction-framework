"""Build the Either Hand plugin from original records and base-game form references.

The record writer is derived from the MIT Body Pouches
prototype by Vhodnoylogin. No plugin, mesh or texture is copied from a game.
"""
from struct import pack, pack_into

SELF = 0x01000000


def sub(tag, data):
    return pack("<4sH", tag.encode("ascii"), len(data)) + data


def string(tag, value):
    return sub(tag, value.encode("ascii") + b"\x00")


def form(tag, value):
    return sub(tag, pack("<I", value))


def record(tag, form_id, *parts):
    data = b"".join(parts)
    return pack("<4sIIIHHHH", tag.encode("ascii"), len(data), 0, form_id, 0, 0, 44, 0) + data


def plugin(description, next_id, groups):
    count = sum(1 + len(items) for items in groups.values())
    result = record("TES4", 0, sub("HEDR", pack("<fII", 1.70, count, next_id)),
                    string("CNAM", "Vhodnoylogin"), string("SNAM", description),
                    string("MAST", "Skyrim.esm"), sub("DATA", bytes(8)))
    for name, items in groups.items():
        data = b"".join(items)
        result += pack("<4sI4siHHI", b"GRUP", 24+len(data), name.encode("ascii"), 0, 0, 0, 0) + data
    return result


def either_hand():
    statics, weapons = [], []
    for i in range(4):
        key = f"EitherHand{'Left' if i % 2 else 'Right'}{i//2+1}"
        model = SELF | (0x804+i)
        # Safe unloaded fallback. The visible model is selected from the owned
        # source by the adapter. Never copy or distribute the model bytes.
        fallback = r"Weapons\Iron\LongSword.nif"
        first_person = r"Weapons\Iron\1stPersonLongSword.nif"
        statics.append(record("STAT", model, string("EDID", key+"Model"), sub("OBND", bytes(12)),
                              string("MODL", first_person), sub("DNAM", pack("<fI", 90, 0))))
        data = bytearray(100)
        pack_into("<B", data, 0, 1)  # one-handed sword
        pack_into("<ff", data, 4, 1, 1)
        pack_into("<B", data, 12, 0x88)  # non-playable and cannot drop
        pack_into("<BB", data, 25, 255, 1)
        pack_into("<ff", data, 44, 1, 1)
        pack_into("<I", data, 76, 7)  # TwoHanded
        pack_into("<i", data, 88, -1)
        weapons.append(record("WEAP", SELF | (0x800+i), string("EDID", key), sub("OBND", bytes(12)),
                              string("FULL", "Either Hand"), string("MODL", fallback),
                              form("ETYP", 0x13F42+(i % 2)), form("WNAM", model),
                              sub("DATA", pack("<IfH", 0, 0, 0)), sub("DNAM", data),
                              sub("CRDT", bytes(24)), form("VNAM", 2)))
    return plugin("Either Hand for VRIF Player Slots", 0x808, {"STAT": statics, "WEAP": weapons})
