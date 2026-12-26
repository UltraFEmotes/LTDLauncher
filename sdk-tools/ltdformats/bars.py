"""BARS sound archives (Sound/Resource/*.bars.zs): the game's 2003 short sounds, in six files.

Header: "BARS", file size, byte order, version 0x102, the number of sounds; then every sound's id (the CRC32 of its name,
sorted), then two offsets for each: its AMTA (name, loudness, markers) and its BWAV. After that a list of ids that the game
keeps separately (kept as it is). Sounds are aligned to 0x40; two ids may share one BWAV.

About half of the BWAVs are whole sounds. The others are only the beginning ("prefetch") of a file in Sound/Resource/Stream:
the same header with the prefetch flag, the number of samples that are here (+0x0C of a channel) and where they are (+0x34);
the game plays them while it opens the stream. head_of() makes such a beginning; it gives the game's own bytes back for all of
its 946 streams, so a replaced stream gets a fitting beginning, too.

The data part of an AMTA tells the game how loud a sound is: peak, average, two loudness values in dB and a curve, points of
(position, power) 100 ms or more apart, the last one at the sound's end. describe() works them out for a new sound.
"""
import math
import struct
import zlib

from . import bwav, dspadpcm

NONE = 0xFFFFFFFF


class Sound:
    def __init__(self, ident, name, meta, at):
        self.id, self.name, self.meta, self.at = ident, name, meta, at      # at: the key of its BWAV in Bars.waves


class Bars:
    def __init__(self, data: bytes):
        magic, size, bom, self.version, n = struct.unpack_from("<4sIHHI", data, 0)
        if magic != b"BARS" or bom != 0xFEFF or self.version != 0x102:
            raise ValueError("not a BARS file of version 1.2")
        if size != len(data):
            raise ValueError("BARS: the size in the header is %d, the file has %d" % (size, len(data)))
        ids = struct.unpack_from("<%dI" % n, data, 16)
        places = [struct.unpack_from("<II", data, 16 + 4 * n + 8 * i) for i in range(n)]
        at = 16 + 12 * n
        count = struct.unpack_from("<I", data, at)[0]
        self.kept = list(struct.unpack_from("<%dI" % count, data, at + 4))
        starts = sorted({w for _, w in places if w != NONE} | {len(data)})
        self.waves = {a: data[a:b] for a, b in zip(starts, starts[1:])}
        metas = [m for m, _ in places] + [starts[0]]
        if metas[0] != at + 4 + 4 * count or metas != sorted(metas):
            raise ValueError("BARS: the names are not where they are expected")
        self.sounds = []
        for ident, (m, w), end in zip(ids, places, metas[1:]):
            meta = data[m:end]
            if meta[:4] != b"AMTA":
                raise ValueError("BARS: no AMTA at 0x%x" % m)
            text = 0x24 + struct.unpack_from("<I", meta, 0x24)[0]
            name = meta[text:meta.index(b"\0", text)].decode("utf-8")
            if zlib.crc32(name.encode("utf-8")) != ident:
                raise ValueError("BARS: %s does not have the id of its name" % name)
            self.sounds.append(Sound(ident, name, meta, w))

    @classmethod
    def parse(cls, data):
        return cls(data)

    def get(self, name):
        for s in self.sounds:
            if s.name == name:
                return s
        raise KeyError(name)

    def wave(self, name):
        s = self.get(name)
        return None if s.at == NONE else self.waves[s.at]

    def shares(self, name):
        """The other sounds that use the same BWAV."""
        s = self.get(name)
        return [o.name for o in self.sounds if o.at == s.at and o is not s]

    def replace(self, name, data):
        """The sound gets a BWAV of its own; one that shared the old BWAV keeps that."""
        s = self.get(name)
        if s.at != NONE and not self.shares(name):
            self.waves[s.at] = data
        else:
            s.at = max(self.waves, default=0) + 1              # after every other one
            self.waves[s.at] = data

    def describe(self, name, old, new):
        """The loudness data for a sound whose samples (one array per channel) were old and are 
ew."""
        s = self.get(name)
        at = struct.unpack_from("<I", s.meta, 0x10)[0]
        count = struct.unpack_from("<H", s.meta, at + 0x14)[0]
        if struct.unpack_from("<I", s.meta, at)[0] != 0x6F or not count or at + 0x1C + 8 * count > len(s.meta):
            return
        meta, length = bytearray(s.meta), len(new[0])
        before, after = power(old, 0, len(old[0])), power(new, 0, length)
        change = after / before if before else 1.0
        average, loud, loudest = struct.unpack_from("<3f", meta, at + 8)
        db = 10 * math.log10(change) if change > 0 else -90.0
        struct.pack_into("<4f", meta, at + 4, min(1.0, max(dspadpcm.peak(c) for c in new) / 32768), average * math.sqrt(change), loud + db, loudest + db)
        last, value = struct.unpack_from("<If", meta, at + 0x1C + 8 * (count - 1))
        ends = count > 1 and last == len(old[0]) and value == 0      # a sound that loops has no such last point
        parts = count - 1 if ends else count
        for i in range(count):
            a, b = length * i // parts, length * (i + 1) // parts
            struct.pack_into("<If", meta, at + 0x1C + 8 * i, min(a, length), power(new, a, b) if i < parts else 0.0)
        s.meta = bytes(meta)

    def build(self):
        n = len(self.sounds)
        pos = 16 + 12 * n + 4 + 4 * len(self.kept)
        metas = []
        for s in self.sounds:
            metas.append(pos)
            pos += len(s.meta)
        body, where = [], {}
        for key in sorted(self.waves):
            gap = -pos % 0x40
            body.append(b"\0" * gap + self.waves[key])
            where[key] = pos + gap
            pos += gap + len(self.waves[key])
        out = [struct.pack("<4sIHHI", b"BARS", pos, 0xFEFF, self.version, n), struct.pack("<%dI" % n, *(s.id for s in self.sounds))]
        out += [struct.pack("<II", m, where.get(s.at, NONE)) for m, s in zip(metas, self.sounds)]
        out += [struct.pack("<I%dI" % len(self.kept), len(self.kept), *self.kept)] + [s.meta for s in self.sounds] + body
        return b"".join(out)


def power(channels, start, end):
    """The mean square of the samples, full scale being 1."""
    n = (end - start) * len(channels)
    return sum(dspadpcm.squares(c, start, end) for c in channels) / n / 32768 ** 2 if n > 0 else 0.0


def is_head(wave):
    return wave is not None and struct.unpack_from("<H", wave, 0x0C)[0] != 0


def head_of(stream: bytes, like: bytes):
    """The beginning of a stream BWAV, as long as `like` (the beginning the game has for it)."""
    full, old = bwav.Bwav.parse(stream), bwav.Bwav.parse(like)
    n = len(full.channels)
    if n != len(old.channels):
        raise ValueError("%d channel(s), the game's has %d" % (n, len(old.channels)))
    out = bytearray(stream[:0x10 + 0x4C * n])
    struct.pack_into("<H", out, 0x0C, 1)
    for i, c in enumerate(full.channels):
        o = 0x10 + 0x4C * i
        here = min(struct.unpack_from("<I", like, 0x10 + 0x4C * i + 12)[0], c.samples)
        size = (here + 13) // 14 * 8 if c.codec == bwav.DSPADPCM else here * 2
        out += b"\0" * (-len(out) % 0x40)
        struct.pack_into("<I", out, o + 12, here)
        struct.pack_into("<I", out, o + 0x34, len(out))
        out += stream[c.offset:c.offset + size]
    return bytes(out)
