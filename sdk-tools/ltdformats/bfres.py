"""BFRES (version 10.2, this game's model files): the shapes of a model out to OBJ and new shapes back in.

A file holds models (FMDL: often a second one for wearing a hat), a model holds shapes (FSHP: one mesh with one material) and
each shape has its vertices (FVTX: one buffer per attribute, _p0 position, _n0 normal, _t0 tangent, _u0 picture position, _i0
and _w0 bones, ...) and up to three meshes (index lists: near, middle, far, all in the same vertex buffers). Everything but the
buffers stays where it is when a shape is replaced; the buffers come after it, then the memory pool and the relocation table.
Checked by building the game's own files again without a change: byte for byte the same.
"""
import math
import struct

MESH, SHAPE, MODEL, BONE = 0x38, 0x60, 0x78, 0x58
FAR = 0x100                                                   # alignment of the index lists and vertex buffers


def _half(v):
    return max(-65504.0, min(65504.0, v))


# attribute formats: code -> (bytes, decode to a tuple of numbers, encode)
def _snorm(bits):
    top = (1 << (bits - 1)) - 1
    return top


def _dec_10(b):
    v = struct.unpack("<I", b)[0]
    sign = lambda x, n: x - (1 << n) if x >> (n - 1) else x
    return tuple(max(-1.0, sign(v >> (10 * i) & 0x3FF, 10) / 511) for i in range(3)) + (float(max(-1, sign(v >> 30, 2))),)


def _enc_10(t):
    out = 0
    for i in range(3):
        out |= (round(max(-1.0, min(1.0, t[i])) * 511) & 0x3FF) << (10 * i)
    w = t[3] if len(t) > 3 else 0
    return struct.pack("<I", out | ((1 if w > 0 else 3 if w < 0 else 0) << 30))


def _plain(fmt, scale=None):
    size = struct.calcsize("<" + fmt)
    if scale is None:
        return (size, lambda b: struct.unpack("<" + fmt, b), lambda t: struct.pack("<" + fmt, *map(_half, t)) if "e" in fmt else struct.pack("<" + fmt, *t))
    low = -scale if fmt[-1].islower() else 0
    return (size, lambda b: tuple(max(-1.0, x / scale) for x in struct.unpack("<" + fmt, b)),
            lambda t: struct.pack("<" + fmt, *(max(low, min(scale, round(x * scale))) for x in t)))


FORMATS = {0x518: _plain("3f"), 0x517: _plain("2f"), 0x519: _plain("4f"), 0x515: _plain("4e"), 0x512: _plain("2e"), 0x20E: (4, _dec_10, _enc_10),
           0x109: _plain("2B", 255), 0x112: _plain("2H", 65535), 0x212: _plain("2h", 32767), 0x10B: _plain("4B", 255), 0x20B: _plain("4b", 127),
           0x302: _plain("B"), 0x309: _plain("2B"), 0x30B: _plain("4B")}


