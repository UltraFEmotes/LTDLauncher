"""SARC archives, little-endian (the game's Mals/*.sarc and Pack/*.pack).

Layout: SARC header (0x14), SFAT header (0x0C) and one 16-byte node per file (name hash, 0x01000000 | name offset / 4, data
start, data end; sorted by hash), SFNT header (8) and the names (NUL-terminated, each padded to 4), then the data from the
header's data offset. The writer keeps the original node order, name table and each file's alignment, so an unchanged
archive rebuilds byte for byte and a changed file moves only what follows it.
"""
import struct

HASH_KEY = 0x65


def name_hash(name: str, key: int = HASH_KEY) -> int:
    h = 0
    for b in name.encode("utf-8"):
        h = (h * key + (b if b < 0x80 else b - 0x100)) & 0xFFFFFFFF      # (signed char, as the console's code)
    return h


def _pow2_align(offset: int, cap: int = 0x2000) -> int:
    a = 1
    while a < cap and offset % (a * 2) == 0:
        a *= 2
    return a


class Sarc:
    def __init__(self):
        self.files = []          # [name, bytes, alignment] in node order
        self.key = HASH_KEY
        self.version = 0x100
        self.data_align = 0x100
        self.pad_byte = 0

    @classmethod
    def parse(cls, data: bytes) -> "Sarc":
        s = cls()
        magic, hlen, bom, size, dataoff, ver, _ = struct.unpack_from("<4sHHIIHH", data, 0)
        if magic != b"SARC" or bom != 0xFEFF:
            raise ValueError("not a little-endian SARC")
        s.version = ver
        smagic, shlen, count, key = struct.unpack_from("<4sHHI", data, hlen)
        if smagic != b"SFAT":
            raise ValueError("SARC without SFAT")
        s.key = key
        nodes_at = hlen + shlen
        nodes = [struct.unpack_from("<IIII", data, nodes_at + 16 * i) for i in range(count)]
        sfnt = nodes_at + 16 * count
        if data[sfnt:sfnt + 4] != b"SFNT":
            raise ValueError("SARC without SFNT")
        names_at = sfnt + struct.unpack_from("<H", data, sfnt + 4)[0]
        s.data_align = _pow2_align(dataoff)
        for h, attr, start, end in nodes:
            if not attr >> 24:
                raise ValueError("a SARC file without a name is not supported")
            off = names_at + (attr & 0xFFFF) * 4
            name = data[off:data.index(b"\0", off)].decode("utf-8")
            if name_hash(name, key) != h:
                raise ValueError("SARC name hash mismatch: " + name)
            s.files.append([name, data[dataoff + start:dataoff + end], _pow2_align(dataoff + start)])
        gaps = [data[dataoff + nodes[i][3]:dataoff + nodes[i + 1][2]] for i in range(len(nodes) - 1)]
        s.pad_byte = next((g[0] for g in gaps if g), 0)
        return s

    def names(self):
        return [f[0] for f in self.files]

    def get(self, name: str) -> bytes:
        for f in self.files:
            if f[0] == name:
                return f[1]
        raise KeyError(name)

    def set(self, name: str, data: bytes) -> None:
        for f in self.files:
            if f[0] == name:
                f[1] = bytes(data)
                return
        align = 8
        self.files.append([name, bytes(data), align])
        self.files.sort(key=lambda f: name_hash(f[0], self.key))

    def build(self) -> bytes:
        names = bytearray()
        name_off = []
        for name, _, _ in self.files:
            name_off.append(len(names) // 4)
            names += name.encode("utf-8") + b"\0"
            names += b"\0" * (-len(names) % 4)
        head = 0x14 + 0x0C + 16 * len(self.files) + 8 + len(names)
        dataoff = head + (-head % self.data_align)
        body = bytearray()
        nodes = bytearray()
        for (name, blob, align), noff in zip(self.files, name_off):
            pad = -(dataoff + len(body)) % align
            body += bytes([self.pad_byte]) * pad
            start = len(body)
            body += blob
            nodes += struct.pack("<IIII", name_hash(name, self.key), 0x01000000 | noff, start, len(body))
        total = dataoff + len(body)
        out = bytearray(struct.pack("<4sHHIIHH", b"SARC", 0x14, 0xFEFF, total, dataoff, self.version, 0))
        out += struct.pack("<4sHHI", b"SFAT", 0x0C, len(self.files), self.key)
        out += nodes
        out += struct.pack("<4sHH", b"SFNT", 8, 0)
        out += names
        out += b"\0" * (dataoff - len(out))
        out += body
        return bytes(out)
