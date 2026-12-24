"""BYML ("YB" little-endian or "BY" big-endian; this game mostly writes version 7): the game's parameter files (*.bgyml, *.byml.zs).

parse() gives plain Python values with the BYML type kept where Python cannot tell it apart:
    str, bool, None, int (s32), float (f32), list, dict (string keys)
    U32(n), S64(n), U64(n), F64(x)            the other number types
    Binary(bytes, align)                       binary data (align 0: no alignment recorded)
    HashDict({hash: value}, width)             a dictionary keyed by u32 or u64 hashes (version 7)
build() writes them back in Nintendo's layout; Document keeps a file's version, byte order and whether equal subtrees
were shared, so unchanged files rebuild byte for byte (the tests count how many do). Every rebuild parses back equal.
"""
import hashlib
import struct

T_STR, T_BIN, T_FILE = 0xA0, 0xA1, 0xA2
T_ARRAY, T_DICT, T_STRTAB = 0xC0, 0xC1, 0xC2
T_HASH32, T_HASH64 = 0x20, 0x21
T_BOOL, T_INT, T_FLOAT, T_UINT, T_INT64, T_UINT64, T_DOUBLE, T_NULL = 0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xFF


class U32(int):
    pass


class S64(int):
    pass


class U64(int):
    pass


class F64(float):
    pass


class Binary:
    def __init__(self, data: bytes, align: int = 0):
        self.data, self.align = bytes(data), align

    def __eq__(self, other):
        return isinstance(other, Binary) and (self.data, self.align) == (other.data, other.align)

    def __hash__(self):
        return hash((self.data, self.align))

    def __repr__(self):
        return "Binary(%d bytes, align %d)" % (len(self.data), self.align)


class HashDict(dict):
    def __init__(self, items=(), width=32):
        super().__init__(items)
        self.width = width

    def __eq__(self, other):
        return isinstance(other, HashDict) and self.width == other.width and dict.__eq__(self, other)

    __hash__ = None


# ---------------------------------------------------------------- reading
class _Reader:
    def __init__(self, data):
        self.d = data
        if data[:2] == b"YB":
            self.e, self.bo = "<", "little"
        elif data[:2] == b"BY":
            self.e, self.bo = ">", "big"
        else:
            raise ValueError("not a BYML file")
        self.version, keys, strs, self.root = struct.unpack_from(self.e + "HIII", data, 2)
        self.keys = self._strtab(keys) if keys else []
        self.strs = self._strtab(strs) if strs else []

    def _strtab(self, off):
        d = self.d
        if d[off] != T_STRTAB:
            raise ValueError("bad string table at 0x%x" % off)
        n = int.from_bytes(d[off + 1:off + 4], self.bo)
        offs = struct.unpack_from(self.e + "%dI" % (n + 1), d, off + 4)
        return [d[off + offs[i]:off + offs[i + 1]].split(b"\0", 1)[0].decode("utf-8") for i in range(n)]

    def value(self, t, raw):
        """raw: the u32 stored in the parent for a node of type t."""
        d = self.d
        if t == T_STR:
            return self.strs[raw]
        if t == T_BOOL:
            return bool(raw)
        if t == T_INT:
            return struct.unpack("<i", struct.pack("<I", raw))[0]  # (raw already in host order)
        if t == T_FLOAT:
            return struct.unpack("<f", struct.pack("<I", raw))[0]
        if t == T_UINT:
            return U32(raw)
        if t == T_INT64:
            return S64(struct.unpack_from(self.e + "q", d, raw)[0])
        if t == T_UINT64:
            return U64(struct.unpack_from(self.e + "Q", d, raw)[0])
        if t == T_DOUBLE:
            return F64(struct.unpack_from(self.e + "d", d, raw)[0])
        if t == T_NULL:
            return None
        return self.node(raw, t)

    def node(self, off, expect=None):
        d = self.d
        t = d[off]
        if expect is not None and t != expect:
            raise ValueError("node type 0x%02x at 0x%x, parent said 0x%02x" % (t, off, expect))
        n = int.from_bytes(d[off + 1:off + 4], self.bo)
        u32 = self.e + "I"
        if t == T_ARRAY:
            types = d[off + 4:off + 4 + n]
            vals = off + 4 + ((n + 3) & ~3)
            return [self.value(types[i], struct.unpack_from(u32, d, vals + 4 * i)[0]) for i in range(n)]
        if t == T_DICT:
            out = {}
            for i in range(n):
                e = off + 4 + 8 * i
                k = int.from_bytes(d[e:e + 3], self.bo)
                out[self.keys[k]] = self.value(d[e + 3], struct.unpack_from(u32, d, e + 4)[0])
            return out
        if t in (T_HASH32, T_HASH64):
            hw = 4 if t == T_HASH32 else 8
            esz = hw + 4
            types = d[off + 4 + esz * n:off + 4 + esz * n + n]
            out = HashDict(width=hw * 8)
            for i in range(n):
                e = off + 4 + esz * i
                h = int.from_bytes(d[e:e + hw], self.bo)
                out[h] = self.value(types[i], struct.unpack_from(u32, d, e + hw)[0])
            return out
        if t == T_BIN:
            size = struct.unpack_from(u32, d, off + 4)[0]
            return Binary(d[off + 8:off + 8 + size])
        if t == T_FILE:
            size, align = struct.unpack_from(self.e + "II", d, off + 4)
            return Binary(d[off + 12:off + 12 + size], align)
        raise ValueError("unsupported BYML node type 0x%02x at 0x%x" % (t, off))