class Shape:
    def __init__(self, f, model, at):
        d = f.data
        u = f.u
        self.file, self.model, self.at = f, model, at
        self.name = f.string(u("Q", at + 8)[0])
        self.skin, self.lods = u("2B", at + 0x5A)
        self.bone = u("H", at + 0x54)[0]
        v = self.vtx = u("Q", at + 0x10)[0]
        if d[at:at + 4] != b"FSHP" or d[v:v + 4] != b"FVTX":
            raise ValueError("not a shape")
        attributes, buffers = u("2B", v + 0x4C)
        self.offset, self.count = u("I", v + 0x48)[0], u("I", v + 0x50)[0]
        self.size_at = u("Q", v + 0x30)[0]
        self.strides = [u("I", u("Q", v + 0x38)[0] + 16 * k)[0] for k in range(buffers)]
        self.attributes = {}                                  # name -> (format, offset in the buffer's row, buffer)
        for k in range(attributes):
            a = u("Q", v + 8)[0] + 16 * k
            self.attributes[f.string(u("Q", a)[0])] = (struct.unpack_from(">H", d, a + 8)[0],) + u("2H", a + 12)
        self.buffers, o = [], f.base + self.offset
        for k, stride in enumerate(self.strides):
            size = u("I", self.size_at + 16 * k)[0]
            if size != stride * self.count:
                raise ValueError("%s: a vertex buffer of an unknown layout" % self.name)
            self.buffers.append(d[o:o + size])
            o += size + (-size % FAR)
        self.meshes = []                                      # (position of its record, first vertex, index bytes, index format, submesh record)
        for k in range(self.lods):
            e = u("Q", at + 0x18)[0] + MESH * k
            sub, _, _, size_at = u("4Q", e)
            off, primitive, fmt, count, first = u("5I", e + 0x20)
            if primitive != 3 or fmt not in (1, 2) or u("H", e + 0x34)[0] != 1:
                raise ValueError("%s: a mesh of a kind the SDK does not know" % self.name)
            width = 2 if fmt == 1 else 4
            self.meshes.append({"at": e, "first": first, "raw": d[f.base + off:f.base + off + count * width], "width": width, "sub": sub, "size_at": size_at, "off": off})
        self.changed = False

    def rows(self, name):
        """An attribute as tuples, one per vertex."""
        fmt, off, buf = self.attributes[name]
        if fmt not in FORMATS:
            raise ValueError("%s: %s has the format 0x%x, which the SDK does not know" % (self.name, name, fmt))
        size, dec, _ = FORMATS[fmt]
        stride, raw = self.strides[buf], self.buffers[buf]
        return [dec(raw[i * stride + off:i * stride + off + size]) for i in range(self.count)]

    def triangles(self, lod=0):
        m = self.meshes[lod]
        ids = struct.unpack("<%d%s" % (len(m["raw"]) // m["width"], "H" if m["width"] == 2 else "I"), m["raw"])
        return [tuple(i + m["first"] for i in ids[k:k + 3]) for k in range(0, len(ids) - 2, 3)]

    def near(self):
        """The near mesh alone: (positions, normals, picture positions or None, triangles)."""
        tri = self.triangles()
        used = sorted({i for t in tri for i in t})
        at = {i: n for n, i in enumerate(used)}
        take = lambda name, n: [r[:n] for r in (lambda rows: (rows[i] for i in used))(self.rows(name))] if name in self.attributes else None
        return take("_p0", 3), take("_n0", 3), take("_u0", 2), [tuple(at[i] for i in t) for t in tri]

    def place(self):
        """Where the shape sits in its model: a 3x4 matrix, None when it is there already (a shape on several bones is)."""
        m = self.file.bones(self.model)[self.bone] if self.skin == 0 else None
        return None if m is None or all(abs(x - y) < 1e-6 for r, s in zip(m, UNIT) for x, y in zip(r, s)) else m

    def held(self):
        """The bones every point hangs on: [[(bone, share), ...]]."""
        if self.skin == 0:
            return [[(self.bone, 1.0)]] * self.count
        bones = self.file.moving(self.model)[0]
        shares = self.rows("_w0") if "_w0" in self.attributes else [(1.0,)] * self.count
        n = self.skin                                              # how many of them count; what comes after is filler (often a 1)
        return [[(bones[int(i)], w) for i, w in zip(ids[:n], row[:n]) if w > 0] or [(bones[int(ids[0])], 1.0)] for ids, row in zip(self.rows("_i0"), shares)]

    def _own_space(self):
        """For a shape whose points each hang on one bone: that bone's place, per point (they are stored in the bone's space)."""
        bones, smooth = self.file.moving(self.model)
        world = self.file.bones(self.model)
        return [UNIT if int(i[0]) < smooth else world[bones[int(i[0])]] for i in self.rows("_i0")]

    def placed(self):
        """near(), where it sits in its model: a head and the hair of another model then fit together."""
        if self.skin == 1:
            used = sorted({i for t in self.triangles() for i in t})
            at, own = {i: n for n, i in enumerate(used)}, self._own_space()
            rows = {n: self.rows(n) for n in ("_p0", "_n0", "_u0") if n in self.attributes}
            return ([move(own[i], rows["_p0"][i]) for i in used], [turn(own[i], rows["_n0"][i]) for i in used] if "_n0" in rows else None,
                    [rows["_u0"][i][:2] for i in used] if "_u0" in rows else None, [tuple(at[i] for i in t) for t in self.triangles()])
        p, n, u, t = self.near()
        m = self.place()
        return (p, n, u, t) if m is None else ([move(m, x) for x in p], [turn(m, x) for x in n] if n else n, u, t)

    def replace_placed(self, positions, normals, uvs, triangles, held=None, more=None):
        m = self.place()
        if m is not None:
            m = inverse(m)
            positions, normals = [move(m, x) for x in positions], [turn(m, x) for x in normals]
        self.replace(positions, normals, uvs, triangles, held, more)

    def replace(self, positions, normals, uvs, triangles, held=None, more=None):
        """A new mesh for every distance. Tangents are worked out; whatever else a vertex has (bones, colours, ...) comes from the
        nearest vertex of the old mesh. held: per point the numbers of its bones in the skeleton's list and their shares (see
        rig.Rig.matrices), with the balls around them already in the file; more: other attributes, {"_u1": rows}. The points of a
        shape that hang on one bone each are given in the model's space, all others as the file has them."""
        if not triangles:
            raise ValueError("%s: no faces" % self.name)
        if len(positions) > 65535:
            raise ValueError("%s: %d vertices, at most 65535" % (self.name, len(positions)))
        used = sorted({i for t in self.triangles() for i in t})
        old = self.rows("_p0")
        if self.skin == 1:
            old = [move(m, p) for m, p in zip(self._own_space(), old)]
        near = nearest([old[i][:3] for i in used], positions)
        near = [used[n] for n in near]
        self.grown = 0.0 if held else max(math.dist(p, old[n][:3]) for p, n in zip(positions, near))
        if uvs is None and "_u0" in self.attributes:
            flat = self.rows("_u0")
            uvs = [flat[n][:2] for n in near]
        made = {"_p0": positions, "_n0": normals, "_u0": uvs, **(more or {})}
        if "_t0" in self.attributes:
            made["_t0"] = tangents(positions, normals, uvs, triangles)
        if self.skin == 1:                                     # into the space of the bone each point hangs on
            bones, smooth = self.file.moving(self.model)
            if held is None:
                rows = self.rows("_i0")
                held = [[(k, 1.0)] for k in self._as_pieces([int(rows[n][0]) for n in near], positions, triangles, rows)]
            back = {k: UNIT if k < smooth else inverse(self.file.bones(self.model)[bones[k]]) for k in {h[0][0] for h in held}}
            made["_p0"] = [move(back[h[0][0]], p) for h, p in zip(held, positions)]
            for name in ("_n0", "_t0"):
                if made.get(name):
                    made[name] = [turn(back[h[0][0]], v) + tuple(v[3:]) for h, v in zip(held, made[name])]
        if held is not None and self.skin:
            wide = {0x302: 1, 0x309: 2, 0x30B: 4}[self.attributes["_i0"][0]]
            ids, shares = [], []
            for h in held:
                h = sorted(h, key=lambda x: -x[1])[:self.skin]
                total = sum(w for _, w in h)
                parts = [round(255 * w / total) for _, w in h]
                parts[0] += 255 - sum(parts)
                ids.append(tuple(k for k, _ in h) + (0,) * (wide - len(h)))
                shares.append(tuple(x / 255 for x in parts) + (0.0,) * (wide - len(h)))
            made["_i0"] = ids
            if "_w0" in self.attributes:
                made["_w0"] = shares
        out = []
        for buf, (stride, raw) in enumerate(zip(self.strides, self.buffers)):
            rows = [bytearray(raw[n * stride:n * stride + stride]) for n in near]
            for name, (fmt, off, b) in self.attributes.items():
                if b != buf or made.get(name) is None:
                    continue
                if fmt not in FORMATS:
                    raise ValueError("%s: %s has the format 0x%x, which the SDK does not know" % (self.name, name, fmt))
                size, dec, enc = FORMATS[fmt]
                wide = len(dec(bytes(size)))
                for i, value in enumerate(made[name]):
                    value = tuple(value)[:wide]
                    if len(value) < wide:                      # the original's last number (a position's 1, a normal's 0)
                        value += dec(bytes(rows[i][off:off + size]))[len(value):]
                    rows[i][off:off + size] = enc(value)
            out.append(b"".join(rows))
        self.buffers, self.count = out, len(positions)
        ids = struct.pack("<%dH" % (3 * len(triangles)), *(i for t in triangles for i in t))
        for m in self.meshes:
            m.update(first=0, raw=ids, width=2, shared=True)
        lo = [min(p[c] for p in positions) for c in range(3)]
        hi = [max(p[c] for p in positions) for c in range(3)]
        self.box = [(a + b) / 2 for a, b in zip(lo, hi)] + [(b - a) / 2 for a, b in zip(lo, hi)]
        self.ball = self.box[:3] + [max(math.dist(p, self.box[:3]) for p in positions)]
        if self.skin == 1:                                     # the boxes are in the bone's space, like the points
            p = made["_p0"]
            lo, hi = ([f(q[c] for q in p) for c in range(3)] for f in (min, max))
            self.box = [(a + b) / 2 for a, b in zip(lo, hi)] + [(b - a) / 2 for a, b in zip(lo, hi)]
        self.changed = True

    def _as_pieces(self, numbers, positions, triangles, rows):
        """A solid thing hangs on one bone, not on two: when the old mesh is like that, every connected piece of the new one takes the
        bone most of its points are near to."""
        if any(len({rows[i][0] for i in t}) > 1 for t in self.triangles()):
            return numbers
        up, spot = list(range(len(positions))), {}
        def top(i):
            while up[i] != i:
                up[i] = i = up[up[i]]
            return i
        for i, p in enumerate(positions):
            up[top(i)] = top(spot.setdefault(tuple(round(x, 4) for x in p), i))
        for a, b, c in triangles:
            up[top(a)] = top(b)
            up[top(b)] = top(c)
        votes = {}
        for i, k in enumerate(numbers):
            v = votes.setdefault(top(i), {})
            v[k] = v.get(k, 0) + 1
        return [max(votes[top(i)], key=votes[top(i)].get) for i in range(len(numbers))]


class Bfres:
    def __init__(self, data):
        self.data = bytes(data)
        u = self.u = lambda fmt, at: struct.unpack_from("<" + fmt, self.data, at)
        if self.data[:8] != b"FRES    " or u("H", 0xA)[0] != 10:
            raise ValueError("not a model file of this game (BFRES 10)")
        self.info, self.pool, self.rlt = u("Q", 0xB0)[0], u("Q", 0xA8)[0], u("I", 0x18)[0]
        self.models = []
        first = u("Q", 0x28)[0]
        if not self.info or self.data[self.rlt:self.rlt + 4] != b"_RLT":       # animations, or a skeleton alone (BodySkeleton)
            self.base = 0
            self.models = [(self.string(u("Q", first + MODEL * m + 8)[0]), []) for m in range(u("H", 0xDC)[0])]
            return
        self.base = u("Q", self.info + 8)[0]
        for m in range(u("H", 0xDC)[0]):
            at = first + MODEL * m
            shapes = u("Q", at + 0x28)[0]
            model = self.string(u("Q", at + 8)[0])
            self.models.append((model, [Shape(self, model, shapes + SHAPE * i) for i in range(u("H", at + 0x6A)[0])]))

    parse = classmethod(lambda cls, data: cls(data))

    def string(self, at):
        n = self.u("H", at)[0]
        return self.data[at + 2:at + 2 + n].decode("ascii", "replace")

    def shapes(self):
        return [s for _, shapes in self.models for s in shapes]

    def moving(self, model):
        """The bones that move points, in the order the points count them, and how many of them are smooth (points in the model's space;
        the points of the others are in the bone's own space)."""
        n = [m for m, _ in self.models].index(model)
        k = self.u("Q", self.u("Q", 0x28)[0] + MODEL * n + 0x18)[0]
        smooth, rigid = self.u("2H", k + 0x3A)
        return self.u("%dH" % (smooth + rigid), self.u("Q", k + 0x18)[0]) if smooth + rigid else (), smooth

    def bones(self, model):
        """The bones of a model at rest, as 3x4 matrices in the model's space."""
        n = [m for m, _ in self.models].index(model)
        k = self.u("Q", self.u("Q", 0x28)[0] + MODEL * n + 0x18)[0]
        if self.data[k:k + 4] != b"FSKL":
            raise ValueError("%s: no skeleton" % model)
        flags, first, out = self.u("I", k + 4)[0], self.u("Q", k + 0x10)[0], []
        for i in range(self.u("H", k + 0x38)[0]):
            b = first + BONE * i
            parent = self.u("h", b + 0x22)[0]
            sx, sy, sz, x, y, z, w, tx, ty, tz = self.u("10f", b + 0x30)
            r = turned(x, y, z) if flags & 0x1000 else spun(x, y, z, w)
            m = [[r[a][0] * sx, r[a][1] * sy, r[a][2] * sz, (tx, ty, tz)[a]] for a in range(3)]
            if 0 <= parent < i:
                q = out[parent]
                m = [[sum(q[a][c] * m[c][b] for c in range(3)) + (q[a][3] if b == 3 else 0) for b in range(4)] for a in range(3)]
            out.append(m)
        return out

    def build(self):
        if not self.base:
            return self.data
        out = bytearray(self.data[:self.base])
        put = lambda fmt, at, *v: struct.pack_into("<" + fmt, out, at, *v)
        # index lists, in the file's order (a new shape has one list for all its distances)
        body = bytearray()
        lists = sorted((m["off"], n, k, s, m) for n, s in enumerate(self.shapes()) for k, m in enumerate(s.meshes))
        shared = {}
        for _, n, k, s, m in lists:
            key = n if m.get("shared") else (m["off"],)
            if key in shared:
                off = shared[key]
            else:
                body += bytes(-len(body) % FAR)
                off = shared[key] = len(body)
                body += m["raw"]
            count = len(m["raw"]) // m["width"]
            put("5I", m["at"] + 0x20, off, 3, 1 if m["width"] == 2 else 2, count, m["first"])
            put("I", m["size_at"], len(m["raw"]))
            put("2I", m["sub"], 0, count)
        body += bytes(-len(body) % FAR)
        indices = len(body)
        # vertex buffers
        for s in sorted(self.shapes(), key=lambda s: s.offset):
            body += bytes(-len(body) % FAR)
            put("I", s.vtx + 0x48, len(body))
            put("I", s.vtx + 0x50, s.count)
            for k, raw in enumerate(s.buffers):
                put("I", s.size_at + 16 * k, len(raw))
                body += raw + bytes(-len(raw) % FAR)
            if s.changed:
                boxes, balls = self.u("Q", s.at + 0x38)[0], self.u("Q", s.at + 0x40)[0]
                for k in range(s.lods):
                    put("6f", boxes + 48 * k, *s.box)
                    put("6f", boxes + 48 * k + 24, *s.box)
                if s.skin == 0:                                # one ball; a shape on several bones has one around each bone
                    put("4f", balls, *s.ball)
                else:
                    for k in range(self.u("H", s.at + 0x58)[0]):
                        put("f", balls + 16 * k + 12, self.u("f", balls + 16 * k + 12)[0] + s.grown)
        body += bytes(-len(body) % FAR)
        body += bytes(-len(body) % 0x1000)
        # what comes after the buffers: the memory pool and the relocation table, whose sections move along
        pool = self.base + len(body)
        rlt = pool + (self.rlt - self.pool)
        out += body + self.data[self.pool:]
        put("I", self.info + 4, len(body))
        put("I", 0x18, rlt)
        put("I", 0x1C, len(out))
        put("Q", 0xA8, pool)
        for s in self.shapes():
            put("Q", s.vtx + 0x18, pool)
            for m in s.meshes:
                put("Q", m["at"] + 8, pool)
        put("I", rlt + 4, rlt)
        sections = [(self.base, indices), (self.base + indices, len(body) - indices), (pool, 0), (pool, self.rlt - self.pool), (rlt, 0)]
        for k, (at, size) in enumerate(sections, 1):
            put("2I", rlt + 16 + 24 * k + 8, at, size)
        return bytes(out)


UNIT = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]]


