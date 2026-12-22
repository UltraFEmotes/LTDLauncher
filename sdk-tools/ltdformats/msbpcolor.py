"""The colour table of a message project (project.msbp): CLR1 (count, then RGBA bytes per colour) and CLB1 (the colour
names, in the same label hash table as an MSBT's LBL1). The game's own table has one colour, "Highlight" (210, 110, 0):
the orange of {{Color:0000}}; {{Color:ffff}} goes back to the text's own colour.

add() appends colours (reusing an equal one) and rebuild() writes the project back with every other section as it was."""
import struct


def _sections(data):
    if data[:8] != b"MsgPrjBn":
        raise ValueError("not an MSBP file")
    count = struct.unpack_from("<H", data, 0x0E)[0]
    pos, out = 0x20, []
    for _ in range(count):
        magic = data[pos:pos + 4].decode("ascii")
        size = struct.unpack_from("<I", data, pos + 4)[0]
        out.append([magic, data[pos + 16:pos + 16 + size]])
        pos += 16 + size
        pos += -pos % 16
    return out


def _label_hash(name, buckets):
    h = 0
    for b in name.encode("utf-8"):
        h = (h * 0x492 + b) & 0xFFFFFFFF
    return h % buckets


class ColorTable:
    def __init__(self, data: bytes):
        self.header = data[:0x20]
        self.sections = _sections(data)
        clr = self._get("CLR1")
        n = struct.unpack_from("<I", clr, 0)[0]
        self.colors = [tuple(clr[4 + 4 * i:8 + 4 * i]) for i in range(n)]
        self.names = {}
        clb = self._get("CLB1")
        self.buckets = struct.unpack_from("<I", clb, 0)[0]
        for b in range(self.buckets):
            cnt, off = struct.unpack_from("<II", clb, 4 + 8 * b)
            for _ in range(cnt):
                ln = clb[off]
                name = clb[off + 1:off + 1 + ln].decode("utf-8")
                self.names[struct.unpack_from("<I", clb, off + 1 + ln)[0]] = name
                off += 1 + ln + 4

    def _get(self, magic):
        for m, body in self.sections:
            if m == magic:
                return body
        raise ValueError("this project has no %s section" % magic)

    def add(self, rgba, name=None):
        """Index of the colour (r, g, b, a), added when it is new."""
        rgba = tuple(rgba)
        if rgba in self.colors:
            return self.colors.index(rgba)
        if len(self.colors) >= 0xFFFF:
            raise ValueError("too many colours")
        self.colors.append(rgba)
        i = len(self.colors) - 1
        self.names[i] = name or "LTDSDK_%02x%02x%02x%02x" % rgba
        return i

    def rebuild(self) -> bytes:
        clr = struct.pack("<I", len(self.colors)) + b"".join(bytes(c) for c in self.colors)
        buckets = [[] for _ in range(self.buckets)]
        for i, name in sorted(self.names.items()):
            buckets[_label_hash(name, self.buckets)].append((name, i))
        head = bytearray(struct.pack("<I", self.buckets))
        body, off = bytearray(), 4 + 8 * self.buckets
        for entries in buckets:
            head += struct.pack("<II", len(entries), off + len(body))
            for name, i in entries:
                raw = name.encode("utf-8")
                body += bytes([len(raw)]) + raw + struct.pack("<I", i)
        clb = bytes(head + body)
        out = bytearray()
        for magic, data in self.sections:
            data = clr if magic == "CLR1" else clb if magic == "CLB1" else data
            out += magic.encode("ascii") + struct.pack("<I", len(data)) + b"\0" * 8 + data
            out += b"\xab" * (-len(out) % 16)
        head = bytearray(self.header)
        struct.pack_into("<I", head, 0x12, 0x20 + len(out))
        return bytes(head) + bytes(out)


def parse_hex(text):
    """'#3060ff' or '#3060ff80' -> (r, g, b, a)."""
    t = text.lstrip("#")
    if len(t) not in (6, 8):
        raise ValueError("a colour is #RRGGBB or #RRGGBBAA, not %r" % text)
    v = bytes.fromhex(t)
    return tuple(v) + ((255,) if len(v) == 3 else ())
