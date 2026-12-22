"""MSBT message files (MsgStdBn), little-endian, UTF-16, as the game's Mals archives hold them.

Header 0x20: magic, byte-order mark, encoding (1 = UTF-16), version, section count, file size. Each section: magic, size,
8 bytes of zero, its data, padded to 16 with 0xAB. LBL1 (labels in a hash table: label -> entry index), ATR1 (attributes),
TXT2 (entry count, offsets, the strings), TSY1 (styles) and any other section are kept byte for byte; only TXT2 is rebuilt
when a text changes.

Text in the editable form: characters as they are, a real newline for 0x000A, and control codes as tokens:
    {{Name}} or {{Name:0a0b}}  a tag (0x0E) by its name in the game's project.msbp (Color, PageBreak, Nickname...),
                              parameter bytes in hex; {{g.t}} / {{g.t:0a0b}} (group.type numbers) always works too
    {{/Name}} or {{/g.t}}     a closing tag (0x0F)
    {{U+XXXX}}                any other control code unit, or a literal '{'
"""
import re
import struct

ENC_UTF16 = 1


class Msbt:
    def __init__(self, names=None):
        self.names = names or {}  # (group, type) -> tag name (msbp.names); empty: numeric tokens
        self.header = b""
        self.sections = []       # [magic, bytes] in file order (TXT2 rebuilt from self.texts)
        self.labels = {}         # entry index -> label
        self.texts = []          # entry index -> list of code-unit runs (decoded form below)
        self.raw_texts = []      # the original bytes of each string, for exact round trips (None: added)
        self.buckets = 0         # LBL1 hash buckets
        self.label_order = []

    @classmethod
    def parse(cls, data: bytes, names=None) -> "Msbt":
        m = cls(names)
        if data[:8] != b"MsgStdBn":
            raise ValueError("not an MSBT file")
        bom, _, enc, ver, nsec = struct.unpack_from("<HHBBH", data, 8)
        if bom != 0xFEFF:
            raise ValueError("big-endian MSBT is not supported")
        if enc != ENC_UTF16:
            raise ValueError("only UTF-16 MSBT is supported (this game's encoding)")
        m.header = data[:0x20]
        pos = 0x20
        for _ in range(nsec):
            magic = data[pos:pos + 4].decode("ascii")
            size = struct.unpack_from("<I", data, pos + 4)[0]
            body = data[pos + 16:pos + 16 + size]
            m.sections.append([magic, body])
            pos += 16 + size
            pos += -pos % 16
        for magic, body in m.sections:
            if magic == "LBL1":
                m._labels(body)
            elif magic == "TXT2":
                m._txt2(body)
        return m

    def _labels(self, body):
        nb = struct.unpack_from("<I", body, 0)[0]
        self.buckets = nb
        self.label_order = []                    # (label, index) in file order, for an exact rebuild
        for i in range(nb):
            count, off = struct.unpack_from("<II", body, 4 + 8 * i)
            for _ in range(count):
                n = body[off]
                name = body[off + 1:off + 1 + n].decode("utf-8")
                index = struct.unpack_from("<I", body, off + 1 + n)[0]
                self.labels[index] = name
                self.label_order.append((name, index))
                off += 1 + n + 4

    def _build_lbl1(self) -> bytes:
        groups = [[] for _ in range(self.buckets)]
        for name, index in self.label_order:
            groups[label_hash(name, self.buckets)].append((name, index))
        head = bytearray(struct.pack("<I", self.buckets))
        body = bytearray()
        pos = 4 + 8 * self.buckets
        for g in groups:
            head += struct.pack("<II", len(g), pos + len(body))
            for name, index in g:
                raw = name.encode("utf-8")
                body += bytes([len(raw)]) + raw + struct.pack("<I", index)
        return bytes(head + body)

    def add(self, label: str, text: str) -> int:
        """A new entry under a new label (the game finds it by label). Its attributes and style are copied from the last
        entry. Returns its index."""
        raw = label.encode("utf-8")
        if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", label):
            raise ValueError("a new label must be 1-64 letters, digits or _: %r" % label)
        if label in self.labels.values():
            raise ValueError("the label %s exists already" % label)
        encode(text, self.names)
        for s in self.sections:
            if s[0] == "ATR1":
                count, size = struct.unpack_from("<II", s[1])
                body, pool = s[1], 8 + count * size
                # attributes with a string pool after the entries (e.g. ReplaceMsg/MapObjectObj_Name: one string offset at
                # byte 50 of each 64-byte entry): one more entry moves the pool by its size, so the offsets move too
                moved = [p for p in range(0, size - 3) if count and all(
                    pool <= struct.unpack_from("<I", body, 8 + i * size + p)[0] < len(body) for i in range(count))] if len(body) > pool else []
                if len(body) > pool and not moved:
                    raise ValueError("this file's attributes carry data after the entries that the SDK cannot place; no new labels in it")
                entries = bytearray(body[8:pool] + (body[pool - size:pool] if count else b"\0" * size))
                for i in range(count + 1):
                    for p in moved:
                        o = i * size + p
                        struct.pack_into("<I", entries, o, struct.unpack_from("<I", entries, o)[0] + size)
                s[1] = struct.pack("<II", count + 1, size) + bytes(entries) + body[pool:]
            elif s[0] == "TSY1":
                s[1] = s[1] + (s[1][-4:] if s[1] else b"\0" * 4)
        index = len(self.texts)
        self.texts.append(text)
        self.raw_texts.append(None)
        self.labels[index] = label
        self.label_order.append((label, index))
        self.added = True
        return index

    def _txt2(self, body):
        count = struct.unpack_from("<I", body, 0)[0]
        offs = list(struct.unpack_from("<%dI" % count, body, 4))
        for i, o in enumerate(offs):
            end = offs[i + 1] if i + 1 < count else len(body)
            self.raw_texts.append(body[o:end])
            self.texts.append(decode(body[o:end], self.names))

    def label_of(self, index: int) -> str:
        return self.labels.get(index, "#%d" % index)

    def index_of(self, label: str) -> int:
        for i, name in self.labels.items():
            if name == label:
                return i
        if label.startswith("#") and label[1:].isdigit():
            return int(label[1:])
        raise KeyError(label)

    def set_text(self, index: int, text: str) -> bool:
        """Replaces entry index's text (editable form). Returns whether it changed."""
        if self.texts[index] == text:
            return False
        encode(text, self.names)                # (fails early on a bad token)
        self.texts[index] = text
        return True

    def build(self) -> bytes:
        out = bytearray()
        for magic, body in self.sections:
            if magic == "TXT2":
                body = self._build_txt2()
            elif magic == "LBL1" and getattr(self, "added", False):
                body = self._build_lbl1()
            out += magic.encode("ascii") + struct.pack("<I", len(body)) + b"\0" * 8 + body
            out += b"\xab" * (-len(out) % 16)
        head = bytearray(self.header)
        struct.pack_into("<I", head, 0x12, 0x20 + len(out))
        return bytes(head) + bytes(out)

    def _build_txt2(self) -> bytes:
        strings = []
        for i, text in enumerate(self.texts):
            old = self.raw_texts[i] if i < len(self.raw_texts) else None
            raw = old if old is not None and decode(old, self.names) == text else encode(text, self.names)
            strings.append(raw)
        offs, pos = [], 4 + 4 * len(strings)
        for s in strings:
            offs.append(pos)
            pos += len(s)
        return struct.pack("<I%dI" % len(strings), len(strings), *offs) + b"".join(strings)