def turned(x, y, z):
    """Three angles as a 3x3 matrix: first around x, then y, then z."""
    cx, cy, cz, sn, sm, sl = math.cos(x), math.cos(y), math.cos(z), math.sin(x), math.sin(y), math.sin(z)
    return [[cy * cz, sn * sm * cz - cx * sl, cx * sm * cz + sn * sl], [cy * sl, sn * sm * sl + cx * cz, cx * sm * sl - sn * cz], [-sm, sn * cy, cx * cy]]


def spun(x, y, z, w):
    """A quaternion as a 3x3 matrix."""
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]


def move(m, p):
    return tuple(r[0] * p[0] + r[1] * p[1] + r[2] * p[2] + r[3] for r in m)


def turn(m, n):
    """A normal: by the matrix without its shift (and its size: a stretched bone is not used for these parts)."""
    v = tuple(r[0] * n[0] + r[1] * n[1] + r[2] * n[2] for r in m)
    size = math.sqrt(sum(x * x for x in v)) or 1.0
    return tuple(x / size for x in v)


def inverse(m):
    a, b, c = (r[:3] for r in m)
    det = a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])
    if abs(det) < 1e-12:
        raise ValueError("a bone of size 0")
    i = [[(b[1] * c[2] - b[2] * c[1]) / det, (a[2] * c[1] - a[1] * c[2]) / det, (a[1] * b[2] - a[2] * b[1]) / det],
         [(b[2] * c[0] - b[0] * c[2]) / det, (a[0] * c[2] - a[2] * c[0]) / det, (a[2] * b[0] - a[0] * b[2]) / det],
         [(b[0] * c[1] - b[1] * c[0]) / det, (a[1] * c[0] - a[0] * c[1]) / det, (a[0] * b[1] - a[1] * b[0]) / det]]
    return [r + [-sum(r[k] * m[k][3] for k in range(3))] for r in i]


