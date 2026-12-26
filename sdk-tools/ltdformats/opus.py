"""Packed music for mods: Ogg Opus files (RFC 6716, RFC 7845), read and written with the Opus library the game port itself
uses, so nothing extra has to be installed. A song takes about a tenth of its WAV. Opus always works at 48000 samples a
second, which is also the rate of the game's own streams.

Loop points are two comments in the file, in samples: LOOPSTART and LOOPEND (or LOOPLENGTH)."""
import array
import ctypes
import ctypes.util
import os
from pathlib import Path
import struct
import sys

RATE = 48000
MOST_SECONDS = 1800                    # a small file can unpack to a huge one: a mod's song stops here
FRAME = 960                            # 20 ms, what the writer puts into one packet
HERE = Path(__file__).resolve().parent.parent
_lib = None


def _places():
    test = HERE.parent / "native-test"
    if os.name == "nt":
        for folder in (test / "upstream" / "deps" / "opus", test / "upstream" / "deps" / "opus" / "bin", test / "build" / "work"):
            for name in ("libopus-0.dll", "opus.dll"):
                if (folder / name).is_file():
                    yield str(folder / name)
        return
    if sys.platform == "darwin":
        for folder in (sys.prefix + "/lib", "/opt/homebrew/lib", "/usr/local/lib", "/opt/local/lib"):
            if os.path.exists(folder + "/libopus.0.dylib"):
                yield folder + "/libopus.0.dylib"
    else:
        yield "libopus.so.0"
    found = ctypes.util.find_library("opus")
    if found:
        yield found


def lib():
    global _lib
    if _lib is not None:
        return _lib
    for place in ([os.environ["LTD_OPUS"]] if os.environ.get("LTD_OPUS") else []) + list(_places()):
        try:
            L = ctypes.CDLL(place)
            break
        except OSError:
            continue
    else:
        raise SystemExit("The Opus library is missing (LTDLauncher installs it with the game). Without it only WAV files work.")
    ptr, num = ctypes.c_void_p, ctypes.c_int
    for name, args, result in (("opus_decoder_create", [ctypes.c_int32, num, ctypes.POINTER(num)], ptr), ("opus_decoder_destroy", [ptr], None),
                               ("opus_decode", [ptr, ctypes.c_char_p, ctypes.c_int32, ptr, num, num], num),
                               ("opus_encoder_create", [ctypes.c_int32, num, num, ctypes.POINTER(num)], ptr), ("opus_encoder_destroy", [ptr], None),
                               ("opus_encode", [ptr, ptr, num, ptr, ctypes.c_int32], ctypes.c_int32),
                               ("opus_encoder_ctl", [ptr, num], num)):      # ctl's last argument is a variable one: left out of the list on purpose
        f = getattr(L, name)
        f.argtypes, f.restype = args, result
    _lib = L
    return L


def _packets(data):
    """(packet, end position of its page or None) of the file's first stream."""
    at, serial, part = 0, None, b""
    while at < len(data):
        if data[at:at + 4] != b"OggS" or at + 27 > len(data):
            raise ValueError("it is damaged or not an Ogg file")
        granule, number, count = struct.unpack_from("<qI", data, at + 6)[0], struct.unpack_from("<I", data, at + 14)[0], data[at + 26]
        sizes = data[at + 27:at + 27 + count]
        body = at + 27 + count
        end = body + sum(sizes)
        if len(sizes) != count or end > len(data):
            raise ValueError("its end is missing")
        if serial is None:
            serial = number
        if number == serial:
            done = []
            for size in sizes:
                part += data[body:body + size]
                body += size
                if size < 255:
                    done.append(part)
                    part = b""
            for i, p in enumerate(done):
                yield p, granule if i == len(done) - 1 else None
        at = end


def _comments(packet):
    """The comments of an OpusTags packet: {NAME: text}."""
    out = {}
    try:
        at = 12 + struct.unpack_from("<I", packet, 8)[0]
        for _ in range(min(struct.unpack_from("<I", packet, at)[0], 1000)):
            size = struct.unpack_from("<I", packet, at + 4)[0]
            name, _, text = packet[at + 8:at + 8 + size].decode("utf-8", "replace").partition("=")
            out[name.upper()] = text
            at += 4 + size
    except struct.error:
        raise ValueError("its comments are damaged")
    return out


def _loop(comments, n):
    if "LOOPSTART" not in comments:
        return None
    try:
        start = int(comments["LOOPSTART"])
        end = int(comments["LOOPEND"]) if "LOOPEND" in comments else start + int(comments["LOOPLENGTH"]) if "LOOPLENGTH" in comments else n
    except ValueError:
        raise ValueError("LOOPSTART, LOOPEND and LOOPLENGTH are whole numbers of samples")
    if not 0 <= start < end <= n:
        raise ValueError("the loop from %d to %d is not inside its %d samples" % (start, end, n))
    return start, end