def label_hash(label: str, buckets: int) -> int:
    h = 0
    for c in label.encode("utf-8"):
        h = (h * 0x492 + c) & 0xFFFFFFFF
    return h % buckets


TOKEN = re.compile(r"\{\{(/?)(?:([0-9]+)\.([0-9]+)|([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?))(?::([0-9a-fA-F]*))?\}\}"
                   r"|\{\{U\+([0-9A-Fa-f]{4})\}\}")


def decode(raw: bytes, names=None) -> str:
    """One TXT2 string (UTF-16LE, control codes, the terminating 0x0000) in editable form, without the terminator."""
    out = []
    i, n = 0, len(raw) - len(raw) % 2
    while i < n:
        cu = struct.unpack_from("<H", raw, i)[0]
        i += 2
        if cu == 0:
            # anything after the terminator (padding of an aligned string) is kept as code points so it round-trips
            rest = raw[i:n]
            if rest.strip(b"\0"):
                out.append("{{U+0000}}")
                out.append(decode(rest + b"\0\0", names))
            elif rest:
                out.append("{{U+0000}}" * (len(rest) // 2))
            return "".join(out)
        if cu == 0x0E:
            g, t, size = struct.unpack_from("<HHH", raw, i)
            i += 6
            params = raw[i:i + size]
            i += size
            out.append("{{%s%s}}" % (_name(names, g, t), (":" + params.hex()) if size else ""))
        elif cu == 0x0F:
            g, t = struct.unpack_from("<HH", raw, i)
            i += 4
            out.append("{{/%s}}" % _name(names, g, t))
        elif 0xD800 <= cu < 0xDC00 and i + 2 <= n:
            lo = struct.unpack_from("<H", raw, i)[0]
            if 0xDC00 <= lo < 0xE000:
                i += 2
                out.append(chr(0x10000 + ((cu - 0xD800) << 10) + (lo - 0xDC00)))
            else:
                out.append("{{U+%04X}}" % cu)
        elif (cu < 0x20 and cu != 0x0A) or cu == 0x7B or 0xD800 <= cu < 0xE000:
            out.append("{{U+%04X}}" % cu)
        else:
            out.append(chr(cu))
    raise ValueError("MSBT string without its terminator")


def _name(names, g, t):
    return (names or {}).get((g, t)) or "%d.%d" % (g, t)


def _code(names, m):
    if m.group(2) is not None:
        return int(m.group(2)), int(m.group(3))
    for key, name in (names or {}).items():
        if name == m.group(4):
            return key
    raise ValueError("unknown tag name {{%s}} (ltdkit text tags lists them; {{group.type}} numbers also work)" % m.group(4))


def encode(text: str, names=None) -> bytes:
    """Editable form back to TXT2 bytes, with the terminating 0x0000."""
    out = bytearray()
    pos = 0
    for m in TOKEN.finditer(text):
        out += _plain(text[pos:m.start()])
        if m.group(6):
            out += struct.pack("<H", int(m.group(6), 16))
        elif m.group(1):
            g, t = _code(names, m)
            out += struct.pack("<HHH", 0x0F, g, t)
        else:
            g, t = _code(names, m)
            params = bytes.fromhex(m.group(5) or "")
            out += struct.pack("<HHHH", 0x0E, g, t, len(params)) + params
        pos = m.end()
    out += _plain(text[pos:])
    out += b"\0\0"
    return bytes(out)


def _plain(s: str) -> bytes:
    if "{{" in s or "}}" in s and "{" in s:
        bad = s[s.index("{{"):][:20] if "{{" in s else s
        raise ValueError("unrecognised {{...}} token: %r (a literal '{' is written {{U+007B}})" % bad)
    if "{" in s:
        raise ValueError("a literal '{' must be written {{U+007B}}")
    return s.encode("utf-16-le")
