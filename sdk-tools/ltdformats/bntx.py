"""BNTX texture containers (Tex/*.bntx.zs, and timg/__Combined.bntx inside the layout archives Layout/*.blarc.zs).

Layout: header (BNTX, version, byte order, file alignment as log2 at 0x0E, relocation table offset 0x18, file size 0x1C),
"NX  " block (texture count, pointer array of BRTI blocks, the BRTD data block), the BRTI texture infos (nn::gfx format,
size, mip count, block height in the layout field, data size, channel mapping, pointer to the mip offsets), the BRTD block
holding every texture's block-linear data, then the relocation table (_RLT), whose second section spans the data block.

image() decodes mip 0 with the port's own decoders (ltdtex) and applies the texture's channel mapping, so the PNG looks
like what the game samples. replace() encodes a new image in the texture's own format (texenc), generating the mip chain
and inverting the channel mapping, so sizes and layout stay the game's. (Storing RGBA8 in place of the original format was
tried first: the game's UI did not show it.) build() rebuilds the data block and the tables.

add() puts one more texture in a container, as a copy of one that is there, under a new name. Everything that was in the file
keeps its place; build() writes the new infos behind the old ones, with a longer pointer array and a new name dictionary (_DIC,
the tree the game finds a texture's name with) and their relocation entries. rename() gives a texture another name of any length the
same way: the new name and a new dictionary go behind what is there.
"""
import copy
import struct

from . import ltdtex

UNORM, SNORM, UINT, SINT, FLOAT, SRGB, UFLOAT = 1, 2, 3, 4, 5, 6, 0x0A
_PLAIN = {0x02: {UNORM: 0x01, SNORM: 0x02, UINT: 0x03, SINT: 0x04},
          0x09: {UNORM: 0x0D, SNORM: 0x0E, UINT: 0x0F, SINT: 0x10},
          0x0B: {UNORM: 0x25, SNORM: 0x26, UINT: 0x27, SINT: 0x28, SRGB: 0x38},
          0x0C: {UNORM: 0x9A, SRGB: 0x9C},
          0x1A: {UNORM: 0x42, SRGB: 0x46}, 0x1B: {UNORM: 0x43, SRGB: 0x47}, 0x1C: {UNORM: 0x44, SRGB: 0x48},
          0x1D: {UNORM: 0x49, SNORM: 0x4A}, 0x1E: {UNORM: 0x4B, SNORM: 0x4C}, 0x1F: {FLOAT: 0x4F, UFLOAT: 0x50},
          0x20: {UNORM: 0x4D, SRGB: 0x4E}}
GFX_NAMES = {0x02: "R8", 0x09: "RG8", 0x0B: "RGBA8", 0x0C: "BGRA8", 0x1A: "BC1", 0x1B: "BC2", 0x1C: "BC3", 0x1D: "BC4", 0x1E: "BC5",
             0x1F: "BC6H", 0x20: "BC7"}
WRITABLE = (0x02, 0x09, 0x0B, 0x0C, 0x1A, 0x1C, 0x1D, 0x1E)            # texenc has an encoder for these, and for every ASTC
_ASTC = ["4x4", "5x4", "5x5", "6x5", "6x6", "8x5", "8x6", "8x8", "10x5", "10x6", "10x8", "10x10", "12x10", "12x12"]
KIND_NAMES = {UNORM: "UNORM", SNORM: "SNORM", UINT: "UINT", SINT: "SINT", FLOAT: "FLOAT", SRGB: "SRGB", UFLOAT: "UFLOAT"}


def nvn_of(gfx):
    t, k = gfx >> 8, gfx & 0xFF
    if 0x2D <= t <= 0x3A:
        base = {UNORM: 0x79, SRGB: 0x87}.get(k)
        return None if base is None else base + (t - 0x2D)
    return _PLAIN.get(t, {}).get(k)


def gfx_name(gfx):
    t, k = gfx >> 8, gfx & 0xFF
    base = "ASTC_" + _ASTC[t - 0x2D] if 0x2D <= t <= 0x3A else GFX_NAMES.get(t, "type%02x" % t)
    return "%s_%s" % (base, KIND_NAMES.get(k, "%02x" % k))