def nearest(points, queries):
    """For each query the number of the nearest point (a grid of cells: no other package needed)."""
    lo = [min(p[c] for p in points) for c in range(3)]
    span = max(max(p[c] for p in points) - lo[c] for c in range(3)) or 1.0
    cell = span / max(1, round(len(points) ** (1 / 3) * 1.5))
    grid = {}
    for n, p in enumerate(points):
        grid.setdefault(tuple(int((p[c] - lo[c]) / cell) for c in range(3)), []).append(n)
    top = [max(k[c] for k in grid) for c in range(3)]
    out = []
    for q in queries:
        at = [min(top[c], max(0, int((q[c] - lo[c]) // cell))) for c in range(3)]
        best, far, r = None, 0.0, 0
        while best is None or (r - 1) * cell < far:
            for x in range(at[0] - r, at[0] + r + 1):
                for y in range(at[1] - r, at[1] + r + 1):
                    edge = abs(x - at[0]) == r or abs(y - at[1]) == r
                    for z in range(at[2] - r, at[2] + r + 1) if edge else (at[2] - r, at[2] + r):
                        for n in grid.get((x, y, z), ()):
                            d = math.dist(points[n], q)
                            if best is None or d < far:
                                best, far = n, d
            r += 1
            if r > max(top) + 2:
                break
        out.append(best)
    return out


def fronts(mesh, points):
    """For each (x, y) the foremost surface of a mesh there, seen from the front: (z, triangle), None beside the mesh."""
    p, tri = mesh[0], mesh[3]
    lo = [min(q[c] for q in p) for c in (0, 1)]
    cells = max(1, min(64, round(len(tri) ** 0.5)))
    step = [(max(q[c] for q in p) - lo[c]) / cells or 1.0 for c in (0, 1)]
    cell = lambda v, c: max(0, min(cells - 1, int((v - lo[c]) // step[c])))
    grid = {}
    for n, t in enumerate(tri):
        xs, ys = [p[i][0] for i in t], [p[i][1] for i in t]
        for x in range(cell(min(xs), 0), cell(max(xs), 0) + 1):
            for y in range(cell(min(ys), 1), cell(max(ys), 1) + 1):
                grid.setdefault((x, y), []).append(n)
    out = []
    for q in points:
        x, y, best = q[0], q[1], None
        for n in grid.get((cell(x, 0), cell(y, 1)), ()):
            (ax, ay, az), (bx, by, bz), (cx, cy, cz) = (p[i] for i in tri[n])
            d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
            if abs(d) < 1e-14:
                continue
            u, v = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / d, ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / d
            if u >= -1e-6 and v >= -1e-6 and u + v <= 1 + 1e-6:
                z = u * az + v * bz + (1 - u - v) * cz
                if best is None or z > best[0]:
                    best = (z, n)
        out.append(best)
    return out


def covered(sheet, solid):
    """How many points of a sheet lie behind the front of a solid shape."""
    return sum(f is not None and p[2] < f[0] - 1e-4 for p, f in zip(sheet[0], fronts(solid, sheet[0])))


def follow(sheet, old, new, gap=0.002):
    """A sheet that hangs in front of the shape `old`, moved to hang the same way in front of `new`."""
    p = sheet[0]
    was, now = fronts(old, p), fronts(new, p)
    known = [i for i in range(len(p)) if was[i] and now[i]]
    if not known:
        return sheet
    at = nearest([(p[i][0], p[i][1], 0.0) for i in known], [(q[0], q[1], 0.0) for q in p])
    z = [q[2] + now[known[k]][0] - was[known[k]][0] for q, k in zip(p, at)]
    z = [max(v, f[0] + gap) if f else v for v, f in zip(z, now)]
    out = [q for q, f in zip(new[0], fronts(new, new[0])) if f and f[0] - q[2] < 1e-6]        # what can be seen from the front
    for _ in range(8):                                         # the sheet is coarser than the head: nothing pokes through between its points
        moved = False
        for q, f in zip(out, fronts(([(a[0], a[1], v) for a, v in zip(p, z)], None, None, sheet[3]), out)):
            if f and f[0] < q[2] + gap / 2:
                moved = True
                for i in sheet[3][f[1]]:
                    z[i] = max(z[i], z[i] + q[2] + gap / 2 - f[0])
        if not moved:
            break
    return ([(q[0], q[1], v) for q, v in zip(p, z)],) + tuple(sheet[1:])


def tangents(positions, normals, uvs, triangles):
    """Per vertex (x, y, z, side): the direction in which a picture runs to the right."""
    if uvs is None:
        return [(1.0, 0.0, 0.0, 1.0)] * len(positions)
    right, down = [[0.0] * 3 for _ in positions], [[0.0] * 3 for _ in positions]
    for a, b, c in triangles:
        pa, pb, pc = positions[a], positions[b], positions[c]
        u1, v1, u2, v2 = uvs[b][0] - uvs[a][0], uvs[b][1] - uvs[a][1], uvs[c][0] - uvs[a][0], uvs[c][1] - uvs[a][1]
        area = u1 * v2 - u2 * v1
        if abs(area) < 1e-12:
            continue
        for k in range(3):
            e1, e2 = pb[k] - pa[k], pc[k] - pa[k]
            t, s = (e1 * v2 - e2 * v1) / area, (e2 * u1 - e1 * u2) / area
            for i in (a, b, c):
                right[i][k] += t
                down[i][k] += s
    out = []
    for n, t, s in zip(normals, right, down):
        dot = sum(x * y for x, y in zip(n, t))
        t = [x - y * dot for x, y in zip(t, n)]
        size = math.sqrt(sum(x * x for x in t))
        if size < 1e-9:                                        # no picture direction here: any one along the surface
            k = min(range(3), key=lambda c: abs(n[c]))
            t = [(1.0 if c == k else 0.0) - n[c] * n[k] for c in range(3)]
            size = math.sqrt(sum(x * x for x in t)) or 1.0
        t = [x / size for x in t]
        cross = (n[1] * t[2] - n[2] * t[1], n[2] * t[0] - n[0] * t[2], n[0] * t[1] - n[1] * t[0])
        out.append((t[0], t[1], t[2], -1.0 if sum(x * y for x, y in zip(cross, s)) > 0 else 1.0))
    return out


# ---------------------------------------------------------------- OBJ
def to_obj(objects, note=""):
    """{name: (positions, normals, picture positions or None, triangles)} as OBJ text."""
    out, base = ["# " + note] if note else [], [1, 1, 1]
    for name, (p, n, t, tri) in objects.items():
        out.append("o " + name)
        out += ["v %.6g %.6g %.6g" % tuple(x) for x in p]
        out += ["vt %.6g %.6g" % (x[0], 1 - x[1]) for x in t or []]
        out += ["vn %.4f %.4f %.4f" % tuple(x) for x in n or []]
        for f in tri:
            out.append("f " + " ".join("%d/%s/%s" % (i + base[0], i + base[1] if t else "", i + base[2] if n else "") for i in f))
        base = [base[0] + len(p), base[1] + len(t or []), base[2] + len(n or [])]
    return "\n".join(out) + "\n"


def from_obj(text):
    """{object name: (positions, normals, uvs or None, triangles)}; faces with more corners are cut into triangles."""
    v, vt, vn, objects, faces = [], [], [], {}, None
    for number, line in enumerate(text.splitlines(), 1):
        w = line.split()
        if not w or w[0].startswith("#"):
            continue
        try:
            if w[0] == "v":
                v.append(tuple(map(float, w[1:4])))
            elif w[0] == "vt":
                vt.append((float(w[1]), 1 - float(w[2])))
            elif w[0] == "vn":
                vn.append(tuple(map(float, w[1:4])))
            elif w[0] == "o" or w[0] == "g" and faces is None:
                faces = objects.setdefault(" ".join(w[1:]), [])
            elif w[0] == "f":
                if faces is None:
                    faces = objects.setdefault("", [])
                corners = []
                for c in w[1:]:
                    ids = [int(x) if x else 0 for x in (c.split("/") + ["", ""])[:3]]
                    ids = [i + len(k) + 1 if i < 0 else i for i, k in zip(ids, (v, vt, vn))]
                    if not 0 < ids[0] <= len(v) or not 0 <= ids[1] <= len(vt) or not 0 <= ids[2] <= len(vn):
                        raise ValueError("a face with a point that does not exist")
                    corners.append(tuple(ids))
                faces += [(corners[0], corners[i], corners[i + 1]) for i in range(1, len(corners) - 1)]
        except (ValueError, IndexError) as e:
            raise ValueError("line %d: %s" % (number, e))
    out = {}
    for name, tris in objects.items():
        if not tris:
            continue
        tris = [t for t in tris if len({c[0] for c in t}) == 3]
        smooth = {}
        if any(c[2] == 0 for t in tris for c in t):            # no normals in the file: soft ones
            for t in tris:
                a, b, c = (v[x[0] - 1] for x in t)
                e, f = [y - x for x, y in zip(a, b)], [y - x for x, y in zip(a, c)]
                cross = (e[1] * f[2] - e[2] * f[1], e[2] * f[0] - e[0] * f[2], e[0] * f[1] - e[1] * f[0])
                for x in t:
                    s = smooth.setdefault(x[0], [0.0] * 3)
                    for k in range(3):
                        s[k] += cross[k]
        at, order = {}, []
        for t in tris:
            for c in t:
                if c not in at:
                    at[c] = len(order)
                    order.append(c)
        normals = []
        for c in order:
            n = vn[c[2] - 1] if c[2] else smooth[c[0]]
            size = math.sqrt(sum(x * x for x in n)) or 1.0
            normals.append(tuple(x / size for x in n))
        out[name] = ([v[c[0] - 1] for c in order], normals, [vt[c[1] - 1] for c in order] if all(c[1] for c in order) else None,
                     [tuple(at[c] for c in t) for t in tris])
    return out
