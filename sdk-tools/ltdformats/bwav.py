"""BWAV streamed audio (Sound/Resource/Stream/*.bwav): the game's music, ambience and long effects.

Header: "BWAV", byte order, version 1, a CRC32 (of what is not known: the SDK keeps the original value), a prefetch flag
and the channel count; then 0x4C bytes per channel: codec (0 PCM16, 1 DSP-ADPCM), pan, sample rate, sample counts, the
16 DSP coefficients, data offsets, a 1, loop end (0xFFFFFFFF: it does not loop), loop start and the initial predictor/history. Channel data is
aligned to 0x40. 1623 of the game's 1625 stream channels are DSP-ADPCM. The stream player plays them as DSP-ADPCM
whatever the codec field says (a PCM16 stream came out as clipped noise, 18 Dec 2026), so import encodes DSP-ADPCM
(with_adpcm, native/ltdaudio.c). The loop context (ps, hist1, hist2) is the header of the frame holding the loop start
and the two decoded samples before it (checked against the game's files). with_pcm() is kept for experiments only.
"""
import array
import struct

PCM16, DSPADPCM = 0, 1
NO_LOOP = 0xFFFFFFFF


class Channel:
    def __init__(self, d, i):
        o = 0x10 + 0x4C * i
        self.codec, self.pan, self.rate, self.samples, _ = struct.unpack_from("<HHIII", d, o)
        self.coefs = struct.unpack_from("<16h", d, o + 0x10)
        self.offset, _, _, self.loop_end, self.loop_start = struct.unpack_from("<IIIII", d, o + 0x30)
        self.loops = self.loop_end != NO_LOOP
        self.ps, self.hist1, self.hist2 = struct.unpack_from("<Hhh", d, o + 0x44)


