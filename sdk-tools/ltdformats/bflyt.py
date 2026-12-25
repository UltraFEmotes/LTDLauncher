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


def with_words(section, words):
    """A text (txt1) that shows these words: they are stored in the piece itself, and its mark "@" keeps the game from looking for a message."""
    s, raw = bytearray(by_code(section)), words.encode("utf-16-le") + b"\0\0"
    if len(raw) > 0xFFFF:
        raise ValueError("that text is too long")
    struct.pack_into("<2H", s, 0x54, len(raw), len(raw))
    struct.pack_into("<I", s, 0x64, len(s))
    s += raw + b"\0" * (-len(raw) % 4)
    struct.pack_into("<I", s, 4, len(s))
    return bytes(s)


def part_name(section):
    """The layout a part (prt1) is made of."""
    at = 0x60 + 40 * struct.unpack_from("<I", section, 0x54)[0]
    return section[at:section.index(b"\0", at)].decode("utf-8")


def part_with_words(section, inner, words):
    """A part whose text shows these words. inner: the layout the part is made of. Returns the part and the text's material there."""
    texts = [p for p in inner.panes() if p.kind == "txt1"]
    text = next((p for p in texts if p.name == "T_Text_00"), None) or next((p for p in texts if "Key" not in p.name), None)
    if text is None:
        raise ValueError("%s has no text of its own" % section[0x0C:0x24].split(b"\0")[0].decode("utf-8", "replace"))
    s, count = bytearray(section), struct.unpack_from("<I", section, 0x54)[0]
    names = [bytes(s[0x60 + 40 * i:0x60 + 40 * i + 24]).split(b"\0")[0].decode("utf-8", "replace") for i in range(count)]
    slot = names.index(text.name) if text.name in names else names.index("") if "" in names else count
    if slot == count:                                           # no free place in its list: one more, everything after it moves
        for at in [0x60 + 40 * i + 28 + 4 * k for i in range(count) for k in range(3)]:
            o = struct.unpack_from("<I", s, at)[0]
            if o >= 0x60 + 40 * count:
                struct.pack_into("<I", s, at, o + 40)
        s[0x60 + 40 * count:0x60 + 40 * count] = bytes(40)
        struct.pack_into("<I", s, 0x54, count + 1)
    at = 0x60 + 40 * slot
    own = struct.unpack_from("<I", s, at + 28)[0]
    new = bytearray(with_words(bytes(s[own:own + struct.unpack_from("<I", s, own + 4)[0]]) if own else text.data, words))
    if not own:                                                 # only the words are its own; font, size and place stay the part's
        s[at:at + 24] = text.name.encode("utf-8").ljust(24, b"\0")
        s[at + 24] |= 1
        struct.pack_into("<H", new, 0x5A, 0xFFFF)
    s += b"\0" * (-len(s) % 4)
    struct.pack_into("<I", s, at + 28, len(s))
    material = None if own else (len(s) + 0x58, struct.unpack_from("<H", new, 0x58)[0])
    s += new
    struct.pack_into("<I", s, 4, len(s))
    return bytes(s), material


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

    def add_material(self, other, index):
        """A copy of another layout's material; returns its number here."""
        take = next(s for s in other.sections if s[:4] == b"mat1")
        count = struct.unpack_from("<H", take, 8)[0]
        starts = list(struct.unpack_from("<%dI" % count, take, 12))
        end = min([o for o in starts if o > starts[index]] + [len(take)])
        blob = take[starts[index]:end]
        for i, s in enumerate(self.sections):
            if s[:4] == b"mat1":
                n = struct.unpack_from("<H", s, 8)[0]
                old = struct.unpack_from("<%dI" % n, s, 12)
                body = s[12 + 4 * n:]
                body += b"\0" * (-len(body) % 4)
                self.sections[i] = b"mat1" + struct.pack("<IHH", 16 + 4 * n + len(body) + len(blob), n + 1, struct.unpack_from("<H", s, 10)[0]) + struct.pack("<%dI" % (n + 1), *[o + 4 for o in old], 16 + 4 * n + len(body)) + body + blob
                return n
        at = next(i for i, s in enumerate(self.sections) if s[:4] == b"pan1")
        self.sections.insert(at, b"mat1" + struct.pack("<IHHI", 16 + len(blob), 1, struct.unpack_from("<H", take, 10)[0], 16) + blob)
        return 0

    def set_words(self, name, words, open_part):
        """Give a text, or the text of a part, words of its own. open_part(name) opens the layout a part is made of."""
        pane = self.pane(name)
        if pane.kind == "txt1":
            self.sections[pane.index] = with_words(pane.data, words)
            return
        if pane.kind != "prt1":
            raise ValueError("%s is no text and no button: copy the text or the button itself to give it words" % name)
        inner = open_part(part_name(pane.data))
        section, material = part_with_words(pane.data, inner, words)
        if material:
            section, number = bytearray(section), self.add_material(inner, material[1])
            struct.pack_into("<H", section, material[0], number)
            pane = self.pane(name)                              # a list of materials may have come before it
        self.sections[pane.index] = bytes(section)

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
