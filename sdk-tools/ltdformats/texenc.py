"""Texture encoders for the formats this game stores, so an edited texture keeps its own format (the game's UI did not
take an RGBA8 texture in place of a BC4 one: tested 18 Dec 2026). Pure Python; quality is "good, not best".

- BC4 / BC5 (unsigned and signed), BC1, BC3: endpoints from the block's range / principal axis, nearest indices.
- ASTC (LDR, any 2D footprint): one partition, endpoint mode 8 (RGB) or 12 (RGBA), no dual plane. The block mode, the
  weight / colour quantisation and the integer-sequence tables are derived from the same rules as the port's decoder
  (tex_decode.c), and one mode is chosen per texture by trying the legal ones on a sample of its blocks. Uniform blocks are
  written as void-extent blocks. Every result can be checked by decoding it with the port's own decoder (ltdtex).
Input: RGBA8 bytes of one level (w*h*4, stored channel order). Output: the level's blocks in rows (linear, before swizzle).
"""
import ctypes
import functools
import math
import random
import sys

# ---------------------------------------------------------------- BC4 / BC5


def _bc4_block(vals, signed):
    hi, lo = max(vals), min(vals)
    if signed:
        enc = lambda v: v & 0xFF
    else:
        enc = lambda v: v
    if hi == lo:
        return bytes([enc(hi), enc(lo)]) + b"\0" * 6
    pal = [hi, lo] + [((7 - i) * hi + i * lo) // 7 if not signed else int(round(((7 - i) * hi + i * lo) / 7)) for i in range(1, 7)]
    bits = 0
    for i, v in enumerate(vals):
        best = min(range(8), key=lambda k: abs(pal[k] - v))
        bits |= best << (3 * i)
    return bytes([enc(hi), enc(lo)]) + bits.to_bytes(6, "little")


def _blocks(rgba, w, h, bw, bh):
    """Yields each block's texels (list of (r, g, b, a)), rows of blocks, edges clamped."""
    for by in range(0, h, bh):
        ys = [min(by + y, h - 1) for y in range(bh)]
        for bx in range(0, w, bw):
            xs = [min(bx + x, w - 1) for x in range(bw)]
            yield [tuple(rgba[(y * w + x) * 4:(y * w + x) * 4 + 4]) for y in ys for x in xs]


def _snorm(u):
    """0..255 as exported (decoder maps -1..1 to 0..255, 0 -> 128) back to a signed byte value -127..127."""
    return max(-127, min(127, round(u * 254 / 255) - 127))


def encode_bc4(rgba, w, h, signed=False, channel=0):
    out = bytearray()
    for texels in _blocks(rgba, w, h, 4, 4):
        vals = [t[channel] for t in texels]
        out += _bc4_block([_snorm(v) for v in vals] if signed else vals, signed)
    return bytes(out)


def encode_bc5(rgba, w, h, signed=False):
    r = encode_bc4(rgba, w, h, signed, 0)
    g = encode_bc4(rgba, w, h, signed, 1)
    return b"".join(r[i:i + 8] + g[i:i + 8] for i in range(0, len(r), 8))


# ---------------------------------------------------------------- BC1 / BC3
def _565(c):
    return ((c[0] * 31 + 127) // 255) << 11 | ((c[1] * 63 + 127) // 255) << 5 | ((c[2] * 31 + 127) // 255)


def _un565(v):
    r, g, b = (v >> 11) & 31, (v >> 5) & 63, v & 31
    return ((r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2))


def _bc1_block(texels):
    lum = [t[0] * 3 + t[1] * 6 + t[2] for t in texels]
    c0, c1 = texels[lum.index(max(lum))][:3], texels[lum.index(min(lum))][:3]
    a, b = _565(c0), _565(c1)
    if a < b:
        a, b = b, a
    if a == b:
        return a.to_bytes(2, "little") + b.to_bytes(2, "little") + b"\0" * 4
    e0, e1 = _un565(a), _un565(b)
    pal = [e0, e1, tuple((2 * x + y) // 3 for x, y in zip(e0, e1)), tuple((x + 2 * y) // 3 for x, y in zip(e0, e1))]
    bits = 0
    for i, t in enumerate(texels):
        best = min(range(4), key=lambda k: sum((pal[k][c] - t[c]) ** 2 for c in range(3)))
        bits |= best << (2 * i)
    return a.to_bytes(2, "little") + b.to_bytes(2, "little") + bits.to_bytes(4, "little")


def encode_bc1(rgba, w, h):
    return b"".join(_bc1_block(t) for t in _blocks(rgba, w, h, 4, 4))


def encode_bc3(rgba, w, h):
    out = bytearray()
    for texels in _blocks(rgba, w, h, 4, 4):
        out += _bc4_block([t[3] for t in texels], False) + _bc1_block(texels)
    return bytes(out)


# ---------------------------------------------------------------- ASTC tables (from the decoder's rules)
LEVELS = [2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96, 128, 160, 192, 256]


def _ise(level):
    if level % 3 == 0 and ((level // 3) & (level // 3 - 1)) == 0:
        return (level // 3).bit_length() - 1, 1, 0
    if level % 5 == 0 and ((level // 5) & (level // 5 - 1)) == 0:
        return (level // 5).bit_length() - 1, 0, 1
    return level.bit_length() - 1, 0, 0


def _cost(level, n):
    b, t, q = _ise(level)
    return b * n + ((n * 8 + 4) // 5 if t else (n * 7 + 2) // 3 if q else 0)


def _rep8(v, b):
    r = v << (8 - b)
    if b == 1:
        return 255 if v else 0
    if b == 2:
        return r | (r >> 2) | (r >> 4) | (r >> 6)
    if b == 3:
        return r | (r >> 3) | (r >> 6)
    return r | (r >> b)


def _unq_color(level, m, tq):
    b, t, q = _ise(level)
    if not t and not q:
        return _rep8(m, b) if b else 0
    A = 0x1FF if m & 1 else 0
    B = 0
    if t:
        C = {1: 204, 2: 93, 3: 44, 4: 22, 5: 11, 6: 5}[b]
        if b == 2:
            x = (m >> 1) & 1; B = (x << 8) | (x << 4) | (x << 2) | (x << 1)
        elif b == 3:
            x = (m >> 1) & 3; B = (x << 7) | (x << 2) | x
        elif b == 4:
            x = (m >> 1) & 7; B = (x << 6) | x
        elif b == 5:
            x = (m >> 1) & 15; B = (x << 5) | (x >> 2)
        elif b == 6:
            x = (m >> 1) & 31; B = (x << 4) | (x >> 4)
    else:
        C = {1: 113, 2: 54, 3: 26, 4: 13, 5: 6}[b]
        if b == 2:
            x = (m >> 1) & 1; B = (x << 8) | (x << 3) | (x << 2)
        elif b == 3:
            x = (m >> 1) & 3; B = (x << 7) | (x << 1) | (x >> 1)
        elif b == 4:
            x = (m >> 1) & 7; B = (x << 6) | (x >> 1)
        elif b == 5:
            x = (m >> 1) & 15; B = (x << 5) | (x >> 3)
    T = (tq * C + B) ^ A
    return (A & 0x80) | (T >> 2)


def _unq_weight(level, m, tq):
    b, t, q = _ise(level)
    if not t and not q:
        v = m << (6 - b)
        T = {1: 63 if m else 0, 2: v | (v >> 2) | (v >> 4), 3: v | (v >> 3), 4: v | (v >> 4), 5: v | (v >> 5)}[b]
    elif t:
        if b == 0:
            T = [0, 32, 63][tq]
            return T + 1 if T > 32 else T
        A = 0x7F if m & 1 else 0
        C, B = {1: (50, 0), 2: (23, None), 3: (11, None)}[b]
        if b == 2:
            x = (m >> 1) & 1; B = (x << 6) | (x << 2) | x
        elif b == 3:
            x = (m >> 1) & 3; B = (x << 5) | x
        T = (tq * C + B) ^ A
        T = (A & 0x20) | (T >> 2)
    else:
        if b == 0:
            T = [0, 16, 32, 47, 63][tq]
            return T + 1 if T > 32 else T
        A = 0x7F if m & 1 else 0
        C, B = {1: (28, 0), 2: (13, None)}[b]
        if b == 2:
            x = (m >> 1) & 1; B = (x << 6) | (x << 1)
        T = (tq * C + B) ^ A
        T = (A & 0x20) | (T >> 2)
    return T + 1 if T > 32 else T


def _choices(level, unq):
    """[(value, m, tq)] of every encodable integer of a quantisation level, sorted by value."""
    b, t, q = _ise(level)
    n = 3 if t else 5 if q else 1
    return sorted({(unq(level, m, tq), m, tq) for tq in range(n) for m in range(1 << b)})


def _trit_tables():
    dec = {}
    for T in range(256):
        if ((T >> 2) & 7) == 7:
            C = (((T >> 5) & 7) << 2) | (T & 3); t4 = t3 = 2
        else:
            C = T & 0x1F
            if ((T >> 5) & 3) == 3:
                t4, t3 = 2, (T >> 7) & 1
            else:
                t4, t3 = (T >> 7) & 1, (T >> 5) & 3
        if (C & 3) == 3:
            t2, t1, t0 = 2, (C >> 4) & 1, (((C >> 3) & 1) << 1) | (((C >> 2) & 1) & ~((C >> 3) & 1) & 1)
        elif ((C >> 2) & 3) == 3:
            t2, t1, t0 = 2, 2, C & 3
        else:
            t2, t1, t0 = (C >> 4) & 1, (C >> 2) & 3, (((C >> 1) & 1) << 1) | ((C & 1) & ~((C >> 1) & 1) & 1)
        dec.setdefault((t0, t1, t2, t3, t4), T)
    return dec


def _quint_tables():
    dec = {}
    for Q in range(128):
        if ((Q >> 1) & 3) == 3 and ((Q >> 5) & 3) == 0:
            q0 = q1 = 4
            q2 = ((Q & 1) << 2) | ((((Q >> 4) & 1) & ~(Q & 1) & 1) << 1) | (((Q >> 3) & 1) & ~(Q & 1) & 1)
        else:
            if ((Q >> 1) & 3) == 3:
                q2 = 4; C = (((Q >> 3) & 3) << 3) | ((~(Q >> 5) & 3) << 1) | (Q & 1)
            else:
                q2 = (Q >> 5) & 3; C = Q & 0x1F
            if (C & 7) == 5:
                q1, q0 = 4, (C >> 3) & 3
            else:
                q1, q0 = (C >> 3) & 3, C & 7
        dec.setdefault((q0, q1, q2), Q)
    return dec


_TRITS, _QUINTS = _trit_tables(), _quint_tables()


class _Bits:
    def __init__(self):
        self.v, self.n = 0, 0

    def put(self, value, count):
        self.v |= (value & ((1 << count) - 1)) << self.n
        self.n += count


def _ise_write(out, level, items):
    """items: [(m, tq)]; writes the bounded integer sequence (partial last group: only the parts present)."""
    b, t, q = _ise(level)
    if t:
        for g in range(0, len(items), 5):
            grp = items[g:g + 5]
            T = _TRITS[tuple([tq for _, tq in grp] + [0] * (5 - len(grp)))]
            sizes = [2, 2, 1, 2, 1]
            shift = 0
            for k, (m, _) in enumerate(grp):
                out.put(m, b)
                out.put(T >> shift, sizes[k])
                shift += sizes[k]
    elif q:
        for g in range(0, len(items), 3):
            grp = items[g:g + 3]
            Q = _QUINTS[tuple([tq for _, tq in grp] + [0] * (3 - len(grp)))]
            sizes = [3, 2, 2]
            shift = 0
            for k, (m, _) in enumerate(grp):
                out.put(m, b)
                out.put(Q >> shift, sizes[k])
                shift += sizes[k]
    else:
        for m, _ in items:
            out.put(m, b)


def _block_modes():
    """(grid w, grid h, weight level) -> 11-bit block mode (no dual plane), from the decoder's parse."""
    lo, hi = [2, 3, 4, 5, 6, 8], [10, 12, 16, 20, 24, 32]
    modes = {}
    for mode in range(2048):
        if (mode & 0x1FF) == 0x1FC or (mode & 0xF) == 0 or ((mode & 3) == 0 and (mode & 0x1C0) == 0x1C0):
            continue
        if mode & 3:
            layout = ((4 if mode & 0x100 else 3) if mode & 4 else 2) if mode & 8 else (1 if mode & 4 else 0)
        else:
            layout = ((8 if mode & 0x20 else 7) if mode & 0x80 else 9) if mode & 0x100 else (6 if mode & 0x80 else 5)
        R = (mode >> 4) & 1
        R |= (mode & 3) << 1 if layout < 5 else (mode & 0xC) >> 1
        if R < 2:
            continue
        A, B = (mode >> 5) & 3, (mode >> 7) & 3
        gw, gh = [(B + 4, A + 2), (B + 8, A + 2), (A + 2, B + 8), (A + 2, (B & 1) + 6), ((B & 1) + 2, A + 2), (12, A + 2), (A + 2, 12),
                  (6, 10), (10, 6), (A + 6, ((mode >> 9) & 3) + 6)][layout]
        dual = layout != 9 and bool(mode & 0x400)
        high = layout != 9 and bool(mode & 0x200)
        if dual:
            continue
        modes.setdefault((gw, gh, (hi if high else lo)[R - 2]), mode)
    return modes


_MODES = _block_modes()


def astc_configs(bw, bh, nvals):
    """Legal (grid w, grid h, weight level, colour level, mode) for one partition and nvals colour values."""
    out = []
    for (gw, gh, wl), mode in _MODES.items():
        if gw > bw or gh > bh:
            continue
        n = gw * gh
        wbits = _cost(wl, n)
        if n > 64 or wbits < 24 or wbits > 96:
            continue
        cbits = 128 - 17 - wbits
        cl = next((lv for lv in reversed(LEVELS[4:]) if _cost(lv, nvals) <= cbits), None)
        if cl:
            out.append((gw, gh, wl, cl, mode))
    return out


class _AstcMode:
    def __init__(self, bw, bh, cfg, alpha):
        self.bw, self.bh = bw, bh
        self.gw, self.gh, self.wl, self.cl, self.mode = cfg
        self.alpha = alpha
        self.cem = 12 if alpha else 8
        self.wch = _choices(self.wl, _unq_weight)
        self.cch = _choices(self.cl, _unq_color)
        self.wbits = _cost(self.wl, self.gw * self.gh)
        # infill: for each texel, the 4 grid points and their weights (as in the decoder)
        Ds, Dt = (1024 + bw // 2) // (bw - 1), (1024 + bh // 2) // (bh - 1)
        self.infill = []
        for y in range(bh):
            for x in range(bw):
                gs, gt = (Ds * x * (self.gw - 1) + 32) >> 6, (Dt * y * (self.gh - 1) + 32) >> 6
                js, fs, jt, ft = gs >> 4, gs & 15, gt >> 4, gt & 15
                w11 = (fs * ft + 8) >> 4
                right, down = js + 1 < self.gw, jt + 1 < self.gh             # the decoder reads 0 past the grid
                taps = [(js + jt * self.gw, 16 - fs - ft + w11), (js + 1 + jt * self.gw, (fs - w11) if right else 0),
                        (js + (jt + 1) * self.gw, (ft - w11) if down else 0), (js + 1 + (jt + 1) * self.gw, w11 if right and down else 0)]
                self.infill.append([(i, w) for i, w in taps if w])
        # each grid point's texel neighbourhood, to turn per-texel weights into grid weights
        acc = [[] for _ in range(self.gw * self.gh)]
        for t, taps in enumerate(self.infill):
            for i, w in taps:
                acc[i].append((t, w))
        self.gather = acc

    def _q(self, ch, v):
        lo, hi = 0, len(ch) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if ch[mid][0] < v:
                lo = mid + 1
            else:
                hi = mid
        if lo and abs(ch[lo - 1][0] - v) <= abs(ch[lo][0] - v):
            lo -= 1
        return ch[lo]

    def encode(self, texels):
        nc = 4 if self.alpha else 3
        # principal axis by a few power iterations
        n = len(texels)
        mean = [sum(t[c] for t in texels) / n for c in range(nc)]
        d = [[t[c] - mean[c] for c in range(nc)] for t in texels]
        # start: how every channel moves with the widest one (never at a right angle to the axis, unlike the plain ranges,
        # which turned blocks going from red to blue into one flat colour)
        spread = [sum(v[c] * v[c] for v in d) for c in range(nc)]
        k = spread.index(max(spread))
        axis = [sum(v[k] * v[c] for v in d) for c in range(nc)]
        for _ in range(4):
            nxt = [0.0] * nc
            for v in d:
                p = sum(v[c] * axis[c] for c in range(nc))
                for c in range(nc):
                    nxt[c] += p * v[c]
            norm = math.sqrt(sum(x * x for x in nxt)) or 1.0
            axis = [x / norm for x in nxt]
        proj = [sum(v[c] * axis[c] for c in range(nc)) for v in d]
        lo, hi = min(proj), max(proj)
        e0 = [min(255, max(0, mean[c] + axis[c] * lo)) for c in range(nc)]
        e1 = [min(255, max(0, mean[c] + axis[c] * hi)) for c in range(nc)]
        if sum(e1[:3]) < sum(e0[:3]):
            e0, e1 = e1, e0
        q0 = [self._q(self.cch, v) for v in e0]
        q1 = [self._q(self.cch, v) for v in e1]
        if sum(x[0] for x in q1[:3]) < sum(x[0] for x in q0[:3]):     # keep the no-blue-contract order after quantising
            q0, q1 = q1, q0
        E0 = [x[0] for x in q0] + ([] if self.alpha else [255])
        E1 = [x[0] for x in q1] + ([] if self.alpha else [255])
        diff = [E1[c] - E0[c] for c in range(nc)]
        dd = sum(x * x for x in diff) or 1
        ideal = [max(0.0, min(64.0, 64 * sum((t[c] - E0[c]) * diff[c] for c in range(nc)) / dd)) for t in texels]
        grid = []
        for taps in self.gather:
            tw = sum(w for _, w in taps)
            v = sum(ideal[t] * w for t, w in taps) / tw if tw else 0
            grid.append(self._q(self.wch, v))
        items = []
        for c in range(nc):
            items += [(q0[c][1], q0[c][2]), (q1[c][1], q1[c][2])]
        bits = _Bits()
        bits.put(self.mode, 11)
        bits.put(0, 2)
        bits.put(self.cem, 4)
        _ise_write(bits, self.cl, items)
        wb = _Bits()
        _ise_write(wb, self.wl, [(g[1], g[2]) for g in grid])
        rev = int(format(wb.v, "0128b")[::-1], 2)          # weight bit i -> block bit 127 - i
        block = bits.v | rev
        # error of this encoding (8-bit approximation of the decoder's interpolation)
        wt = [(sum(grid[i][0] * w for i, w in taps) + 8) >> 4 for taps in self.infill]
        err = 0
        for t, w in zip(texels, wt):
            for c in range(4):
                v = (E0[c] * (64 - w) + E1[c] * w + 32) >> 6
                err += (v - t[c]) ** 2
        return block.to_bytes(16, "little"), err


def _void_extent(c):
    v = 0x1FC | 1 << 10 | 1 << 11 | ((1 << 52) - 1) << 12
    for i, x in enumerate(c):
        v |= ((x << 8) | x) << (64 + 16 * i)
    return v.to_bytes(16, "little")


class _Params(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int) for n in ("bw", "bh", "gw", "gh", "mode", "cem", "alpha", "w_bits", "w_trits", "w_quints",
                                             "c_bits", "c_trits", "c_quints", "nw")] + [
        ("w_val", ctypes.c_int * 64), ("w_m", ctypes.c_int * 64), ("w_tq", ctypes.c_int * 64), ("nc", ctypes.c_int),
        ("c_val", ctypes.c_int * 256), ("c_m", ctypes.c_int * 256), ("c_tq", ctypes.c_int * 256),
        ("infill_n", ctypes.c_int * 144), ("infill_i", (ctypes.c_int * 4) * 144), ("infill_w", (ctypes.c_int * 4) * 144),
        ("gather_off", ctypes.c_int * 65), ("gather_t", ctypes.c_int * 1024), ("gather_w", ctypes.c_int * 1024),
        ("trits", ctypes.c_uint8 * 243), ("quints", ctypes.c_uint8 * 125)]


_native = None


def _astc_lib():
    """The C block encoder (native/ltdastc.c), or None when it cannot be built (the Python encoder is used then)."""
    global _native
    if _native is None:
        try:
            from . import ltdtex
            L = ltdtex.build_native("ltdastc", "ltdastc.c")
            L.astc_encode.restype = ctypes.c_double
            L.astc_encode.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(_Params), ctypes.c_void_p,
                                      ctypes.c_void_p, ctypes.c_int]
            _native = L
        except (SystemExit, OSError) as e:
            _native = False
            print("note: the fast picture encoder is not available, so this takes much longer (%s)" % str(e).splitlines()[0], file=sys.stderr)
    return _native or None


def _params(m):
    p = _Params()
    p.bw, p.bh, p.gw, p.gh, p.mode, p.cem, p.alpha = m.bw, m.bh, m.gw, m.gh, m.mode, m.cem, int(m.alpha)
    p.w_bits, p.w_trits, p.w_quints = _ise(m.wl)
    p.c_bits, p.c_trits, p.c_quints = _ise(m.cl)
    p.nw, p.nc = len(m.wch), len(m.cch)
    for i, (v, mm, tq) in enumerate(m.wch):
        p.w_val[i], p.w_m[i], p.w_tq[i] = v, mm, tq
    for i, (v, mm, tq) in enumerate(m.cch):
        p.c_val[i], p.c_m[i], p.c_tq[i] = v, mm, tq
    for t, taps in enumerate(m.infill):
        p.infill_n[t] = len(taps)
        for k, (i, w) in enumerate(taps):
            p.infill_i[t][k], p.infill_w[t][k] = i, w
    k = 0
    for g, taps in enumerate(m.gather):
        p.gather_off[g] = k
        for t, w in taps:
            p.gather_t[k], p.gather_w[k] = t, w
            k += 1
    p.gather_off[len(m.gather)] = k
    for key, T in _TRITS.items():
        p.trits[key[0] + 3 * key[1] + 9 * key[2] + 27 * key[3] + 81 * key[4]] = T
    for key, Q in _QUINTS.items():
        p.quints[key[0] + 5 * key[1] + 25 * key[2]] = Q
    return p


@functools.lru_cache(maxsize=None)
def _all_params(bw, bh, alpha):
    return [_params(_AstcMode(bw, bh, cfg, alpha)) for cfg in astc_configs(bw, bh, 8 if alpha else 6)]


def encode_astc(rgba, w, h, bw, bh, sample=96, native=True):
    rgba = bytes(rgba)
    alpha = rgba[3::4].count(255) != w * h
    nvals = 8 if alpha else 6
    wb, hb = (w + bw - 1) // bw, (h + bh - 1) // bh
    L = _astc_lib() if native else None
    if L is None:
        return _encode_astc_py(rgba, w, h, bw, bh, alpha, nvals, sample)
    rng = random.Random(1)
    probe = sorted(rng.sample(range(wb * hb), min(sample * 2, wb * hb)))
    which = (ctypes.c_int * len(probe))(*probe)
    best, best_err = None, None
    for p in _all_params(bw, bh, alpha):
        err = L.astc_encode(rgba, w, h, ctypes.byref(p), None, which, len(probe))
        if best_err is None or err < best_err:
            best, best_err = p, err
    if best is None:
        raise ValueError("no ASTC block mode fits %dx%d" % (bw, bh))
    out = ctypes.create_string_buffer(wb * hb * 16)
    L.astc_encode(rgba, w, h, ctypes.byref(best), out, None, 0)
    return out.raw


def _encode_astc_py(rgba, w, h, bw, bh, alpha, nvals, sample):
    blocks = list(_blocks(rgba, w, h, bw, bh))
    rng = random.Random(1)
    varied = [b for b in blocks if len(set(b)) > 1]
    probe = rng.sample(varied, min(sample, len(varied))) if varied else []
    best, best_err = None, None
    for cfg in astc_configs(bw, bh, nvals):
        m = _AstcMode(bw, bh, cfg, alpha)
        err = sum(m.encode(b)[1] for b in probe)
        if best_err is None or err < best_err:
            best, best_err = m, err
    if best is None:
        raise ValueError("no ASTC block mode fits %dx%d" % (bw, bh))
    out = bytearray()
    for b in blocks:
        out += _void_extent(b[0]) if len(set(b)) == 1 else best.encode(b)[0]
    return bytes(out)

# ---------------------------------------------------------------- dispatch by NVN format
def encode(nvn, rgba, w, h):
    """rgba: stored channels of one level. Returns the level's blocks in rows, or raises ValueError."""
    if 0x79 <= nvn <= 0x94:
        dims = [(4, 4), (5, 4), (5, 5), (6, 5), (6, 6), (8, 5), (8, 6), (8, 8), (10, 5), (10, 6), (10, 8), (10, 10), (12, 10), (12, 12)]
        bw, bh = dims[(nvn - 0x79) % 14]
        return encode_astc(rgba, w, h, bw, bh)
    if nvn in (0x41, 0x42, 0x45, 0x46):
        return encode_bc1(rgba, w, h)
    if nvn in (0x44, 0x48):
        return encode_bc3(rgba, w, h)
    if nvn in (0x49, 0x4A):
        return encode_bc4(rgba, w, h, nvn == 0x4A)
    if nvn in (0x4B, 0x4C):
        return encode_bc5(rgba, w, h, nvn == 0x4C)
    if nvn in (0x25, 0x38):
        return bytes(rgba)
    if nvn in (0x9A, 0x9C):
        return b"".join(bytes((rgba[i + 2], rgba[i + 1], rgba[i], rgba[i + 3])) for i in range(0, len(rgba), 4))
    if nvn == 0x01:
        return bytes(rgba[0::4])
    if nvn == 0x0D:
        return b"".join(bytes(rgba[i:i + 2]) for i in range(0, len(rgba), 4))
    raise ValueError("no encoder for this texture format yet (NVN 0x%x)" % nvn)
