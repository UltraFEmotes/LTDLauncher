"""RESTBL resource size table (System/Resource/ResourceSizeTable.Product.100.Nin_NX_NVN.rsizetable.zs).

The game reserves memory for a file from this table: entry = CRC32 of the file's romfs path without '.zs', or, where two
paths collide, the full path. A mod whose file grows must raise its entry, or the game may fail to load it.
Layout: "RESTBL", u32 version, u32 path length (160), u32 CRC entry count, u32 name entry count, then sorted
(u32 crc, u32 size) pairs, then (char path[160], u32 size) entries.
"""
import struct
import zlib


def path_key(romfs_path: str) -> str:
    p = romfs_path.replace("\\", "/").lstrip("/")
    return p[:-3] if p.endswith(".zs") else p


class Restbl:
    def __init__(self):
        self.version, self.name_len = 1, 160
        self.crcs = {}    # crc -> size
        self.names = {}   # path -> size

    @classmethod
    def parse(cls, data: bytes) -> "Restbl":
        if data[:6] != b"RESTBL":
            raise ValueError("not a RESTBL file")
        t = cls()
        t.version, t.name_len, nc, nn = struct.unpack_from("<IIII", data, 6)
        pos = 22
        for _ in range(nc):
            c, s = struct.unpack_from("<II", data, pos)
            t.crcs[c] = s
            pos += 8
        for _ in range(nn):
            name = data[pos:pos + t.name_len].split(b"\0", 1)[0].decode("utf-8")
            t.names[name] = struct.unpack_from("<I", data, pos + t.name_len)[0]
            pos += t.name_len + 4
        return t

    def build(self) -> bytes:
        out = bytearray(b"RESTBL" + struct.pack("<IIII", self.version, self.name_len, len(self.crcs), len(self.names)))
        for c in sorted(self.crcs):
            out += struct.pack("<II", c, self.crcs[c])
        for n in sorted(self.names, key=lambda s: s.encode()):
            out += n.encode().ljust(self.name_len, b"\0") + struct.pack("<I", self.names[n])
        return bytes(out)

    def get(self, romfs_path):
        k = path_key(romfs_path)
        if k in self.names:
            return self.names[k]
        return self.crcs.get(zlib.crc32(k.encode()))

    def set(self, romfs_path, size):
        k = path_key(romfs_path)
        if k in self.names:
            self.names[k] = size
        else:
            self.crcs[zlib.crc32(k.encode())] = size