# channel sources in the BRTI channel mapping (one byte per output channel R, G, B, A)
ZERO, ONE, SRC_R, SRC_G, SRC_B, SRC_A = 0, 1, 2, 3, 4, 5


class CannotHold(ValueError):
    """A format for colours was asked for a texture of another kind (a relief), or the other way round."""


class Texture:
    def __init__(self, bntx, info_off):
        d = bntx.data
        self.info_off = info_off
        self.mips = struct.unpack_from("<H", d, info_off + 0x16)[0]
        self.gfx, _, self.width, self.height, self.depth, self.array, self.layout = struct.unpack_from("<IIiiiii", d, info_off + 0x1C)
        self.size, self.align, self.mapping, self.dim = struct.unpack_from("<IIIB", d, info_off + 0x50)
        name_off, _, self.ptrs_off = struct.unpack_from("<QQQ", d, info_off + 0x60)
        n = struct.unpack_from("<H", d, name_off)[0]
        self.name = d[name_off + 2:name_off + 2 + n].decode("utf-8")
        self.mip_offsets = list(struct.unpack_from("<%dQ" % self.mips, d, self.ptrs_off))
        self.blob = d[self.mip_offsets[0]:self.mip_offsets[0] + self.size]
        self.info = d[info_off:info_off + 0x2A0]
        self.replaced = False
        self.room = self.mips                                   # the file has a place for this many mip offsets

    @property
    def nvn(self):
        return nvn_of(self.gfx)

    @property
    def channels(self):
        """Output channel -> source, e.g. (ONE, ONE, ONE, SRC_R) for a white icon whose alpha is the R channel."""
        return tuple((self.mapping >> (8 * i)) & 0xFF for i in range(4))

    def describe(self):
        return "%-40s %4dx%-4d %-18s mips %2d%s" % (self.name, self.width, self.height, gfx_name(self.gfx), self.mips,
                                                  "" if self.supported() else "  (not exportable: %s)" % self.why_not())

    def why_not(self):
        if self.nvn is None:
            return "format %s" % gfx_name(self.gfx)
        if self.depth != 1 or self.array != 1 or self.dim not in (1, 2):
            return "not a plain 2D texture (depth %d, layers %d, dim %d)" % (self.depth, self.array, self.dim)
        f = ltdtex.fmt(self.nvn)
        if f.is_float or f.is_int:
            return "float or integer texels"
        return ""

    def supported(self):
        return not self.why_not()

    def _layout(self):
        L = ltdtex.layout(self.nvn, self.width, self.height, self.mips, self.layout & 7)
        rel = [o - self.mip_offsets[0] for o in self.mip_offsets]
        if [L.lvl_offset[i] for i in range(self.mips)] != rel:
            raise ValueError("%s: mip layout differs from the port's rules" % self.name)
        return L

    def raw_rgba(self, level=0):
        """Decoded stored channels (no mapping) of a level as RGBA8 bytes, with its size."""
        L = self._layout()
        lin = ltdtex.deswizzle(L, level, self.blob[L.lvl_offset[level]:L.lvl_offset[level] + L.lvl_size[level]])
        w, h = L.lvl_w[level], L.lvl_h[level]
        return ltdtex.to_rgba8(self.nvn, lin, w, h), w, h

    def image(self):
        """Mip 0 as a PIL RGBA image, as the game samples it (channel mapping applied)."""
        from PIL import Image
        raw, w, h = self.raw_rgba(0)
        return Image.frombytes("RGBA", (w, h), apply_mapping(raw, self.channels))

    def _again(self):
        """An empty texture of this size and format, with the mips that fit."""
        self.mips = min(self.mips, max(self.width, self.height).bit_length())
        L = ltdtex.layout(self.nvn, self.width, self.height, self.mips, self.layout & 7)
        self.size, self.blob = L.data_size, bytes(L.data_size)
        self._new_rel = [L.lvl_offset[i] for i in range(self.mips)]
        self.mip_offsets = [self.mip_offsets[0] + o for o in self._new_rel]
        self.replaced = True

    def resize(self, width, height):
        """The texture gets another size (black until replace() fills it): as many mips as before, or fewer when it is too small for them."""
        if not self.supported():
            raise ValueError("%s cannot be resized: %s" % (self.name, self.why_not()))
        if any(n < 4 or n > 4096 or n & (n - 1) for n in (width, height)):
            raise ValueError("%s: a new size is 4, 8, 16, ... 4096 wide and high" % self.name)
        self.width, self.height = width, height
        self._again()

    def reformat(self, name):
        """The texture gets another format, by the name before the _ of gfx_name() (black until replace() fills it). Whether it holds
        colours (SRGB) or plain numbers (UNORM) stays. A format with all channels gives a one-colour picture all of them."""
        if not self.supported():
            raise ValueError("%s cannot get another format: %s" % (self.name, self.why_not()))
        kinds = {v: t for t, v in GFX_NAMES.items() if t in WRITABLE}
        kinds.update({"ASTC_" + v: 0x2D + i for i, v in enumerate(_ASTC)})
        if name.upper().replace("X", "x") not in kinds:
            raise ValueError("unknown format %r; one of %s" % (name, ", ".join(kinds)))
        kind = kinds[name.upper().replace("X", "x")]
        gfx = kind << 8 | (self.gfx & 0xFF)
        if nvn_of(gfx) is None:
            raise CannotHold("%s: %s cannot hold what %s holds" % (self.name, name, gfx_name(self.gfx)))
        self.gfx = gfx
        few = {0x02: 1, 0x1D: 1, 0x09: 2, 0x1E: 2}.get(kind)          # one or two channels
        plain = (SRC_R, SRC_G, SRC_B, SRC_A)
        want = plain if few is None else tuple(plain[i] if i < few else ONE if i == 3 else ZERO for i in range(4))
        if few is None or any(c > SRC_R + few - 1 for c in self.channels):
            self.mapping = sum(c << 8 * i for i, c in enumerate(want))
        self._again()

    def take(self, other):
        """Everything of another texture but its name and its place in the file."""
        if other.mips > self.room:
            raise ValueError("%s has more mips than there is room for" % other.name)
        self.gfx, self.width, self.height, self.layout, self.mapping, self.mips, self.size = other.gfx, other.width, other.height, other.layout, other.mapping, other.mips, other.size
        self._new_rel = [o - other.mip_offsets[0] for o in other.mip_offsets]
        self.mip_offsets = [self.mip_offsets[0] + o for o in self._new_rel]
        self.blob, self.replaced = other.blob, True
    def replace(self, img):
        """Store img (PIL image, the texture's size) in the texture's own format, with a generated mip chain."""
        from PIL import Image
        from . import texenc
        if img.size != (self.width, self.height):
            raise ValueError("%s is %dx%d; the image is %dx%d" % (self.name, self.width, self.height, img.size[0], img.size[1]))
        if not self.supported():
            raise ValueError("%s cannot be replaced: %s" % (self.name, self.why_not()))
        img = img.convert("RGBA")
        L = self._layout()
        out = bytearray(len(self.blob))
        for level in range(self.mips):
            w, h = L.lvl_w[level], L.lvl_h[level]
            im = img if level == 0 else img.resize((w, h), Image.BOX)
            linear = texenc.encode(self.nvn, unapply_mapping(im.tobytes(), self.channels), w, h)
            if len(linear) != L.lvl_linear_size[level]:
                raise ValueError("%s level %d: encoded %d bytes, the layout needs %d" % (self.name, level, len(linear), L.lvl_linear_size[level]))
            sw = ltdtex.swizzle(L, level, linear)
            out[L.lvl_offset[level]:L.lvl_offset[level] + len(sw)] = sw
        self.blob = bytes(out)
        self._new_rel = [L.lvl_offset[i] for i in range(self.mips)]
        self.replaced = True

