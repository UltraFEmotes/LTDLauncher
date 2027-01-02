"""The bones and animations of a model file (BFRES 10.2): read them, add new ones, write them back.

bfres.py replaces shapes and leaves everything before the vertex buffers where it is. This module can make that front part longer:
what is new goes to its end, the old pointers to it are changed, and everything behind it (buffers, memory pool, relocation table)
moves back. Nothing of the original has to be understood for that except the records that are changed.

A bone animation (FSKA) holds a track per bone: ten numbers that count from the start (size, angles, place) and a curve for each
number that changes. A curve's keys are (frame, value, slope per frame) with a cubic between them; two keys on one frame are a jump.
Values and slopes are stored as whole numbers with a scale and an offset each. Checked: the slopes agree with the values around
them, and loops end where they start.
"""
import bisect
import math
import struct

from . import bfres, bntx

BONE, ANIM, TRACK, CURVE, VERTICES = 0x58, 0x50, 0x38, 0x30, 0x58
FPS = 30
# a track's nine numbers: size x y z, angle x y z, place x y z. Where the game writes each of them, in the order of its curves
TARGET = (4, 8, 12, 32, 36, 40, 16, 20, 24)
CURVE_BIT = (6, 7, 8, 9, 10, 11, 13, 14, 15)
ALONE = 1 << 23                                               # a bone that does not take on the size of the one it hangs on
INDEX_BYTES = {0x302: 1, 0x309: 2, 0x30B: 4}


# ---------------------------------------------------------------- matrices (3x4, rows)
def mul(a, b):
    return [[a[r][0] * b[0][c] + a[r][1] * b[1][c] + a[r][2] * b[2][c] + (a[r][3] if c == 3 else 0.0) for c in range(4)] for r in range(3)]


def matrix(t):
    """Nine numbers (size, angles, place) as a matrix."""
    r = bfres.turned(*t[3:6])
    return [[r[a][0] * t[0], r[a][1] * t[1], r[a][2] * t[2], t[6 + a]] for a in range(3)]


def parts(m, last=(1.0, 1.0, 1.0, 0.0, 0.0, 0.0)):
    """A matrix as nine numbers. One turn can be written in several ways (and a mirrored bone in more): this takes the one nearest to
    `last`, so an animation runs on without jumps."""
    size = [math.sqrt(sum(m[r][c] ** 2 for r in range(3))) for c in range(3)]
    if min(size) < 1e-6:                                       # squashed flat: the missing directions follow from the others, or from before
        was, m = bfres.turned(*last[3:6]), [list(r) for r in m]
        good = [c for c in range(3) if size[c] >= 1e-6]
        if len(good) == 2:
            a, b = (good[1], good[0]) if good == [0, 2] else good
            c = 3 - a - b
            for k in range(3):
                m[k][c] = (m[(k + 1) % 3][a] * m[(k + 2) % 3][b] - m[(k + 2) % 3][a] * m[(k + 1) % 3][b]) / (size[a] * size[b])
            t = parts([[m[i][j] / (size[j] if j != c else 1.0) for j in range(3)] + [m[i][3]] for i in range(3)], (1.0, 1.0, 1.0) + tuple(last[3:6]))
        else:
            t = (1.0, 1.0, 1.0) + tuple(last[3:6]) + tuple(m[a][3] for a in range(3))
        return tuple(0.0 if x < 1e-6 else x for x in size) + t[3:]
    side = sum(m[0][k] * (m[1][(k + 1) % 3] * m[2][(k + 2) % 3] - m[1][(k + 2) % 3] * m[2][(k + 1) % 3]) for k in range(3))
    near = lambda a, b: a + math.tau * round((b - a) / math.tau)
    best = None
    for signs in ((-1, 1, 1), (1, -1, 1), (1, 1, -1), (-1, -1, -1)) if side < 0 else ((1, 1, 1),):
        r = [[m[a][c] / size[c] * signs[c] for c in range(3)] for a in range(3)]
        flat = math.hypot(r[0][0], r[1][0])
        y = math.atan2(-r[2][0], flat)
        if flat > 1e-5:
            x, z = math.atan2(r[2][1], r[2][2]), math.atan2(r[1][0], r[0][0])
            ways = (x, y, z), (x + math.pi, math.pi - y, z + math.pi)
        else:                                                  # straight up or down: x and z turn the same way; keep one of them
            free = math.atan2(-r[0][1], r[1][1])
            sign = 1 if r[2][0] < 0 else -1                    # here z - sign * x is what counts
            ways = [(x, y, free + sign * x) for x in (last[3], last[3] + math.pi)] + [(sign * (z - free), y, z) for z in (last[5],)]
        for w in ways:
            w = tuple(near(a, b) for a, b in zip(w, last[3:6]))
            far = sum(abs(a - b) for a, b in zip(w, last[3:6])) + sum(abs(s * n - b) for s, n, b in zip(size, signs, last[:3]))
            if best is None or far < best[0]:
                best = far, tuple(s * n for s, n in zip(size, signs)) + w
    return best[1] + tuple(m[a][3] for a in range(3))


