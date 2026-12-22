"""BYML values <-> an editable JSON form that keeps every BYML type.

Plain JSON covers most of it: objects, arrays, strings, true/false, null, whole numbers (s32) and numbers with a '.' or an
exponent (f32; written in the shortest form that gives the same f32, e.g. 0.1). Other types are one-key objects:
    {"!u32": 7}  {"!s64": -1}  {"!u64": 7}  {"!f64": 0.1}
    {"!binary": "00ff", "align": 0}          binary data in hex
    {"!hash32": {"0x0badf00d": ...}}          a dictionary keyed by hashes ("!hash64" with 16 hex digits)
A real key that starts with '!' is written with one more '!' in front.

A file may hold only part of the game's file: merge() lays it over the original. Objects merge key by key, anything else
(arrays included) replaces the original value, and {"!remove": true} deletes a key.
"""
import json
import math
import struct

from . import byml

TAGS = ("!u32", "!s64", "!u64", "!f64", "!binary", "!hash32", "!hash64", "!remove")


class _Remove:
    def __repr__(self):
        return "REMOVE"


REMOVE = _Remove()


def merge(base, patch):
    """patch laid over base (see the module notes); base is not modified."""
    if isinstance(patch, dict) and isinstance(base, dict) and type(patch) is type(base):
        out = base.copy() if not isinstance(base, byml.HashDict) else byml.HashDict(base, base.width)
        for k, v in patch.items():
            if v is REMOVE:
                out.pop(k, None)
            else:
                out[k] = merge(base[k], v) if k in base else _no_remove(v)
        return out
    return _no_remove(patch)


def _no_remove(v):
    if v is REMOVE:
        raise ValueError("{\"!remove\": true} only deletes a key that the game's file has")
    if isinstance(v, byml.HashDict):
        return byml.HashDict({k: _no_remove(x) for k, x in v.items()}, v.width)
    if isinstance(v, dict):
        return {k: _no_remove(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_no_remove(x) for x in v]
    return v


def f32_text(x):
    if math.isnan(x):
        return "NaN"
    if math.isinf(x):
        return "Infinity" if x > 0 else "-Infinity"
    want = struct.pack("<f", x)
    for n in range(1, 10):
        s = "%.*g" % (n, x)
        if struct.pack("<f", float(s)) == want:
            break
    s = repr(float(s))          # the shortest double that is still that f32: 200.0 rather than 2e+02
    return s


def f64_text(x):
    s = repr(float(x))
    return {"nan": "NaN", "inf": "Infinity", "-inf": "-Infinity"}.get(s, s)


def _key(k):
    return json.dumps("!" + k if k.startswith("!") else k, ensure_ascii=False)


def dumps(v, indent=0, width=100):
    """The JSON text of a BYML value. Small leaf collections stay on one line."""
    one = _inline(v)
    if one is not None and (len(one) + indent <= width or not isinstance(v, (dict, list))):
        return one
    pad, inner = " " * indent, " " * (indent + 2)
    if isinstance(v, byml.HashDict):
        hw = 8 if v.width == 32 else 16
        tag = "!hash32" if v.width == 32 else "!hash64"
        body = ",\n".join("%s  %s: %s" % (inner, json.dumps("0x%0*x" % (hw, h)), dumps(x, indent + 4, width)) for h, x in sorted(v.items()))
        return '{"%s": {\n%s\n%s}}' % (tag, body, inner) if v else '{"%s": {}}' % tag
    if isinstance(v, dict):
        if not v:
            return "{}"
        return "{\n" + ",\n".join("%s%s: %s" % (inner, _key(k), dumps(x, indent + 2, width)) for k, x in v.items()) + "\n" + pad + "}"
    if isinstance(v, list):
        if not v:
            return "[]"
        return "[\n" + ",\n".join(inner + dumps(x, indent + 2, width) for x in v) + "\n" + pad + "]"
    raise AssertionError("scalars are always inline")


def _inline(v):
    if v is REMOVE:
        return '{"!remove": true}'
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, byml.U32):
        return '{"!u32": %d}' % v
    if isinstance(v, byml.S64):
        return '{"!s64": %d}' % v
    if isinstance(v, byml.U64):
        return '{"!u64": %d}' % v
    if isinstance(v, int):
        return "%d" % v
    if isinstance(v, byml.F64):
        return '{"!f64": %s}' % f64_text(v)
    if isinstance(v, float):
        return f32_text(v)
    if isinstance(v, byml.Binary):
        return '{"!binary": "%s", "align": %d}' % (v.data.hex(), v.align)
    if isinstance(v, byml.HashDict):
        return None if v else '{"!hash%d": {}}' % v.width
    if isinstance(v, dict):
        if not v:
            return "{}"
        if any(isinstance(x, (dict, list)) and x for x in v.values()):
            return None
        parts = [_key(k) + ": " + _inline(x) for k, x in v.items()]
        return "{" + ", ".join(parts) + "}" if None not in parts else None
    if isinstance(v, list):
        if not v:
            return "[]"
        if any(isinstance(x, (dict, list)) and x for x in v):
            return None
        parts = [_inline(x) for x in v]
        return "[" + ", ".join(parts) + "]" if None not in parts else None
    raise TypeError(type(v))


def loads(text):
    """JSON text back to BYML values; raises ValueError with a JSON path on a bad value."""
    raw = json.loads(text, parse_constant=lambda c: float(c))
    return _from(raw, "$")


def _from(v, path):
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return v
    if isinstance(v, int):
        if not -2 ** 31 <= v < 2 ** 31:
            raise ValueError('%s: %d does not fit a BYML int (s32); write {"!s64": %d} or {"!u32": %d}' % (path, v, v, v))
        return v
    if isinstance(v, float):
        try:
            return struct.unpack("<f", struct.pack("<f", v))[0]      # the f32 the game will read
        except OverflowError:
            raise ValueError('%s: %r is too large for a BYML float (f32); write {"!f64": ...}' % (path, v))
    if isinstance(v, list):
        return [_from(x, "%s[%d]" % (path, i)) for i, x in enumerate(v)]
    if isinstance(v, dict):
        tag = next(iter(v)) if v and next(iter(v)) in TAGS else None
        if tag:
            x = v[tag]
            rng = {"!u32": (0, 2 ** 32), "!s64": (-2 ** 63, 2 ** 63), "!u64": (0, 2 ** 64)}
            if tag in rng:
                if not isinstance(x, int) or isinstance(x, bool) or not rng[tag][0] <= x < rng[tag][1]:
                    raise ValueError("%s: %s needs a whole number in range, not %r" % (path, tag, x))
                return {"!u32": byml.U32, "!s64": byml.S64, "!u64": byml.U64}[tag](x)
            if tag == "!remove":
                return REMOVE
            if tag == "!f64":
                return byml.F64(float(x))
            if tag == "!binary":
                return byml.Binary(bytes.fromhex(x), int(v.get("align", 0)))
            width = 32 if tag == "!hash32" else 64
            out = byml.HashDict(width=width)
            for h, y in x.items():
                out[int(h, 16)] = _from(y, "%s.%s" % (path, h))
            return out
        return {(k[1:] if k.startswith("!!") else k): _from(x, "%s.%s" % (path, k)) for k, x in v.items()}
    raise ValueError("%s: unsupported value %r" % (path, v))