def apply_mapping(raw, ch):
    if ch == (SRC_R, SRC_G, SRC_B, SRC_A):
        return raw
    n = len(raw) // 4
    planes = [raw[i::4] for i in range(4)]
    const = {ZERO: b"\0" * n, ONE: b"\xff" * n}
    out = bytearray(len(raw))
    for i, s in enumerate(ch):
        out[i::4] = const[s] if s in const else planes[s - SRC_R] if SRC_R <= s <= SRC_A else const[ZERO]
    return bytes(out)


def unapply_mapping(rgba, ch):
    """The stored channels that make the game sample rgba through mapping ch: each stored channel from the first output that
    reads it; a stored channel nothing reads keeps the image's own channel of that position, so the texture also looks right
    to anything that samples it without the mapping."""
    if ch == (SRC_R, SRC_G, SRC_B, SRC_A):
        return rgba
    planes = [rgba[i::4] for i in range(4)]
    out = bytearray(len(rgba))
    for s in range(4):
        src = next((i for i, c in enumerate(ch) if c == SRC_R + s), None)
        out[s::4] = planes[src if src is not None else s]
    return bytes(out)


def name_tree(names):
    """The entries of a _DIC block for these names, in their order: [(bit, left, right)], the root first. A bit counts from the
    lowest one of a name's last letter; a step that does not lead to a higher bit has arrived."""
    keys = [0] + [int.from_bytes(n.encode("utf-8"), "big") for n in names]
    bits, kids, up = [-1], [[0, 0]], [0]

    def lowest(x):
        return (x & -x).bit_length() - 1
    for i in range(1, len(keys)):
        k = keys[i]
        at, nxt = 0, kids[0][0]                                 # the name the tree holds that is reached with this one
        while bits[nxt] > bits[at]:
            at, nxt = nxt, kids[nxt][k >> bits[nxt] & 1]
        diff = k ^ keys[nxt]
        if not diff:
            raise ValueError("the name %r is in the file twice" % names[i - 1])
        bit = lowest(diff)
        at, nxt = 0, kids[0][0]                                 # the place for it: before the first step to a higher bit
        while bits[nxt] > bits[at] and bits[nxt] < bit:
            at, nxt = nxt, kids[nxt][k >> bits[nxt] & 1]
        bits.append(bit)
        kids.append([nxt, i] if k >> bit & 1 else [i, nxt])
        up.append(at)
        kids[at][k >> bits[at] & 1 if at else 0] = i
    return [(b, l, r) for b, (l, r) in zip(bits, kids)]


