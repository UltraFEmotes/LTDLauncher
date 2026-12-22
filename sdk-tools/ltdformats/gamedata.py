"""The game's saves (Mii.sav, Player.sav, Map.sav): Nintendo's "game data" format, read with the field list
GameData/GameDataList.Product.100.byml.zs (each field: hash, type, array size, which save file; the names are not in it).

Layout: u32 magic 0x01020304, u32 version, u32 offset of the data area; from 0x20 a table of (u32 hash, u32 value) up to
the data area (small types inline, everything else an offset into the data area). In the data area:
  Bool/Int/UInt/Enum arrays: count, then the values (bools: bits, 32 a word);  Int64/UInt64 arrays: count, 8-byte values;
  WString32/64 arrays: count, 64 / 128 bytes each (UTF-16);  String64 arrays: count, 64 bytes each;
  Binary arrays: count, then per element its u32 size and its bytes (stride 4 + size);  WString32/64, Binary, UInt64: the value itself.
Every field has a fixed size, so changes are written in place and the file never changes size.

A Mii is a slot (0..69) of every field whose array has exactly 70 entries (names, flags, ids, ...) and of the 70-entry
binary records (its appearance: 152 bytes starting with its 16-byte create id and its UTF-16 name; and its state).
Larger tables (relationships 70x69, histories) are not per-slot and are never copied.
"""
import struct

SLOTS = 70
MAGIC = 0x01020304
WIDTH = {"IntArray": 4, "UIntArray": 4, "EnumArray": 4, "FloatArray": 4, "Int64Array": 8, "UInt64Array": 8,
         "WString32Array": 64, "WString64Array": 128, "String64Array": 64}
INLINE = ("Bool", "Int", "UInt", "Float", "Enum")


class FieldList:
    def __init__(self, gamedatalist_root):
        self.fields = {}
        for t, entries in gamedatalist_root["Data"].items():
            for e in entries:
                self.fields[int(e["Hash"])] = (t, e)


class Save:
    def __init__(self, data: bytes, fields: FieldList):
        if struct.unpack_from("<I", data, 0)[0] != MAGIC:
            raise ValueError("not a game data save")
        self.data = bytearray(data)
        self.fields = fields
        end = struct.unpack_from("<I", data, 8)[0]
        self.table = {}                                       # hash -> (type, value, entry)
        for o in range(0x20, end, 8):
            h, v = struct.unpack_from("<II", data, o)
            if h in fields.fields:
                t, e = fields.fields[h]
                self.table[h] = (t, v, e)

    def build(self) -> bytes:
        return bytes(self.data)

    # ------------------------------------------------------------ per-slot access
    def slot_fields(self):
        """(hash, type, offset, element width) of every field with one entry per Mii slot."""
        out = []
        for h, (t, v, e) in self.table.items():
            if t in INLINE or t in ("WString32", "WString64", "Binary", "UInt64", "Int64", "Struct"):
                continue
            n = struct.unpack_from("<I", self.data, v)[0]
            if n != SLOTS:
                continue
            if t == "BinaryArray":
                out.append((h, t, v, struct.unpack_from("<I", self.data, v + 4)[0]))
            elif t == "BoolArray" or t in WIDTH:
                out.append((h, t, v, WIDTH.get(t, 0)))
        return sorted(out)

    def get_slot(self, h, slot):
        t, v, _ = self.table[h]
        if t == "BoolArray":
            w = struct.unpack_from("<I", self.data, v + 4 + (slot // 32) * 4)[0]
            return (w >> (slot % 32)) & 1
        if t == "BinaryArray":
            size = struct.unpack_from("<I", self.data, v + 4)[0]
            at = v + 4 + slot * (4 + size) + 4
            return bytes(self.data[at:at + size])
        w = WIDTH[t]
        return bytes(self.data[v + 4 + slot * w:v + 4 + (slot + 1) * w])

    def set_slot(self, h, slot, value):
        t, v, _ = self.table[h]
        if t == "BoolArray":
            at = v + 4 + (slot // 32) * 4
            w = struct.unpack_from("<I", self.data, at)[0]
            w = (w | (1 << (slot % 32))) if value else (w & ~(1 << (slot % 32)))
            struct.pack_into("<I", self.data, at, w)
            return
        if t == "BinaryArray":
            size = struct.unpack_from("<I", self.data, v + 4)[0]
            if len(value) != size:
                raise ValueError("field %08x: %d bytes, the save holds %d" % (h, len(value), size))
            at = v + 4 + slot * (4 + size)
            struct.pack_into("<I", self.data, at, size)
            self.data[at + 4:at + 4 + size] = value
            return
        w = WIDTH[t]
        if len(value) != w:
            raise ValueError("field %08x: %d bytes, the save holds %d" % (h, len(value), w))
        self.data[v + 4 + slot * w:v + 4 + (slot + 1) * w] = value

    def slot_record(self, slot):
        """Every per-slot value of a slot: {hash: value} (bytes, or 0/1 for flags)."""
        return {h: self.get_slot(h, slot) for h, _, _, _ in self.slot_fields()}

    def put_record(self, slot, record):
        for h, value in record.items():
            if h in self.table:
                self.set_slot(h, slot, value)
