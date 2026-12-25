"""The game's fonts (Font/Font.Nin_NX_NVN.bfarc.zs and the CN / KR / TW archives: SARC holding scft/*.bfotf / *.bfttf).
Each is an OpenType / TrueType font behind an 8-byte header, XOR-scrambled with a 4-byte key: the key is the font's first
4 bytes XOR its known sfnt version ('OTTO' or 0x00010000), the header's second word is the size (big-endian) XOR the key.
decode() gives the plain font, which Windows and WPF can load. For local use from your own dump only."""
import struct

SFNT = (b"OTTO", b"\x00\x01\x00\x00", b"true")


def decode(data: bytes) -> bytes:
    for magic in SFNT:
        key = bytes(a ^ b for a, b in zip(data[8:12], magic))
        size = struct.unpack(">I", bytes(a ^ b for a, b in zip(data[4:8], key)))[0]
        if size == len(data) - 8:
            body = data[8:]
            k = key * (len(body) // 4 + 1)
            return bytes(a ^ b for a, b in zip(body, k))
    raise ValueError("not a scrambled game font")


def extension(plain: bytes) -> str:
    return ".otf" if plain[:4] == b"OTTO" else ".ttf"


HEAD = 0x7F9A0218                                  # what the scrambled header's first word is once unscrambled


def encode(plain: bytes) -> bytes:
    """A plain .ttf / .otf as the game stores its own."""
    if plain[:4] not in SFNT[:2]:
        raise ValueError("not a TrueType or OpenType font (.ttf, .otf)" + (": a collection (.ttc) holds several, take one out of it" if plain[:4] == b"ttcf" else ""))
    plain += b"\0" * (-len(plain) % 4)
    key = 0xA6018502
    words = struct.unpack(">%dI" % (len(plain) // 4), plain)
    return struct.pack(">2I", HEAD ^ key, len(plain) ^ key) + struct.pack(">%dI" % len(words), *(w ^ key for w in words))


def letters(plain: bytes) -> set:
    """The characters a plain font has (its Unicode tables of the kinds 4 and 12)."""
    tables = {plain[12 + 16 * i:16 + 16 * i]: struct.unpack_from(">2I", plain, 20 + 16 * i) for i in range(struct.unpack_from(">H", plain, 4)[0])}
    if b"cmap" not in tables:
        return set()
    at, out = tables[b"cmap"][0], set()
    for i in range(struct.unpack_from(">H", plain, at + 2)[0]):
        platform, _, offset = struct.unpack_from(">2HI", plain, at + 4 + 8 * i)
        t = at + offset
        kind = struct.unpack_from(">H", plain, t)[0]
        if platform not in (0, 3):
            continue
        if kind == 4:
            n = struct.unpack_from(">H", plain, t + 6)[0] // 2
            ends = struct.unpack_from(">%dH" % n, plain, t + 14)
            starts = struct.unpack_from(">%dH" % n, plain, t + 16 + 2 * n)
            for a, b in zip(starts, ends):
                if a <= b and a != 0xFFFF:
                    out.update(range(a, min(b, 0xFFFE) + 1))
        elif kind == 12:
            for g in range(struct.unpack_from(">I", plain, t + 12)[0]):
                a, b, _ = struct.unpack_from(">3I", plain, t + 16 + 12 * g)
                if b < 0x110000:
                    out.update(range(a, b + 1))
    return out


class Chain:
    """fcpx/*.bfcpx: fonts behind each other; a letter comes from the first one that has it. Offsets count from 0x18. An entry is
    {0, scale, 0, name, 4, 1.0, 0, 0, how many ranges, ranges}: with ranges (first, last), the font only gives those characters."""
    def __init__(self, data):
        if data[:4] != b"FCPX" or struct.unpack_from("<2I", data, 0x14) != (4, 1):
            raise ValueError("not a font list (FCPX) the SDK knows")
        self.head = bytes(data[:0x38])
        count, first = struct.unpack_from("<2I", data, 0x24)
        self.fonts = []
        for i in range(count):
            w = struct.unpack_from("<10I", data, 0x18 + first + 40 * i)
            name = data[0x18 + w[3]:data.index(b"\0", 0x18 + w[3])].decode("ascii")
            self.fonts.append([name, list(struct.unpack_from("<%dI" % (2 * w[8]), data, 0x18 + w[9])), w])

    def add(self, name, like, scale=1.0, ranges=()):
        """One more font, before the one called `like`."""
        at = next(i for i, x in enumerate(self.fonts) if x[0] == like)
        w = list(self.fonts[at][2])
        w[1] = struct.unpack("<I", struct.pack("<f", scale))[0]
        self.fonts.insert(at, [name, list(ranges), tuple(w)])

    def build(self):
        at = 0x20 + 40 * len(self.fonts)                       # ranges, then names, both behind the entries
        ranges, names, rows = b"", b"", []
        whole = sum(4 * len(r) for _, r, _ in self.fonts)
        for name, r, w in self.fonts:
            w = list(w)
            w[8], w[9] = len(r) // 2, at + len(ranges) if r else at + whole
            ranges += struct.pack("<%dI" % len(r), *r)
            w[3] = at + whole + len(names)
            names += name.encode("ascii") + b"\0"
            names += b"\0" * (-len(names) % 4)
            rows.append(struct.pack("<10I", *w))
        out = bytearray(self.head + b"".join(rows) + ranges + names)
        struct.pack_into("<I", out, 0x0C, len(out))
        struct.pack_into("<2I", out, 0x24, len(self.fonts), 0x20)
        return bytes(out)
