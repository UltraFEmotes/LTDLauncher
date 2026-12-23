"""BFLYT (version 9): the pieces of a menu ("panes") of a Layout/*.blarc.zs.

Header (20 bytes: FLYT, byte order, header size, version, file size, number of sections), then sections {4 letters, u32 size}.
A pane (pan1, pic1, txt1, wnd1, bnd1, prt1, ali1, scr1, cap1) has its flags at +8 (bit 0: visible), its name at +0x0C (24 bytes)
and its place and size at +0x2C (10 floats: x, y, z, rotation, scale, size). Its extra data (usd1) comes right after it, then its
children between pas1 and pae1. Every offset inside a section counts from that section, so sections can be copied as they are.

A text (txt1) has a mark at the offset at +0x80: none = the game looks its message up by the piece's path, "=<path>" = the same as
another text, "@" = code fills it in. A part (prt1: a piece made of another layout) can hold its own version of that layout's
pieces: a count at +0x54, then from +0x60 40 bytes each: name (24), use (4), offsets of the piece, its extra data and the rest.
"""
import struct

PANES = (b"pan1", b"pic1", b"txt1", b"wnd1", b"bnd1", b"prt1", b"ali1", b"scr1", b"cap1")


def by_code(section):
    """A text or part whose texts are filled in by code; the same bytes when it has no text of its own."""
    if section[:4] == b"txt1":
        s = bytearray(section)
        at = struct.unpack_from("<I", s, 0x80)[0]
        if at:
            end = s.index(b"\0", at)
            s[at:end] = b"@".ljust(end - at, b"\0")
        else:
            struct.pack_into("<I", s, 0x80, len(s))
            s += b"@\0\0\0"
            struct.pack_into("<I", s, 4, len(s))
        return bytes(s)
    if section[:4] != b"prt1":
        return section
    s, count = bytearray(section), struct.unpack_from("<I", section, 0x54)[0]
    slots = [0x60 + 40 * i + 28 + 4 * k for i in range(count) for k in range(3)]
    for slot in slots[::3]:
        at = struct.unpack_from("<I", s, slot)[0]
        if not at:
            continue
        size = struct.unpack_from("<I", s, at + 4)[0]
        new = by_code(bytes(s[at:at + size]))
        s[at:at + size] = new
        for other in slots:
            o = struct.unpack_from("<I", s, other)[0]
            if o > at:
                struct.pack_into("<I", s, other, o + len(new) - size)
    struct.pack_into("<I", s, 4, len(s))
    return bytes(s)


class Pane:
    def __init__(self, layout, index, depth):
        self.layout, self.index, self.depth = layout, index, depth

    @property
    def data(self):
        return self.layout.sections[self.index]

    kind = property(lambda self: self.data[:4].decode("ascii"))
    name = property(lambda self: self.data[0x0C:0x24].split(b"\0")[0].decode("utf-8", "replace"))
    visible = property(lambda self: bool(self.data[8] & 1))
    place = property(lambda self: struct.unpack_from("<2f", self.data, 0x2C))
    size = property(lambda self: struct.unpack_from("<2f", self.data, 0x4C))


class Bflyt:
    def __init__(self, data):
        if data[:4] != b"FLYT" or data[4:6] != b"\xff\xfe":
            raise ValueError("not a layout (BFLYT)")
        head, self.version, size, count = struct.unpack_from("<H2IH", data, 6)
        self.head = data[:head]
        self.sections, at = [], head
        for _ in range(count):
            n = struct.unpack_from("<I", data, at + 4)[0]
            if n < 8 or at + n > len(data):
                raise ValueError("a damaged layout")
            self.sections.append(bytes(data[at:at + n]))
            at += n
        if at != size or at != len(data):
            raise ValueError("a layout with something after its sections")

    parse = classmethod(lambda cls, data: cls(data))

    def build(self):
        body = b"".join(self.sections)
        head = bytearray(self.head)
        struct.pack_into("<IH", head, 0x0C, len(head) + len(body), len(self.sections))
        return bytes(head) + body

    def panes(self):
        out, depth = [], 0
        for i, s in enumerate(self.sections):
            depth += (s[:4] == b"pas1") - (s[:4] == b"pae1")
            if s[:4] in PANES:
                out.append(Pane(self, i, depth))
        return out

    def pane(self, name):
        for p in self.panes():
            if p.name == name:
                return p
        raise KeyError(name)

    def block(self, pane):
        """The sections of a pane: itself, its extra data and its children."""
        end = pane.index + 1
        if end < len(self.sections) and self.sections[end][:4] == b"usd1":
            end += 1
        if end < len(self.sections) and self.sections[end][:4] == b"pas1":
            depth = 0
            while True:
                depth += (self.sections[end][:4] == b"pas1") - (self.sections[end][:4] == b"pae1")
                end += 1
                if not depth:
                    break
        return pane.index, end

    def clone(self, name, new, move=(0.0, 0.0), visible=None, code_text=False):
        """A copy of a pane under a new name, right after it: the last one of a list lands at the list's end."""
        raw = new.encode("utf-8")
        if not 0 < len(raw) <= 24:
            raise ValueError("a pane's name has 1 to 24 letters")
        if any(p.name == new for p in self.panes()):
            raise ValueError("there is a pane %s already" % new)
        start, end = self.block(self.pane(name))
        first = bytearray(self.sections[start])
        first[0x0C:0x24] = raw.ljust(24, b"\0")
        x, y = struct.unpack_from("<2f", first, 0x2C)
        struct.pack_into("<2f", first, 0x2C, x + move[0], y + move[1])
        if visible is not None:
            first[8] = first[8] & 0xFE | visible
        copy = [bytes(first)] + self.sections[start + 1:end]
        if code_text:
            marked = [by_code(s) for s in copy]
            if all(b"@" not in s for s in marked if s[:4] in (b"txt1", b"prt1")):
                raise ValueError("%s has no text of its own" % name)
            copy = marked
        self.sections[end:end] = copy
        return self.pane(new)