class Bwav:
    def __init__(self, data: bytes):
        if data[:4] != b"BWAV" or struct.unpack_from("<H", data, 4)[0] != 0xFEFF:
            raise ValueError("not a little-endian BWAV file")
        self.data = data
        self.version, self.crc, self.prefetch, n = struct.unpack_from("<HIHH", data, 6)
        self.channels = [Channel(data, i) for i in range(n)]

    @classmethod
    def parse(cls, data):
        return cls(data)

    @property
    def rate(self):
        return self.channels[0].rate

    @property
    def samples(self):
        return self.channels[0].samples

    def describe(self):
        c = self.channels[0]
        loop = "loop %.2f-%.2f s" % (c.loop_start / c.rate, c.loop_end / c.rate) if c.loops else "no loop"
        codec = {PCM16: "PCM16", DSPADPCM: "DSP-ADPCM"}.get(c.codec, "codec %d" % c.codec)
        return "%6.1f s  %d ch  %5d Hz  %-9s %s" % (c.samples / c.rate, len(self.channels), c.rate, codec, loop)

    def decode(self):
        """One array('h') of samples per channel."""
        return [self._decode(c) for c in self.channels]

    def _decode(self, c):
        d = self.data
        if c.codec == PCM16:
            out = array.array("h")
            out.frombytes(d[c.offset:c.offset + 2 * c.samples])
            return out
        if c.codec != DSPADPCM:
            raise ValueError("unsupported BWAV codec %d" % c.codec)
        coefs = c.coefs
        try:
            from . import dspadpcm
            return dspadpcm.decode(bytes(d[c.offset:c.offset + (c.samples + 13) // 14 * 8]), c.samples, coefs, c.hist1, c.hist2)
        except SystemExit:
            pass                                             # no compiler here: the same in Python, slowly
        out = array.array("h", bytes(2 * c.samples))
        h1, h2 = c.hist1, c.hist2
        pos, n, frame = c.offset, 0, 0
        total = c.samples
        while n < total:
            head = d[pos]
            scale = 1 << (head & 15)
            c1, c2 = coefs[(head >> 4) * 2], coefs[(head >> 4) * 2 + 1]
            for k in range(14):
                if n >= total:
                    break
                byte = d[pos + 1 + (k >> 1)]
                nib = (byte >> 4) if not k & 1 else byte & 15
                if nib >= 8:
                    nib -= 16
                s = ((nib * scale) << 11) + 1024 + c1 * h1 + c2 * h2
                s >>= 11
                s = -32768 if s < -32768 else 32767 if s > 32767 else s
                out[n] = s
                h2, h1 = h1, s
                n += 1
            pos += 8
        return out

    def with_pcm(self, channels, rate, loop=None):
        """A new BWAV with this one's channel layout (pans), the given samples as PCM16, and loop = (start, end) or None
        (None: loop the whole track when the original loops)."""
        if len(channels) != len(self.channels):
            raise ValueError("%d channel(s) given, the game's file has %d" % (len(channels), len(self.channels)))
        n = len(channels[0])
        if any(len(c) != n for c in channels):
            raise ValueError("channels of different lengths")
        looped = any(c.loops for c in self.channels)
        start, end = loop if loop else (0, n)
        if not 0 <= start < end <= n:
            raise ValueError("bad loop points %r for %d samples" % (loop, n))
        nch = len(channels)
        head = bytearray(b"BWAV" + struct.pack("<HHIHH", 0xFEFF, self.version, self.crc, 0, nch))
        offsets, pos = [], 0x10 + 0x4C * nch
        for _ in range(nch):
            pos += -pos % 0x40
            offsets.append(pos)
            pos += 2 * n
        for i, (ch, off) in enumerate(zip(self.channels, offsets)):
            head += struct.pack("<HHIII", PCM16, ch.pan, rate, n, n) + b"\0" * 32
            head += struct.pack("<IIIII", off, off, 1, end if looped or loop else NO_LOOP, start) + struct.pack("<Hhh", 0, 0, 0) + b"\0\0"
        out = bytearray(head)
        for c, off in zip(channels, offsets):
            out += b"\0" * (off - len(out))
            out += array.array("h", c).tobytes()
        return bytes(out)


def with_adpcm(original, channels, rate, loop=None):
    """A new BWAV in the game's own codec (DSP-ADPCM), with original's channel layout (pans, version, CRC field) and
    loop = (start, end) in samples, or None: the whole track, when the original loops."""
    from . import dspadpcm
    if len(channels) != len(original.channels):
        raise ValueError("%d channel(s) given, the game's file has %d" % (len(channels), len(original.channels)))
    n = len(channels[0])
    if any(len(c) != n for c in channels):
        raise ValueError("channels of different lengths")
    looped = any(c.loops for c in original.channels) or loop is not None
    start, end = loop if loop else (0, n)
    if not 0 <= start < end <= n:
        raise ValueError("bad loop points %r for %d samples" % (loop, n))
    encoded = [dspadpcm.encode(c) for c in channels]
    nch = len(channels)
    offsets, pos = [], 0x10 + 0x4C * nch
    for frames, _, _ in encoded:
        pos += -pos % 0x40
        offsets.append(pos)
        pos += len(frames)
    head = bytearray(b"BWAV" + struct.pack("<HHIHH", 0xFEFF, original.version, original.crc, 0, nch))
    for ch, off, (frames, coefs, dec) in zip(original.channels, offsets, encoded):
        ps = frames[(start // 14) * 8]                       # the loop's context: its frame's header, the two samples before it
        h1 = dec[start - 1] if start >= 1 else 0
        h2 = dec[start - 2] if start >= 2 else 0
        head += struct.pack("<HHIII", DSPADPCM, ch.pan, rate, n, n) + struct.pack("<16h", *coefs)
        head += struct.pack("<IIIII", off, off, 1, end if looped else NO_LOOP, start) + struct.pack("<Hhh", ps, h1, h2) + b"\0\0"
    out = bytearray(head)
    for (frames, _, _), off in zip(encoded, offsets):
        out += b"\0" * (off - len(out))
        out += frames
    return bytes(out)


def resample(samples, src_rate, dst_rate):
    """Linear interpolation (good enough for replacing music; resample beforehand for best quality)."""
    if src_rate == dst_rate:
        return array.array("h", samples)
    n = int(len(samples) * dst_rate / src_rate)
    out = array.array("h", bytes(2 * n))
    step = src_rate / dst_rate
    last = len(samples) - 1
    for i in range(n):
        x = i * step
        j = int(x)
        f = x - j
        a = samples[j]
        b = samples[j + 1] if j < last else a
        out[i] = int(round(a + (b - a) * f))
    return out