def transform_bits(ts):
    """What is true for a bone the whole time: the game takes short cuts for a size of one, no turn, no shift."""
    same = all(max(abs(t[0] - t[1]), abs(t[0] - t[2])) < 1e-6 for t in ts)
    one = same and all(abs(t[0] - 1) < 1e-6 for t in ts)
    return same << 24 | one << 25 | all(not any(t[3:6]) for t in ts) << 26 | all(not any(t[6:9]) for t in ts) << 27


# ---------------------------------------------------------------- curves
def value(keys, frame):
    """A curve [(frame, value, slope)] at one frame."""
    if frame <= keys[0][0]:
        return keys[0][1]
    if frame >= keys[-1][0]:
        return keys[-1][1]
    k = bisect.bisect_right(keys, frame, key=lambda k: k[0])
    (f0, v0, s0), (f1, v1, s1) = keys[k - 1], keys[k]
    d = f1 - f0
    t = (frame - f0) / d
    return (2 * t ** 3 - 3 * t ** 2 + 1) * v0 + (t ** 3 - 2 * t ** 2 + t) * d * s0 + (3 * t ** 2 - 2 * t ** 3) * v1 + (t ** 3 - t ** 2) * d * s1


def fit(values, close, loop=False):
    """Numbers, one per frame, as few keys: every frame comes out within `close`."""
    n = len(values) - 1
    if n < 1:
        return [(0, values[0], 0.0)]
    if loop and abs(values[0] - values[n]) % math.tau < close:
        ends = (values[1] - values[0] + values[n] - values[n - 1]) / 2
    else:
        ends = None
    slopes = [ends if ends is not None and k in (0, n) else (values[min(n, k + 1)] - values[max(0, k - 1)]) / (min(n, k + 1) - max(0, k - 1)) for k in range(n + 1)]
    good = lambda a, b: all(abs(value([(a, values[a], slopes[a]), (b, values[b], slopes[b])], f) - values[f]) <= close for f in range(a + 1, b))
    keys, at = [0], 0
    while at < n:
        step = 1                                               # twice as far as long as it fits, then back by halves
        while at + 2 * step <= n and good(at, at + 2 * step):
            step *= 2
        low, high = step, min(2 * step, n - at)
        while low < high:
            mid = (low + high + 1) // 2
            low, high = (mid, high) if good(at, at + mid) else (low, mid - 1)
        at += low
        keys.append(at)
    return [(k, values[k], slopes[k]) for k in keys]