class Document:
    """A whole file: its root value plus what build() needs to write it the way it was."""

    def __init__(self, root, version=7, big_endian=False, share=True):
        self.root, self.version, self.big_endian, self.share = root, version, big_endian, share

    @classmethod
    def parse(cls, data: bytes) -> "Document":
        r = _Reader(data)
        doc = cls(r.node(r.root) if r.root else None, r.version, r.e == ">", None)
        doc.source = data                            # (how it was written is worked out when it is written again)
        return doc

    def build(self) -> bytes:
        if self.share is None:
            self.share = _shares(self.source)
        data = build(self.root, self.version, self.big_endian, self.share)
        _SHARES[hashlib.sha1(data).digest()] = self.share
        return data


_SHARES = {}                                         # files read or written before: are equal parts written once?


def _shares(data):
    key = hashlib.sha1(data).digest()
    if key not in _SHARES:
        r = _Reader(data)
        root, big = (r.node(r.root) if r.root else None), r.e == ">"
        _SHARES[key] = build(root, r.version, big, True) == data or build(root, r.version, big, False) != data
    return _SHARES[key]


def parse(data: bytes):
    """(version, root value). An empty document (root offset 0) gives None."""
    r = _Reader(data)
    return r.version, (r.node(r.root) if r.root else None)


# ---------------------------------------------------------------- writing
def _type(v):
    t = _TYPES.get(type(v))
    return t if t is not None else _type_of(v)


def _type_of(v):
    if isinstance(v, bool):
        return T_BOOL
    if v is None:
        return T_NULL
    if isinstance(v, str):
        return T_STR
    if isinstance(v, U32):
        return T_UINT
    if isinstance(v, S64):
        return T_INT64
    if isinstance(v, U64):
        return T_UINT64
    if isinstance(v, int):
        return T_INT
    if isinstance(v, F64):
        return T_DOUBLE
    if isinstance(v, float):
        return T_FLOAT
    if isinstance(v, HashDict):
        return T_HASH32 if v.width == 32 else T_HASH64
    if isinstance(v, dict):
        return T_DICT
    if isinstance(v, list):
        return T_ARRAY
    if isinstance(v, Binary):
        return T_FILE if v.align else T_BIN
    raise TypeError("no BYML type for %r" % type(v))


_TYPES = {bool: T_BOOL, type(None): T_NULL, str: T_STR, U32: T_UINT, S64: T_INT64, U64: T_UINT64, int: T_INT, F64: T_DOUBLE, float: T_FLOAT, dict: T_DICT, list: T_ARRAY}


def _container(t):
    return t in (T_ARRAY, T_DICT, T_HASH32, T_HASH64)


def _bytes_key(v, known, numbers):
    """Identity of a subtree for de-duplication (equal subtrees are written once, as Nintendo's writer does). A container's is a
    number, the same for equal ones; known: those worked out already, by id (the tree stays alive meanwhile)."""
    t = _type(v)
    if _container(t):
        n = known.get(id(v))
        if n is None:
            if t == T_ARRAY:
                key = (t, tuple([_bytes_key(x, known, numbers) for x in v]))
            else:
                key = (t, tuple([(k, _bytes_key(v[k], known, numbers)) for k in sorted(v)]))
            n = known[id(v)] = numbers.setdefault(key, len(numbers))
        return (t, n)
    if t == T_FLOAT:
        return (t, struct.pack("<f", v))
    if t == T_DOUBLE:
        return (t, struct.pack("<d", v))
    if isinstance(v, Binary):
        return (t, v.data, v.align)
    return (t, v)