def read(data):
    """An Ogg Opus file -> (channels as array('h'), loop as (start, end) in samples or None)."""
    packets = _packets(data)
    head, tags = next(packets, (b"", None))[0], next(packets, (b"", None))[0]
    if head[:8] != b"OpusHead" or len(head) < 19 or tags[:8] != b"OpusTags":
        raise ValueError("it is not an Opus file")
    nch, skip, gain, family = head[9], struct.unpack_from("<H", head, 10)[0], struct.unpack_from("<h", head, 16)[0], head[18]
    if nch not in (1, 2) or family:
        raise ValueError("it has %d channels, only mono and stereo work" % nch)
    L, err = lib(), ctypes.c_int()
    decoder = L.opus_decoder_create(RATE, nch, ctypes.byref(err))
    if not decoder:
        raise ValueError("the Opus library did not start (%d)" % err.value)
    pcm, buffer, last = array.array("h"), (ctypes.c_int16 * (5760 * nch))(), None
    try:
        for packet, position in packets:
            n = L.opus_decode(decoder, packet, len(packet), buffer, 5760, 0) if packet else 0
            if n < 0:
                raise ValueError("a part of it cannot be unpacked (%d)" % n)
            pcm.frombytes(memoryview(buffer).cast("B")[:2 * n * nch])
            if len(pcm) > (MOST_SECONDS * RATE + skip + 5760) * nch:
                raise ValueError("it is longer than %d minutes" % (MOST_SECONDS // 60))
            last = position if position is not None and position >= 0 else last
    finally:
        L.opus_decoder_destroy(decoder)
    n = len(pcm) // nch - skip
    if last is not None:
        n = min(n, last - skip)                    # the last page's position cuts the padding of the last packet off
    if n <= 0:
        raise ValueError("there is no sound in it")
    pcm = pcm[skip * nch:(skip + n) * nch]
    if gain:
        k = 10 ** (gain / 5120)
        pcm = array.array("h", (max(-32768, min(32767, round(x * k))) for x in pcm))
    return [pcm[i::nch] for i in range(nch)], _loop(_comments(tags), n)


def _crc_table():
    out = []
    for i in range(256):
        r = i << 24
        for _ in range(8):
            r = (r << 1 ^ (0x04C11DB7 if r & 0x80000000 else 0)) & 0xFFFFFFFF
        out.append(r)
    return out


CRC = _crc_table()


def _page(packets, granule, number, flags):
    sizes = b"".join(b"\xff" * (len(p) // 255) + bytes([len(p) % 255]) for p in packets)
    page = bytearray(b"OggS\0" + bytes([flags]) + struct.pack("<qIII", granule, 0x4C54444C, number, 0) + bytes([len(sizes)]) + sizes + b"".join(packets))
    crc = 0
    for b in page:
        crc = (crc << 8 & 0xFFFFFFFF) ^ CRC[crc >> 24 ^ b]
    page[22:26] = struct.pack("<I", crc)
    return bytes(page)


def write(channels, loop=None, kbps=128):
    """16-bit channels at 48000 samples a second -> an Ogg Opus file."""
    nch, n = len(channels), len(channels[0])
    if nch not in (1, 2):
        raise ValueError("only mono and stereo sounds can be packed")
    L, err = lib(), ctypes.c_int()
    encoder = L.opus_encoder_create(RATE, nch, 2049, ctypes.byref(err))      # 2049: music and mixed sound
    if not encoder:
        raise ValueError("the Opus library did not start (%d)" % err.value)
    try:
        ahead = ctypes.c_int32()
        L.opus_encoder_ctl(encoder, 4002, ctypes.c_int32(kbps * 1000))
        L.opus_encoder_ctl(encoder, 4010, ctypes.c_int32(10))
        L.opus_encoder_ctl(encoder, 4027, ctypes.byref(ahead))
        skip = ahead.value
        frames = -(-(n + skip) // FRAME)
        pad = frames * FRAME - n
        filled = []
        for c in channels:                         # behind the end comes what the game plays next, so the seam stays clean
            tail = c[loop[0]:min(loop[0] + pad, loop[1])] if loop and loop[1] == n else array.array("h")
            filled.append(array.array("h", c) + tail + array.array("h", bytes(2 * (pad - len(tail)))))
        pcm = array.array("h", bytes(2 * nch * frames * FRAME))
        for i, c in enumerate(filled):
            pcm[i::nch] = c
        raw, out = (ctypes.c_int16 * len(pcm)).from_buffer(pcm), ctypes.create_string_buffer(4000)
        packets = []
        for f in range(frames):
            size = L.opus_encode(encoder, ctypes.byref(raw, 2 * nch * FRAME * f), FRAME, out, 4000)
            if size < 0:
                raise ValueError("the Opus library could not pack it (%d)" % size)
            packets.append(out.raw[:size])
    finally:
        L.opus_encoder_destroy(encoder)
    tags = [b"LOOPSTART=%d" % loop[0], b"LOOPEND=%d" % loop[1]] if loop else []
    comments = b"OpusTags" + struct.pack("<I", 6) + b"LTDSDK" + struct.pack("<I", len(tags)) + b"".join(struct.pack("<I", len(t)) + t for t in tags)
    pages = [_page([b"OpusHead" + struct.pack("<BBHIhB", 1, nch, skip, RATE, 0, 0)], 0, 0, 2), _page([comments], 0, 1, 0)]
    group, segments, done = [], 0, 0
    for i, p in enumerate(packets):
        need = len(p) // 255 + 1
        if group and (segments + need > 255 or len(group) == 50):
            pages.append(_page(group, done * FRAME, len(pages), 0))
            group, segments = [], 0
        group.append(p)
        segments += need
        done = i + 1
    pages.append(_page(group, skip + n, len(pages), 4))
    return b"".join(pages)