class Rig:
    def __init__(self, data):
        src = self.src = bytes(data)
        if src[:8] != b"FRES    " or struct.unpack_from("<H", src, 0xA)[0] != 10:
            raise ValueError("not a model file of this game (BFRES 10)")
        r = self.rlt = struct.unpack_from("<I", src, 0x18)[0]
        if src[r:r + 4] != b"_RLT":
            raise ValueError("a model file without a relocation table")
        self.sections = [list(struct.unpack_from("<Q4I", src, r + 16 + 24 * k)) for k in range(struct.unpack_from("<I", src, r + 8)[0])]
        first = r + 16 + 24 * len(self.sections)
        self.entries = [src[first + 8 * a:first + 8 * (a + n)] for _, _, _, a, n in self.sections]
        self.data = bytearray(src[:self.sections[0][2]])       # everything before the buffers; grows
        self.behind = self.sections[1][1]
        self.rest = bytearray(src[self.behind:r])              # the buffers and the pool
        self.new, self._old, self._text = {}, None, {}
        self.changed = False

    # ---- the bytes
    def u(self, fmt, at):
        return struct.unpack_from("<" + fmt, self.data, at)

    def put(self, fmt, at, *v):
        struct.pack_into("<" + fmt, self.data, at, *v)
        self.changed = True

    def string(self, at):
        return self.data[at + 2:at + 2 + self.u("H", at)[0]].decode("ascii", "replace")

    def pointers(self):
        """Where the file has pointers: {address: the section they point into}."""
        if self._old is None:
            self._old = {}
            for k, raw in enumerate(self.entries):
                for at, rows, wide, gap in struct.iter_unpack("<IH2B", raw):
                    for i in range(rows):
                        for j in range(wide):
                            self._old[at + 8 * (i * (wide + gap) + j)] = k
        return self._old

    def add(self, raw, align=8):
        """New bytes at the end; returns their address."""
        self.data += bytes(-len(self.data) % align)
        at = len(self.data)
        self.data += raw
        self.changed = True
        return at

    def point(self, at, target, section=0):
        self.put("Q", at, target)
        if at not in self.pointers():
            self.new[at] = section

    def copy(self, at, size, room=0):
        """The same bytes again, pointers included; `room` for more after them."""
        out = self.add(bytes(self.data[at:at + size]) + bytes(room))
        old = self.pointers()
        for k in range(0, size, 8):
            section = old.get(at + k, self.new.get(at + k))
            if section is not None:
                self.new[out + k] = section
        return out

    def text(self, name):
        if name not in self._text:
            raw = name.encode("ascii", "replace")
            self._text[name] = self.add(struct.pack("<H", len(raw)) + raw + b"\0", 2)
        return self._text[name]

    def names(self, at):
        """The names of a list (a dictionary), in their order."""
        return [self.string(self.u("Q", at + 8 + 16 * k + 8)[0]) for k in range(1, self.u("I", at + 4)[0] + 1)] if at else []

    def dictionary(self, names):
        texts = [self.text("")] + [self.text(n) for n in names]
        at = self.add(struct.pack("<2I", 0, len(names)) + b"".join(struct.pack("<i2HQ", *node, 0) for node in bntx.name_tree(names)))
        for k, t in enumerate(texts):
            self.point(at + 8 + 16 * k + 8, t)
        return at

    def build(self):
        if not self.changed:
            return self.src
        size, grid = len(self.data), 0x1000 if self.u("Q", 0xB0)[0] else 16
        shift = max(0, -(-(size - self.behind) // grid) * grid)
        table = self.rlt + shift
        for at, k in list(self.pointers().items()) + list(self.new.items()):
            if k and self.u("Q", at)[0]:
                self.put("Q", at, self.u("Q", at)[0] + shift)
        self.put("I", 0x18, table)
        rows, entries = b"", b""
        for k, (ptr, pos, length, _, _) in enumerate(self.sections):
            raw = self.entries[k]
            at = sorted(a for a, s in self.new.items() if s == k)
            more, i = [], 0
            while i < len(at):                                 # neighbours share an entry
                n = 1
                while i + n < len(at) and n < 255 and at[i + n] == at[i] + 8 * n:
                    n += 1
                more.append(struct.pack("<IH2B", at[i], 1, n, 0))
                i += n
            raw += b"".join(more)
            rows += struct.pack("<Q4I", ptr, pos + shift if k else pos, length if k else size, len(entries) // 8, len(raw) // 8)
            entries += raw
        out = bytes(self.data) + bytes(self.behind + shift - size) + bytes(self.rest) + b"_RLT" + struct.pack("<3I", table, len(self.sections), 0) + rows + entries
        return out[:0x1C] + struct.pack("<I", len(out)) + out[0x20:]

    # ---- bones
    def models(self):
        first = self.u("Q", 0x28)[0]
        return [self.string(self.u("Q", first + bfres.MODEL * k + 8)[0]) for k in range(self.u("H", 0xDC)[0])]

    def model(self, name):
        return self.u("Q", 0x28)[0] + bfres.MODEL * self.models().index(name)

    def skeleton(self, model):
        k = self.u("Q", self.model(model) + 0x18)[0]
        if not self.u("I", k + 4)[0] & 0x1000:
            raise ValueError("%s: its bones turn in a way the SDK does not know" % model)
        return k

    def bones(self, model):
        """[(name, number of the parent or -1, nine numbers at rest)]"""
        k = self.skeleton(model)
        first, out = self.u("Q", k + 0x10)[0], []
        for i in range(self.u("H", k + 0x38)[0]):
            b = first + BONE * i
            t = self.u("10f", b + 0x30)
            out.append((self.string(self.u("Q", b)[0]), self.u("h", b + 0x22)[0], t[:6] + t[7:]))
        return out

    def alone(self, model):
        """{bone: its ALONE flag}"""
        k = self.skeleton(model)
        first = self.u("Q", k + 0x10)[0]
        return {self.string(self.u("Q", first + BONE * i)[0]): self.u("I", first + BONE * i + 0x2C)[0] & ALONE for i in range(self.u("H", k + 0x38)[0])}

    def add_bones(self, model, new):
        """new: [(name, number of the parent, nine numbers)], a parent before its children. The old bones keep their numbers."""
        k, old = self.skeleton(model), self.bones(model)
        if not new:
            return
        if len(old) + len(new) > 255:
            raise ValueError("%s: %d bones, at most 255" % (model, len(old) + len(new)))
        first = self.copy(self.u("Q", k + 0x10)[0], BONE * len(old), BONE * len(new))
        for i, (name, parent, t) in enumerate(new, len(old)):
            b = first + BONE * i
            self.put("H4hHI", b + 0x20, i, parent, -1, -1, -1, 0, 0x1001 | transform_bits([t]))
            self.put("10f", b + 0x30, *t[:6], 1.0, *t[6:])
            self.point(b, self.text(name))
        self.point(k + 8, self.dictionary([b[0] for b in old + new]))
        self.point(k + 0x10, first)
        mirror = self.u("Q", k + 0x30)[0]
        if mirror:                                             # a new bone is its own mirror image
            self.point(k + 0x30, self.add(bytes(self.data[mirror:mirror + 2 * len(old)]) + struct.pack("<%dH" % len(new), *range(len(old), len(old) + len(new)))))
        self.put("H", k + 0x38, len(old) + len(new))

    def world(self, model):
        out = []
        for _, parent, t in self.bones(model):
            out.append(mul(out[parent], matrix(t)) if parent >= 0 else matrix(t))
        return out

    def matrices(self, model, smooth=(), rigid=()):
        """Bones can only move points when they are in the skeleton's list: the smooth ones first (points in the model's space, several
        bones each), then the rigid ones (points in the bone's own space). Adds the missing ones and returns the numbers points use:
        ({bone: number}, {bone: number})."""
        k = self.skeleton(model)
        bones, at, _ = self.u("3Q", k + 0x10)
        n, m = self.u("2H", k + 0x3A)
        ids = self.u("%dH" % (n + m), at) if at else ()
        a, b = list(ids[:n]), list(ids[n:])
        more, less = [x for x in dict.fromkeys(smooth) if x not in a], [x for x in dict.fromkeys(rigid) if x not in b]
        if more or less:
            a, b = a + more, b + less
            if len(a) + len(b) > 255:
                raise ValueError("%s: too many bones move points (%d, at most 255)" % (model, len(a) + len(b)))
            self.point(k + 0x18, self.add(struct.pack("<%dH" % len(a + b), *a, *b)))
            if more:
                world = self.world(model)
                self.point(k + 0x20, self.add(b"".join(struct.pack("<12f", *(x for row in bfres.inverse(world[x_]) for x in row)) for x_ in a), 16))
            self.put("2H", k + 0x3A, len(a), len(b))
            for i, x in enumerate(a):
                self.put("h", bones + BONE * x + 0x24, i)
            for i, x in enumerate(b, len(a)):
                self.put("h", bones + BONE * x + 0x26, i)
            if more and m:
                self._shift_numbers(model, n, len(more))
        return {x: i for i, x in enumerate(a)}, {x: i for i, x in enumerate(b, len(a))}

    def _shift_numbers(self, model, start, by):
        """The rigid bones moved back in the list: the points that use them get their new numbers."""
        base, done = self.u("Q", self.u("Q", 0xB0)[0] + 8)[0], set()
        for at in self.shapes(model).values():
            v = self.u("Q", at + 0x10)[0]
            if not self.data[at + 0x5A] or v in done:
                continue
            done.add(v)
            sizes, strides = self.u("2Q", v + 0x30)
            starts, o = [], base + self.u("I", v + 0x48)[0] - self.behind
            for k in range(self.data[v + 0x4D]):
                starts.append(o)
                size = self.u("I", sizes + 16 * k)[0]
                o += size + (-size % bfres.FAR)
            for k in range(self.data[v + 0x4C]):
                a = self.u("Q", v + 8)[0] + 16 * k
                if self.string(self.u("Q", a)[0]) != "_i0":
                    continue
                fmt = struct.unpack_from(">H", self.data, a + 8)[0]
                if fmt not in INDEX_BYTES:
                    raise ValueError("%s: bone numbers in the format 0x%x, which the SDK does not know" % (model, fmt))
                off, buf = self.u("2H", a + 12)
                stride = self.u("I", strides + 16 * buf)[0]
                for i in range(self.u("I", v + 0x50)[0]):
                    for c in range(INDEX_BYTES[fmt]):
                        p = starts[buf] + stride * i + off + c
                        if self.rest[p] >= start:
                            self.rest[p] += by

    # ---- shapes
    def shapes(self, model):
        """{name: address}"""
        m = self.model(model)
        first = self.u("Q", m + 0x28)[0]
        return {self.string(self.u("Q", first + bfres.SHAPE * k + 8)[0]): first + bfres.SHAPE * k for k in range(self.u("H", m + 0x6A)[0])}

    def materials(self, model):
        return self.names(self.u("Q", self.model(model) + 0x40)[0])

    def material(self, model, shape):
        return self.materials(model)[self.u("H", self.shapes(model)[shape] + 0x52)[0]]

    def hang(self, model, shape, balls):
        """The bones a shape hangs on, with a ball around its points on each, in the bone's space: {bone: (x, y, z, size)}."""
        at, ids = self.shapes(model)[shape], sorted(balls)
        if not self.data[at + 0x5A]:
            self.put("H", at + 0x54, ids[0])
            return
        self.point(at + 0x20, self.add(struct.pack("<%dH" % len(ids), *ids)))
        self.point(at + 0x40, self.add(b"".join(struct.pack("<4f", *balls[i]) for i in ids), 16))
        self.put("H", at + 0x58, len(ids))
        self.put("H", at + 0x54, ids[0])

    def add_shape(self, model, like, name):
        """One more shape with the material of another one. It starts as a copy of it: the same points, the same bones."""
        if name in self.shapes(model):
            raise ValueError("%s has a shape %s already" % (model, name))
        m = self.model(model)
        vertices, shapes = self.u("2Q", m + 0x20)
        n, count = self.u("2H", m + 0x68)
        names = list(self.shapes(model))
        source = self.shapes(model)[like] - shapes
        old = self.u("Q", shapes + source + 0x10)[0]
        v = self.copy(vertices, VERTICES * n, VERTICES) if n else 0
        s = self.copy(shapes, bfres.SHAPE * count, bfres.SHAPE)
        for k in range(count):                                 # the shapes point to their vertices, which have moved
            self.point(s + bfres.SHAPE * k + 0x10, v + self.u("Q", s + bfres.SHAPE * k + 0x10)[0] - vertices)
        self.point(m + 0x20, v)
        self.point(m + 0x28, s)
        self.point(m + 0x30, self.dictionary(names + [name]))
        self.put("2H", m + 0x68, n + 1, count + 1)

        def again(to, at, size):                               # one record more, a copy of an old one, with its pointers
            self.data[to:to + size] = self.data[at:at + size]
            for k in range(0, size, 8):
                section = self.pointers().get(at + k, self.new.get(at + k))
                if section is not None:
                    self.new[to + k] = section

        new, buffers = v + VERTICES * n, self.data[old + 0x4D]
        again(new, old, VERTICES)
        for k, size in ((0x20, 0x48), (0x28, 8), (0x30, 16), (0x38, 16)):     # two for the running game to fill, sizes, row lengths
            self.point(new + k, self.copy(self.u("Q", old + k)[0], size * buffers))
        self.put("H", new + 0x4E, n)
        at, lods = s + bfres.SHAPE * count, self.data[s + source + 0x5B]
        again(at, s + source, bfres.SHAPE)
        self.point(at + 8, self.text(name))
        self.point(at + 0x10, new)
        meshes = self.copy(self.u("Q", at + 0x18)[0], bfres.MESH * lods)
        for k in range(lods):
            e = meshes + bfres.MESH * k
            for f, size in ((0, 8), (0x10, 0x48), (0x18, 16)):
                self.point(e + f, self.copy(self.u("Q", e + f)[0], size))
        self.point(at + 0x18, meshes)
        self.point(at + 0x38, self.add(bytes(self.data[self.u("Q", at + 0x38)[0]:][:48 * lods]), 16))
        self.point(at + 0x40, self.add(bytes(self.data[self.u("Q", at + 0x40)[0]:][:16 * max(1, self.u("H", at + 0x58)[0])]), 16))
        self.put("H", at + 0x50, count)
        self.put("H", at + 0x56, n)

    # ---- animations
    def animations(self):
        """{name: (address, frames, does it loop)}"""
        first, out = self.u("Q", 0x58)[0], {}
        for k in range(self.u("H", 0xE2)[0]):
            a = first + ANIM * k
            out[self.string(self.u("Q", a + 8)[0])] = (a, self.u("I", a + 0x40)[0], bool(self.u("I", a + 4)[0] & 4))
        return out

    def tracks(self, name):
        """{bone: (nine numbers, None where the bone keeps its own; {number: its curve}; its ALONE flag)}"""
        a, out = self.animations()[name][0], {}
        first = self.u("Q", a + 0x28)[0]
        for j in range(self.u("H", a + 0x4C)[0]):
            t = first + TRACK * j
            bone, curves, base = self.u("3Q", t)
            flags = self.u("I", t + 0x28)[0]
            start, count = self.data[t + 0x2C:t + 0x2E], self.data[t + 0x2E]
            numbers = [None] * 9
            if base:
                got = self.u("10f", base)
                for bit, there, here in ((8, 0, 0), (0x10, 3, 3), (0x20, self.data[t + 0x2F], 6)):
                    if flags & bit:
                        numbers[here:here + 3] = got[there:there + 3]
            made = {}
            for q in range(count):
                c = curves + CURVE * q
                fmt, n, target = self.u("2HI", c + 0x10)
                if target in TARGET:
                    made[TARGET.index(target)] = self._curve(c, fmt, n)
            out[self.string(bone)] = (numbers, made, flags & ALONE)
        return out

    def _curve(self, c, fmt, n):
        frames, keys = self.u("2Q", c)
        step, scale, offset = self.u("3f", c + 0x20)
        if fmt >> 4 & 7:
            raise ValueError("a curve of a kind the SDK does not know")
        kind = fmt & 3
        f = self.u("%d%s" % (n, "fHBB"[kind]), frames)
        step = step if fmt & 0x400 else 1 / 32 if kind == 1 else 1
        slope, zero = (1.0, 0.0)
        if fmt & 0x800:
            slope, zero = self.u("2f", keys)
            keys += 8
        v = self.u("%d%s" % (2 * n, "fHBB"[fmt >> 2 & 3]), keys)
        return [(f[i] * step, v[2 * i] * scale + offset, v[2 * i + 1] * slope + zero) for i in range(n)]

    def set_animation(self, name, frames, loop, tracks):
        """tracks: {bone: (nine numbers, None in threes for "keeps its own"; {number: its curve}; its ALONE flag, which
        must be the bone's own: a Mii's bones have the size of its height and weight)}. Replaces the animation or
        adds it."""
        old = self.animations()
        if name in old:
            a = old[name][0]
        else:
            n, first = len(old), self.u("Q", 0x58)[0]
            place = self.copy(first, ANIM * n, ANIM) if n else self.add(bytes(ANIM))
            a = place + ANIM * n
            mode = self.u("I", self.skeleton(self.models()[0]) + 4)[0] & 0x300 if self.models() else self.u("I", place + 4)[0] & 0x300
            self.put("4sI", a, b"FSKA", 0x1000 | mode)
            self.point(a + 0x10, self.text(""))
            self.point(0x58, place)
            self.point(0x60, self.dictionary(list(old) + [name]))
            self.put("H", 0xE2, n + 1)
        self.point(a + 8, self.text(name))
        flags = self.u("I", a + 4)[0]
        self.put("I", a + 4, flags | 4 if loop else flags & ~4)
        rows, total = [], 0
        for bone, (numbers, curves, alone) in tracks.items():
            here = [k for k in range(9) if k in curves]
            at = self.add(bytes(CURVE * len(here))) if here else 0
            for q, k in enumerate(here):
                self._write_curve(at + CURVE * q, TARGET[k], curves[k], frames)
            rest = lambda k, plain: plain if numbers[k] is None else numbers[k]
            base = self.add(struct.pack("<10f", *(rest(k, 1.0) for k in range(3)), *(rest(k, 0.0) for k in range(3, 6)), 1.0, *(rest(k, 0.0) for k in range(6, 9))))
            there = lambda k: curves[k] if k in curves else [(0, rest(k, 1.0 if k < 3 else 0.0), 0)]
            bits = transform_bits([[v for k in range(9) for v in (min(x[1] for x in there(k)),)], [max(x[1] for x in there(k)) for k in range(9)]]) if None not in numbers else 0
            if any(k in curves for k in range(3)) and not all(curves.get(k) == curves.get(0) for k in range(3)):
                bits &= ~(3 << 24)
            has = sum(bit for bit, k in ((8, 0), (0x10, 3), (0x20, 6)) if numbers[k] is not None)
            rows.append((bone, at, base, has | bits | sum(1 << CURVE_BIT[k] for k in here) | alone, len(here), total))
            total += len(here)
        first = self.add(bytes(TRACK * len(rows)))
        for j, (bone, curves, base, bits, count, start) in enumerate(rows):
            t = first + TRACK * j
            self.point(t, self.text(bone))
            self.point(t + 8, curves)
            self.point(t + 0x10, base)
            self.put("I4B2I", t + 0x28, bits, 3, 6, count, 7, start, 0)
        self.point(a + 0x20, self.add(b"\xff\xff" * len(rows)))
        self.point(a + 0x28, first)
        self.put("3IH", a + 0x40, frames, total, total * (4 * (frames + 1) + 28 + 7 & ~7), len(rows))

    def _write_curve(self, c, target, keys, frames):
        n = len(keys)
        whole = all(abs(f - round(f)) < 1e-6 for f, _, _ in keys)
        if whole and frames < 256:
            fmt, step, raw = 2, 0.0, struct.pack("<%dB" % n, *(round(f) for f, _, _ in keys))
        elif frames < 2048:
            fmt, step, raw = 1, 0.0, struct.pack("<%dH" % n, *(round(f * 32) for f, _, _ in keys))
        else:
            step = max(1.0, frames / 65535)
            fmt, raw = 0x401, struct.pack("<%dH" % n, *(round(f / step) for f, _, _ in keys))
        at = self.add(raw, 4)
        ranges = []
        for k in (1, 2):
            low, high = min(x[k] for x in keys), max(x[k] for x in keys)
            ranges.append(((high - low) / 65535 or 1.0, low))
        (scale, offset), (slope, zero) = ranges
        body = struct.pack("<2f", slope, zero) + b"".join(struct.pack("<2H", min(65535, round((v - offset) / scale)), min(65535, round((s - zero) / slope))) for _, v, s in keys)
        self.point(c, at)
        self.point(c + 8, self.add(body, 4))
        self.put("2HI6f", c + 0x10, 0x4804 | fmt, n, target, 0.0, float(frames), step, scale, offset, 0.0)


def pose(track, own, frame):
    """A track's nine numbers at one frame; own: the bone at rest."""
    numbers, curves, _ = track
    return tuple(value(curves[k], frame) if k in curves else own[k] if numbers[k] is None else numbers[k] for k in range(9))