def build(root, version=7, big_endian=False, share=True) -> bytes:
    E, BO = (">", "big") if big_endian else ("<", "little")
    keys, strs = set(), set()

    def collect(v):
        t = _type(v)
        if t == T_STR:
            strs.add(v)
        elif t == T_DICT:
            for k, x in v.items():
                keys.add(k)
                collect(x)
        elif t in (T_ARRAY, T_HASH32, T_HASH64):
            for x in (v if t == T_ARRAY else v.values()):
                collect(x)

    if root is not None:
        collect(root)
    keylist, strlist = sorted(keys, key=lambda s: s.encode()), sorted(strs, key=lambda s: s.encode())
    kidx, sidx = {k: i for i, k in enumerate(keylist)}, {s: i for i, s in enumerate(strlist)}

    out = bytearray(16)

    def align(n):
        out.extend(b"\0" * (-len(out) % n))

    def strtab(lst):
        if not lst:
            return 0
        align(4)
        start = len(out)
        enc = [s.encode("utf-8") + b"\0" for s in lst]
        offs, pos = [], 4 + 4 * (len(lst) + 1)
        for e in enc:
            offs.append(pos)
            pos += len(e)
        offs.append(pos)
        out.extend(bytes([T_STRTAB]) + len(lst).to_bytes(3, BO) + struct.pack(E + "%dI" % len(offs), *offs) + b"".join(enc))
        return start

    koff = strtab(keylist)
    soff = strtab(strlist)
    align(4)

    written, known, numbers = {}, {}, {}

    def scalar(v, t):
        if t == T_STR:
            return sidx[v]
        if t == T_BOOL:
            return int(v)
        if t == T_INT:
            return v & 0xFFFFFFFF
        if t == T_FLOAT:
            return struct.unpack("<I", struct.pack("<f", v))[0]
        if t == T_UINT:
            return int(v)
        if t == T_NULL:
            return 0
        raise AssertionError(t)

    def write_node(v):
        """Writes a non-inline node (a container, binary or 64-bit value) with its children; returns its offset."""
        key = _bytes_key(v, known, numbers) if share else id(v)
        if key in written:
            return written[key]
        t = _type(v)
        if t in (T_INT64, T_UINT64, T_DOUBLE):
            align(4)
            off = len(out)
            out.extend(struct.pack(E + {T_INT64: "q", T_UINT64: "Q", T_DOUBLE: "d"}[t], v))
            written[key] = off
            return off
        if t in (T_BIN, T_FILE):
            align(4)
            off = len(out)
            if t == T_BIN:
                out.extend(bytes([T_BIN, 0, 0, 0]) + struct.pack(E + "I", len(v.data)) + v.data)
            else:
                out.extend(bytes([T_FILE, 0, 0, 0]) + struct.pack(E + "II", len(v.data), v.align) + v.data)
            written[key] = off
            return off
        align(4)
        off = len(out)
        written[key] = off
        if t == T_ARRAY:
            items = list(v)
            types = [_type(x) for x in items]
            out.extend(bytes([T_ARRAY]) + len(items).to_bytes(3, BO) + bytes(types))
            align(4)
            slots = len(out)
            out.extend(b"\0" * (4 * len(items)))
            fill = [(slots + 4 * i, x, ty) for i, (x, ty) in enumerate(zip(items, types))]
        elif t == T_DICT:
            items = sorted(v.items(), key=lambda kv: kv[0].encode())
            out.extend(bytes([T_DICT]) + len(items).to_bytes(3, BO))
            fill = []
            for k, x in items:
                ty = _type(x)
                out.extend(kidx[k].to_bytes(3, BO) + bytes([ty]))
                fill.append((len(out), x, ty))
                out.extend(b"\0\0\0\0")
        else:
            hw = 4 if t == T_HASH32 else 8
            items = sorted(v.items())
            out.extend(bytes([t]) + len(items).to_bytes(3, BO))
            fill = []
            for h, x in items:
                out.extend(h.to_bytes(hw, BO))
                fill.append((len(out), x, _type(x)))
                out.extend(b"\0\0\0\0")
            out.extend(bytes(ty for _, _, ty in fill))
            align(4)
        for pos, x, ty in fill:
            if _container(ty) or ty in (T_BIN, T_FILE, T_INT64, T_UINT64, T_DOUBLE):
                continue
            struct.pack_into(E + "I", out, pos, scalar(x, ty))
        for pos, x, ty in fill:
            if _container(ty) or ty in (T_BIN, T_FILE, T_INT64, T_UINT64, T_DOUBLE):
                struct.pack_into(E + "I", out, pos, write_node(x))
        return off

    root_off = 0
    if root is not None:
        if not _container(_type(root)):
            raise ValueError("a BYML root must be a dictionary or an array")
        root_off = write_node(root)
    align(4)
    out[0:16] = (b"BY" if big_endian else b"YB") + struct.pack(E + "HIII", version, koff, soff, root_off)
    return bytes(out)
