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