def find_name(tree, names, name):
    """The place of a name in the file, looked up the way the game does it, or -1."""
    k = int.from_bytes(name.encode("utf-8"), "big")
    at, nxt = 0, tree[0][1]
    while tree[nxt][0] > tree[at][0]:
        at, nxt = nxt, tree[nxt][1 + (k >> tree[nxt][0] & 1)]
    return nxt - 1 if nxt and names[nxt - 1] == name else -1


class Bntx:
    def __init__(self, data: bytes):
        if data[:4] != b"BNTX":
            raise ValueError("not a BNTX file")
        self.data = data
        self.file_align = 1 << data[0x0E]
        self.rlt_off = struct.unpack_from("<I", data, 0x18)[0]
        if data[0x20:0x24] != b"NX  ":
            raise ValueError("BNTX without an NX block")
        count, infos, self.brtd_off = struct.unpack_from("<IQQ", data, 0x24)
        self.textures = [Texture(self, struct.unpack_from("<Q", data, infos + 8 * i)[0]) for i in range(count)]
        self.added = []

    @classmethod
    def parse(cls, data):
        return cls(data)

    def get(self, name):
        for t in self.textures:
            if t.name == name:
                return t
        raise KeyError(name)

    def add(self, name, like):
        """One more texture: a copy of the texture `like`, called name. Returns it (paint it with replace())."""
        if any(t.name == name for t in self.textures):
            raise ValueError("there is a texture %s in this file already" % name)
        t = copy.copy(self.get(like))
        t.name = name
        return self.adopt(t)

    def adopt(self, t):
        """One more texture: t, from this file or another one."""
        if any(x.name == t.name for x in self.textures):
            raise ValueError("there is a texture %s in this file already" % t.name)
        t = copy.copy(t)
        self.textures.append(t)
        self.added.append(t)
        return t

    def rename(self, name, new):
        """The texture called name is called new from now on."""
        if self.added:
            self._grown()
        t = self.get(name)
        if any(x.name == new for x in self.textures):
            raise ValueError("there is a texture %s in this file already" % new)
        head = bytearray(self.data[:self.brtd_off])
        head += b"\0" * (-len(head) % 16)
        names = {x.name: struct.unpack_from("<Q", head, x.info_off + 0x60)[0] for x in self.textures}
        t.name, names[new] = new, len(head)
        struct.pack_into("<Q", head, t.info_off + 0x60, len(head))
        raw = new.encode("utf-8")
        head += struct.pack("<H", len(raw)) + raw + b"\0"
        head += b"\0" * (-len(head) % 8)
        entry = self._dictionary(head, names)
        self._put(head, len(head), [entry], [], max(x.info_off for x in self.textures))

    def _dictionary(self, head, names):
        """A new _DIC block at the end of head, for the textures as they are now; returns its relocation entry."""
        dic = len(head)
        old_dic = struct.unpack_from("<Q", self.data, 0x38)[0]
        empty = struct.unpack_from("<Q", self.data, old_dic + 16)[0]     # the root's name: the empty string
        order = [t.name for t in self.textures]
        head += b"_DIC" + struct.pack("<I", len(order))
        for i, (bit, left, right) in enumerate(name_tree(order)):
            head += struct.pack("<iHHQ", bit, left, right, names[order[i - 1]] if i else empty)
        struct.pack_into("<Q", head, 0x38, dic)
        return dic + 16, len(order) + 1, 1, 1

    def _grown(self):
        """The file with the infos of the added textures (they still point at the pictures they copy)."""
        d, new = self.data, self.added
        old = self.textures[:-len(new)]
        parent = struct.unpack_from("<Q", d, old[0].info_off + 0x68)[0]
        head = bytearray(d[:self.brtd_off])
        head += b"\0" * (-len(head) % 16)
        in_head, in_data = [], []                               # relocation entries: (position, structs, offsets, padding)
        infos = []
        for t in new:                                           # the info blocks, each with its pointer array behind it
            at = len(head)
            size = 0x2A0 + 8 * t.mips
            size += -size % 16
            block = bytearray(t.info) + struct.pack("<%dQ" % t.mips, *t.mip_offsets)
            block += b"\0" * (size - len(block))
            struct.pack_into("<II", block, 4, size, size)
            struct.pack_into("<QQQ", block, 0x60, 0, parent, at + 0x2A0)
            struct.pack_into("<QQ", block, 0x80, at + 0xA0, at + 0x1A0)
            head += block
            infos.append(at)
            in_head += [(at + 0x60, 1, 3, 0), (at + 0x80, 1, 2, 0)]
            in_data.append((at + 0x2A0, 1, t.mips, 0))
        names = {t.name: struct.unpack_from("<Q", d, t.info_off + 0x60)[0] for t in old}
        for t, at in zip(new, infos):
            raw = t.name.encode("utf-8")
            names[t.name] = len(head)
            struct.pack_into("<Q", head, at + 0x60, len(head))
            head += struct.pack("<H", len(raw)) + raw + b"\0"
            head += b"\0" * (len(head) % 2)
        head += b"\0" * (-len(head) % 8)
        array = len(head)
        every = [t.info_off for t in old] + infos
        head += struct.pack("<%dQ" % len(every), *every)
        for i in range(0, len(every), 255):
            in_head.append((array + 8 * i, 1, min(255, len(every) - i), 0))
        in_head.append(self._dictionary(head, names))
        struct.pack_into("<IQ", head, 0x24, len(every), array)
        before = max(t.info_off for t in old)
        struct.pack_into("<I", head, before + 4, infos[0] - before)
        self._put(head, len(head), in_head, in_data, infos[-1])
        for t, at in zip(new, infos):
            t.info_off, t.ptrs_off = at, at + 0x2A0
        self.added = []

    def _put(self, head, end, in_head, in_data, last):
        """The file with this longer first part (used up to end); last: the info block the pictures come after."""
        d = self.data
        head += b"\0" * (-(len(head) + 0x10) % self.file_align)
        struct.pack_into("<Q", head, 0x30, len(head))
        struct.pack_into("<I", head, last + 4, len(head) - last)                        # the way to the next block: the pictures
        shift = len(head) - self.brtd_off
        # the relocation table: section 0 is everything before the pictures, section 1 the pictures
        r = self.rlt_off
        nsec = struct.unpack_from("<I", d, r + 8)[0]
        secs = [list(struct.unpack_from("<QIIII", d, r + 16 + 24 * s)) for s in range(nsec)]
        table = r + 16 + 24 * nsec
        lists = [[struct.unpack_from("<IHBB", d, table + 8 * e) for e in range(s[3], s[3] + s[4])] for s in secs]
        pictures = next(i for i, s in enumerate(secs) if s[1] == self.brtd_off)
        lists[pictures] += in_data
        lists[next(i for i, s in enumerate(secs) if s[1] == 0)] += in_head
        out, first = bytearray(d[r:r + 16]), 0
        for i, s in enumerate(secs):
            if s[1] == 0:
                s[2] = end
            elif s[1] >= self.brtd_off:
                s[1] += shift
            s[3], s[4] = first, len(lists[i])
            first += len(lists[i])
            out += struct.pack("<QIIII", *s)
        for e in [e for x in lists for e in x]:
            out += struct.pack("<IHBB", *e)
        out += b"\0" * (-len(out) % 8)
        self.data = bytes(head) + d[self.brtd_off:self.rlt_off] + bytes(out)
        self.brtd_off += shift
        self.rlt_off += shift

    def build(self) -> bytes:
        if self.added:
            self._grown()
        d = self.data
        head = bytearray(d[:self.brtd_off + 0x10])
        body = bytearray()
        pos = self.brtd_off + 0x10
        for t in sorted(self.textures, key=lambda t: t.mip_offsets[0]):
            pad = -pos % max(t.align, 1)
            body += b"\0" * pad
            pos += pad
            rel = t._new_rel if t.replaced else [o - t.mip_offsets[0] for o in t.mip_offsets]
            rel = rel + [rel[-1]] * (t.room - len(rel))
            struct.pack_into("<%dQ" % t.room, head, t.ptrs_off, *[pos + r for r in rel])
            struct.pack_into("<H", head, t.info_off + 0x16, t.mips)
            struct.pack_into("<I", head, t.info_off + 0x1C, t.gfx)
            struct.pack_into("<ii", head, t.info_off + 0x24, t.width, t.height)
            struct.pack_into("<i", head, t.info_off + 0x34, t.layout)
            struct.pack_into("<I", head, t.info_off + 0x50, t.size)
            struct.pack_into("<I", head, t.info_off + 0x58, t.mapping)
            body += t.blob
            pos += len(t.blob)
        body += b"\0" * (-pos % self.file_align)
        rlt_off = pos + (-pos % self.file_align)
        rlt = bytearray(d[self.rlt_off:])
        struct.pack_into("<I", rlt, 4, rlt_off)
        nsec = struct.unpack_from("<I", rlt, 8)[0]
        for s in range(nsec):                                   # the section that spans the data block
            spos = struct.unpack_from("<I", rlt, 16 + 24 * s + 8)[0]
            if spos == self.brtd_off:
                struct.pack_into("<I", rlt, 16 + 24 * s + 12, rlt_off - self.brtd_off)
        struct.pack_into("<I", head, self.brtd_off + 8, rlt_off - self.brtd_off)
        struct.pack_into("<I", head, 0x18, rlt_off)
        struct.pack_into("<I", head, 0x1C, rlt_off + len(rlt))
        return bytes(head) + bytes(body) + bytes(rlt)
