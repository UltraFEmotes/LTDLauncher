"""A model with its bones and animations as one .glb file (glTF 2.0, which Blender opens and saves), and back into the game's file.

Out: every shape as an object on the model's skeleton, every animation written out frame by frame (30 a second).
In: whatever differs from the model. A program may turn bones around while it has them open (Blender does, when asked to), so a bone's
numbers are never copied: what counts is how far each bone moves away from where it was when the points were tied to it, and the
game's own bone is moved the same way. New bones and new objects are taken over; a part that hangs on one bone as a whole in the
game (most buildings) is cut in pieces when its points hang on several.
"""
import bisect
import json
import math
import re
import struct

from . import bfres, rig

KINDS = {5120: ("b", 127), 5121: ("B", 255), 5122: ("h", 32767), 5123: ("H", 65535), 5125: ("I", 4294967295), 5126: ("f", None)}
WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


# ---------------------------------------------------------------- the file itself
class Writer:
    def __init__(self, note):
        self.doc = {"asset": {"version": "2.0", "generator": note}, "accessors": [], "bufferViews": []}
        self.body = bytearray()

    def add(self, rows, kind, code="f", target=None, box=False):
        """Rows of numbers; returns the accessor's number."""
        wide = WIDTHS[kind]
        flat = [x for r in rows for x in r] if wide > 1 else list(rows)
        self.body += bytes(-len(self.body) % 4)
        view = {"buffer": 0, "byteOffset": len(self.body), "byteLength": len(flat) * struct.calcsize(code)}
        if target:
            view["target"] = target
        self.body += struct.pack("<%d%s" % (len(flat), code), *flat)
        self.doc["bufferViews"].append(view)
        entry = {"bufferView": len(self.doc["bufferViews"]) - 1, "componentType": {"f": 5126, "B": 5121, "H": 5123, "I": 5125}[code], "count": len(flat) // wide, "type": kind}
        if box:                                                # as single precision, or a checker calls the file broken
            single = struct.unpack_from("<%d%s" % (len(flat), code), self.body, view["byteOffset"])
            entry["min"], entry["max"] = [min(single[c::wide]) for c in range(wide)], [max(single[c::wide]) for c in range(wide)]
        self.doc["accessors"].append(entry)
        return len(self.doc["accessors"]) - 1

    def build(self):
        self.body += bytes(-len(self.body) % 4)
        self.doc["buffers"] = [{"byteLength": len(self.body)}]
        text = json.dumps(self.doc, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        return struct.pack("<3I", 0x46546C67, 2, 28 + len(text) + len(self.body)) + struct.pack("<2I", len(text), 0x4E4F534A) + text + struct.pack("<2I", len(self.body), 0x004E4942) + self.body


class Part:
    """One object with one material: positions, normals, uvs, uvs2, triangles, held = [[(node, share), ...]] per point."""


class Scene:
    def __init__(self, data):
        if data[:4] != b"glTF" or struct.unpack_from("<I", data, 4)[0] != 2:
            raise ValueError("not a .glb file (in Blender: File > Export > glTF 2.0, Format: glTF Binary)")
        at, doc, self.body = 12, None, b""
        while at + 8 <= len(data):
            size, kind = struct.unpack_from("<2I", data, at)
            chunk = data[at + 8:at + 8 + size]
            if kind == 0x4E4F534A:
                doc = json.loads(chunk)
            elif kind == 0x004E4942 and not self.body:
                self.body = chunk
            at += 8 + size
        if doc is None:
            raise ValueError("a .glb file without a scene")
        self.doc = doc
        self.partial = bool(((doc["asset"].get("extras") or {}).get("ltdsdk") or {}).get("partial"))      # made by Changes.trimmed
        for need in doc.get("extensionsRequired", []):
            raise ValueError("the file uses %s; switch compression off when exporting" % need)
        nodes = doc.get("nodes", [])
        self.names = [n.get("name", "") for n in nodes]
        self.parent = [-1] * len(nodes)
        for i, n in enumerate(nodes):
            for c in n.get("children", []):
                self.parent[c] = i
        self.rest = [self._local(n) for n in nodes]
        self.skins = []
        for s in doc.get("skins", []):
            joints = s["joints"]
            back = [[list(m[c::4]) for c in range(3)] for m in self.read(s["inverseBindMatrices"])] if "inverseBindMatrices" in s else [bfres.UNIT] * len(joints)
            self.skins.append((joints, back))
        self.parts = [p for i, n in enumerate(nodes) if "mesh" in n for p in self._parts(i, n)]
        self.animations = {}
        for k, a in enumerate(doc.get("animations", [])):
            moves = {}
            for c in a["channels"]:
                node, path, s = c["target"].get("node"), c["target"]["path"], a["samplers"][c["sampler"]]
                if node is not None and path in ("translation", "rotation", "scale"):
                    moves.setdefault(node, {})[path] = (self.read(s["input"]), self.read(s["output"]), s.get("interpolation", "LINEAR"))
            self.animations[a.get("name", "Animation%d" % k)] = moves

    def read(self, number):
        a = self.doc["accessors"][number]
        code, top = KINDS[a["componentType"]]
        wide, n = WIDTHS[a["type"]], a["count"]
        if "sparse" in a:
            raise ValueError("the file uses a kind of list the SDK does not read (sparse); export without shape keys")
        if "bufferView" not in a:
            return [0.0] * n if wide == 1 else [(0.0,) * wide] * n
        v = self.doc["bufferViews"][a["bufferView"]]
        size = struct.calcsize(code) * wide
        at, step = v.get("byteOffset", 0) + a.get("byteOffset", 0), v.get("byteStride") or size
        if step == size:
            flat = struct.unpack_from("<%d%s" % (wide * n, code), self.body, at)
        else:
            flat = [x for i in range(n) for x in struct.unpack_from("<%d%s" % (wide, code), self.body, at + step * i)]
        if a.get("normalized") and top:
            flat = [max(-1.0, x / top) for x in flat]
        return list(flat) if wide == 1 else [tuple(flat[i:i + wide]) for i in range(0, wide * n, wide)]

    def _local(self, n):
        if "matrix" in n:
            m = n["matrix"]
            r = [[m[4 * c + a] for c in range(4)] for a in range(3)]
            size = [math.sqrt(sum(r[a][c] ** 2 for a in range(3))) or 1e-9 for c in range(3)]
            return tuple(r[a][3] for a in range(3)), quaternion([[r[a][c] / size[c] for c in range(3)] for a in range(3)]), tuple(size)
        return tuple(n.get("translation", (0.0, 0.0, 0.0))), tuple(n.get("rotation", (0.0, 0.0, 0.0, 1.0))), tuple(n.get("scale", (1.0, 1.0, 1.0)))

    def _parts(self, number, node):
        world, out = self.world()[number], []
        joints = self.skins[node["skin"]][0] if "skin" in node else None
        for prim in self.doc["meshes"][node["mesh"]]["primitives"]:
            if prim.get("mode", 4) != 4 or "POSITION" not in prim["attributes"]:
                continue
            a, p = prim["attributes"], Part()
            p.name = self.names[number]
            p.material = self.doc["materials"][prim["material"]].get("name") if "material" in prim else None
            p.positions = self.read(a["POSITION"])
            ids = self.read(prim["indices"]) if "indices" in prim else list(range(len(p.positions)))
            p.triangles = [t for t in zip(ids[::3], ids[1::3], ids[2::3]) if len(set(t)) == 3]
            p.normals = self.read(a["NORMAL"]) if "NORMAL" in a else soft(p.positions, p.triangles)
            p.uvs = [tuple(x) for x in self.read(a["TEXCOORD_0"])] if "TEXCOORD_0" in a else None
            p.uvs2 = [tuple(x) for x in self.read(a["TEXCOORD_1"])] if "TEXCOORD_1" in a else None
            p.held = None
            if joints is not None and "JOINTS_0" in a:
                sets = [zip(self.read(a["JOINTS_%d" % k]), self.read(a["WEIGHTS_%d" % k])) for k in range(4) if "JOINTS_%d" % k in a]
                p.held = [[(joints[j], w) for ids, shares in rows for j, w in zip(ids, shares) if w > 1e-4] for rows in zip(*sets)]
            else:                                              # an object without bones: it stands where its node puts it
                p.positions = [bfres.move(world, x) for x in p.positions]
                p.normals = [bfres.turn(world, x) for x in p.normals]
            if p.triangles:
                out.append(p)
        return out

    def world(self, moves=None, time=0.0):
        """Every node's place, at rest or at one time of an animation."""
        out = [None] * len(self.names)

        def of(i):
            if out[i] is None:
                t, r, s = self.rest[i]
                for path, (times, values, how) in (moves or {}).get(i, {}).items():
                    v = at_time(times, values, how, time, path == "rotation")
                    t, r, s = (v, r, s) if path == "translation" else (t, v, s) if path == "rotation" else (t, r, v)
                q = bfres.spun(*r)
                m = [[q[a][0] * s[0], q[a][1] * s[1], q[a][2] * s[2], t[a]] for a in range(3)]
                out[i] = m if self.parent[i] < 0 else rig.mul(of(self.parent[i]), m)
            return out[i]

        for i in range(len(out)):
            of(i)
        return out


def at_time(times, values, how, time, turning):
    if how == "CUBICSPLINE":
        ins, mid, outs = values[::3], values[1::3], values[2::3]
    else:
        mid = values
    k = 0
    if time <= times[0]:
        v = mid[0]
    elif time >= times[-1]:
        v = mid[-1]
    else:
        k = bisect.bisect_right(times, time) - 1
        a, b, d = mid[k], mid[k + 1], times[k + 1] - times[k]
        t = (time - times[k]) / d
        if how == "STEP":
            v = a
        elif how == "CUBICSPLINE":
            v = tuple((2 * t ** 3 - 3 * t ** 2 + 1) * a[c] + (t ** 3 - 2 * t ** 2 + t) * d * outs[k][c] + (3 * t ** 2 - 2 * t ** 3) * b[c] + (t ** 3 - t ** 2) * d * ins[k + 1][c] for c in range(len(a)))
        else:
            if turning:                                        # along the shorter way round, at an even speed
                dot = sum(x * y for x, y in zip(a, b))
                b = tuple(-x for x in b) if dot < 0 else b
                angle = math.acos(min(1.0, abs(dot)))
                if angle > 1e-4:
                    return tuple((math.sin((1 - t) * angle) * x + math.sin(t * angle) * y) / math.sin(angle) for x, y in zip(a, b))
            v = tuple(x + (y - x) * t for x, y in zip(a, b))
    if turning:
        size = math.sqrt(sum(x * x for x in v)) or 1.0
        v = tuple(x / size for x in v)
    return v


def quaternion(r):
    """A 3x3 turn as (x, y, z, w)."""
    way = [r[0][0] - r[1][1] - r[2][2], r[1][1] - r[0][0] - r[2][2], r[2][2] - r[0][0] - r[1][1], r[0][0] + r[1][1] + r[2][2]]
    k = way.index(max(way))
    big = math.sqrt(max(0.0, 1 + way[k])) / 2 or 1e-9
    if k == 3:
        q = ((r[2][1] - r[1][2]) / (4 * big), (r[0][2] - r[2][0]) / (4 * big), (r[1][0] - r[0][1]) / (4 * big), big)
    else:
        i, j = (k + 1) % 3, (k + 2) % 3
        q = [0.0] * 4
        q[k], q[i], q[j], q[3] = big, (r[i][k] + r[k][i]) / (4 * big), (r[j][k] + r[k][j]) / (4 * big), (r[j][i] - r[i][j]) / (4 * big)
    size = math.sqrt(sum(x * x for x in q))
    return tuple(x / size for x in q)


def soft(positions, triangles):
    out = [[0.0] * 3 for _ in positions]
    for a, b, c in triangles:
        e, f = [y - x for x, y in zip(positions[a], positions[b])], [y - x for x, y in zip(positions[a], positions[c])]
        n = (e[1] * f[2] - e[2] * f[1], e[2] * f[0] - e[0] * f[2], e[0] * f[1] - e[1] * f[0])
        for i in (a, b, c):
            out[i] = [x + y for x, y in zip(out[i], n)]
    return [tuple(x / (math.sqrt(sum(y * y for y in n)) or 1.0) for x in n) for n in out]


# ---------------------------------------------------------------- out of the game
def written(numbers):
    """Nine numbers as the file's place, turn and size."""
    return numbers[6:9], quaternion(bfres.turned(*numbers[3:6])), numbers[:3]


def second(frame):
    """A frame's time, never a hair too early: Blender rounds down, and the last frame would be gone."""
    t = struct.unpack("<f", struct.pack("<f", frame / rig.FPS))[0]
    return t if t * rig.FPS >= frame else struct.unpack("<f", struct.pack("<I", struct.unpack("<I", struct.pack("<f", t))[0] + 1))[0]


def to_glb(data, model, note, source=None, names=None, wear=()):
    """One model of a file. source: another model file whose animations are written (a Mii's are not in the file of its body);
    names: which ones; wear: shapes of other files to see something by, [(file, model, shape or None for all, bone or None)]: they
    hang on the bones of the same name, or all on that one bone."""
    file, r = bfres.Bfres(data), rig.Rig(data)
    bones, w = r.bones(model), Writer(note)
    own = {b[0]: i for i, b in enumerate(bones)}
    nodes = []
    for name, parent, t in bones:
        place, turn, size = written(t)
        nodes.append({"name": name, "translation": place, "rotation": turn, "scale": size})
        if parent >= 0:
            nodes[parent].setdefault("children", []).append(len(nodes) - 1)
    back = [bfres.inverse(m) for m in file.bones(model)]
    skin = {"joints": list(range(len(bones))), "inverseBindMatrices": w.add([[m[a][c] if a < 3 else float(c == 3) for c in range(4) for a in range(4)] for m in back], "MAT4")}
    materials, meshes, show = [], [], [(s, r, model, None, None) for s in dict(file.models)[model]]
    for other, name, only, bone in wear:
        theirs = rig.Rig(other)
        to = [own.get(b[0]) for b in theirs.bones(name)]
        for s in dict(bfres.Bfres(other).models)[name]:
            if only in (None, s.name) and (bone or all(to[k] is not None for h in s.held() for k, _ in h)):
                show.append((s, theirs, name, to, bone))
    home = file.bones(model)
    for s, theirs, its, to, bone in show:
        p, n, uv, tri = s.placed()
        used, held = sorted({i for t in s.triangles() for i in t}), s.held()
        held = [sorted(held[i], key=lambda x: -x[1])[:4] for i in used]
        if bone:
            at = [home[own[bone]][k][3] for k in range(3)]
            p, held = [tuple(x + y for x, y in zip(q, at)) for q in p], [[(own[bone], 1.0)] for _ in p]
        elif to:
            held = [[(to[k], x) for k, x in h] for h in held]
        a = {"POSITION": w.add(p, "VEC3", target=34962, box=True)}
        if n:
            a["NORMAL"] = w.add(n, "VEC3", target=34962)
        if uv:
            a["TEXCOORD_0"] = w.add(uv, "VEC2", target=34962)
        if "_u1" in s.attributes:
            rows = s.rows("_u1")
            a["TEXCOORD_1"] = w.add([rows[i][:2] for i in used], "VEC2", target=34962)
        a["JOINTS_0"] = w.add([[k for k, _ in h] + [0] * (4 - len(h)) for h in held], "VEC4", "B", 34962)
        a["WEIGHTS_0"] = w.add([[x / sum(y for _, y in h) for _, x in h] + [0.0] * (4 - len(h)) for h in held], "VEC4", target=34962)
        material = theirs.material(its, s.name)
        if material not in materials:
            materials.append(material)
        meshes.append({"name": s.name, "primitives": [{"attributes": a, "material": materials.index(material), "indices": w.add([i for t in tri for i in t], "SCALAR", "H" if len(p) < 65536 else "I", 34963)}]})
        nodes.append({"name": s.name, "mesh": len(meshes) - 1, "skin": 0})
    acts, film = [], r if source is None else rig.Rig(source)
    for name, (_, frames, _) in film.animations().items():
        if names is not None and name not in names:
            continue
        samplers, channels = [], []
        times = {}                                             # one list of times for all, one for what stands still
        for bone, track in film.tracks(name).items():
            if bone not in own:
                continue
            still = bones[own[bone]][2]
            poses = [rig.pose(track, still, f) for f in range(frames + 1)] if track[1] else [rig.pose(track, still, 0)]
            for path, a, b in (("scale", 0, 3), ("rotation", 3, 6), ("translation", 6, 9)):
                moves = any(k in track[1] for k in range(a, b))
                rows = [p[a:b] for p in poses] if moves else [poses[0][a:b]]
                if not moves and max(abs(x - y) for x, y in zip(rows[0], still[a:b])) < 1e-6 and (path != "scale" or max(abs(x - 1) for x in still[:3]) < 1e-6):
                    continue                                   # as at rest (a size is written anyway: Blender's bones have none at rest)
                if path == "rotation":
                    rows, last = [written(p)[1] for p in (poses if moves else poses[:1])], None
                    for k, q in enumerate(rows):               # the same turn has two ways to write it: stay with one
                        rows[k] = last = tuple(-x for x in q) if last and sum(x * y for x, y in zip(q, last)) < 0 else q
                if len(rows) not in times:
                    times[len(rows)] = w.add([second(f) for f in range(len(rows))], "SCALAR", box=True)
                samplers.append({"input": times[len(rows)], "output": w.add(rows, "VEC4" if path == "rotation" else "VEC3"), "interpolation": "LINEAR"})
                channels.append({"sampler": len(samplers) - 1, "target": {"node": own[bone], "path": path}})
        if channels:
            if frames + 1 not in times:                        # nothing moves, but it still lasts that long
                samplers[0] = dict(samplers[0], input=w.add([0.0, second(frames)], "SCALAR", box=True), output=w.add([first_row(w, samplers[0]["output"])] * 2, w.doc["accessors"][samplers[0]["output"]]["type"]))
            acts.append({"name": name, "samplers": samplers, "channels": channels})
    tops = [i for i, b in enumerate(bones) if b[1] < 0] + list(range(len(bones), len(nodes)))
    w.doc.update(nodes=nodes, skins=[skin], scenes=[{"nodes": tops}], scene=0)
    if meshes:
        colour = lambda k: [round(0.45 + 0.4 * math.cos(2.4 * k + c * 2.1), 3) for c in range(3)] + [1.0]
        w.doc.update(meshes=meshes, materials=[{"name": m, "doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": colour(k), "metallicFactor": 0.0, "roughnessFactor": 0.8}} for k, m in enumerate(materials)])
    if acts:
        w.doc["animations"] = acts
    return w.build(), [a["name"] for a in acts]


def first_row(w, number):
    a = w.doc["accessors"][number]
    wide = WIDTHS[a["type"]]
    return struct.unpack_from("<%df" % wide, w.body, w.doc["bufferViews"][a["bufferView"]]["byteOffset"])


# ---------------------------------------------------------------- back in
def plain(name):
    """Blender numbers a second thing of the same name: Wheel.001"""
    return re.sub(r"\.\d{3}$", "", name or "")


def tidy(numbers):
    """Rounding of the way through another program: a size of 0.9999998 is 1."""
    snap = lambda x, to: to if abs(x - to) < 2e-5 else x
    return tuple(snap(x, 1.0) for x in numbers[:3]) + tuple(snap(x, 0.0) for x in numbers[3:9])


class Changes:
    """What a .glb changes in a model: worked out first, so it can be looked at (and packed) before anything is written."""

    def __init__(self, data, model, scene, same_mesh, source=None, title=None):
        """same_mesh: how two meshes are compared; source: the file the animations belong to when it is not this one, as a Rig (then only
        they count); title: the name of the animation when the scene has just one."""
        self.data, self.model, self.scene, self.source = data, model, scene, source
        self.file, self.rig = bfres.Bfres(data), rig.Rig(data)
        self.old = self.rig.bones(model)
        self.numbers = {b[0]: i for i, b in enumerate(self.old)}
        self.home = self.file.bones(model)
        self.notes = []
        self._find_bones()
        self.shapes, self.added = {}, {}
        if source is None:
            self._find_shapes(same_mesh)
        elif self.new:
            raise ValueError("new bone(s) %s: an animation can only move the bones its model has" % ", ".join(n for n, _, _ in self.new))
        if title and len(scene.animations) == 1:
            scene.animations = {title: next(iter(scene.animations.values()))}
        self._find_animations()

    def _find_bones(self):
        s = self.scene
        self.bind = {}                                         # node -> where it was when the points were tied to it
        for joints, back in s.skins:
            for j, m in zip(joints, back):
                if s.names[j] != "neutral_bone":               # Blender's own, for points without a bone
                    self.bind.setdefault(j, bfres.inverse(m))
        world, meshes = s.world(), {i for i, n in enumerate(s.doc.get("nodes", [])) if "mesh" in n or "camera" in n}
        if not s.skins:                                        # a skeleton without objects
            known = [i for i, n in enumerate(s.names) if n in self.numbers and i not in meshes]
            for i in range(len(s.names)):
                up = i
                while up >= 0 and up not in known:
                    up = s.parent[up]
                if up >= 0 and i not in meshes:
                    self.bind[i] = world[i]
        names = [s.names[i] for i in self.bind]
        twice = sorted({n for n in names if names.count(n) > 1})
        if twice:
            raise ValueError("two bones of the same name: %s (two skeletons in one file?)" % ", ".join(twice))
        self.new, self.of, self.homes = [], {}, dict(enumerate(self.home))
        waiting = []
        for i in self.bind:
            if s.names[i] in self.numbers:
                self.of[i] = self.numbers[s.names[i]]
            else:
                waiting.append(i)
        while waiting:                                         # a parent first
            for i in list(waiting):
                up = s.parent[i]
                while up >= 0 and up not in self.bind:
                    up = s.parent[up]
                if up in waiting:
                    continue
                at = self.of[up] if up >= 0 else 0
                if not s.names[i]:
                    raise ValueError("a bone without a name")
                numbers = tidy(rig.parts(rig.mul(bfres.inverse(self.homes[at]), self.bind[i])))
                k = self.of[i] = len(self.old) + len(self.new)
                self.new.append((s.names[i], at, numbers))
                self.homes[k] = rig.mul(self.homes[at], rig.matrix(numbers))
                waiting.remove(i)
        self.bones = self.old + self.new
        # Blender's bones have no size of their own: where the game's bone has one, the file's points were stretched instead
        length = lambda m: [math.sqrt(sum(m[a][c] ** 2 for a in range(3))) or 1.0 for c in range(3)]
        self.start, self.stretch = {}, {}
        for i, k in self.of.items():
            here, there = length(self.homes[k]), length(self.bind[i])
            if max(abs(a - b) for a, b in zip(sorted(here), sorted(there))) < 1e-3:
                self.start[i] = self.homes[k]
            else:
                self.start[i] = [[r[c] / here[c] * there[c] for c in range(3)] + [r[3]] for r in self.homes[k]]
                self.stretch[i] = rig.mul(self.homes[k], bfres.inverse(self.start[i]))
        for p in s.parts:
            for n, h in enumerate(p.held or ()):
                if any(i in self.stretch for i, _ in h):
                    moved = [(bfres.move(self.stretch.get(i, bfres.UNIT), p.positions[n]), share) for i, share in h]
                    total = sum(share for _, share in moved)
                    p.positions[n] = tuple(sum(q[c] * share for q, share in moved) / total for c in range(3))

    def _find_shapes(self, same_mesh):
        shapes = {s.name: s for s in dict(self.file.models)[self.model]}
        material = {n: self.rig.material(self.model, n) for n in shapes}
        self.shapes, self.added, seen = {}, {}, set()          # {shape: (part, held)}, {new shape: the one it is like}
        for p in self.scene.parts:
            hit = max((n for n in shapes if p.name == n or p.name.startswith((n + "_", n + "."))), key=len, default=None)
            look = plain(p.material)
            if hit is None or hit in seen or look and look in material.values() and look != material[hit]:
                like = hit if hit is not None and (not look or material[hit] == look) else next((n for n in shapes if material[n] == look), None)
                if like is None:
                    raise ValueError("the object %s is not one of the model's shapes, and its material %s is none of the model's: %s. Give it one of these names, or one of these materials."
                                     % (p.name, look or "(none)", ", ".join("%s (%s)" % (n, material[n]) for n in shapes)))
                name = plain(p.name) if plain(p.name) not in shapes and plain(p.name) not in seen else p.name.replace(".", "_")
                while name in seen or name in shapes and material[name] != material[like]:
                    name += "_2"
            else:
                name = like = hit
            seen.add(name)
            held = self._held(p, shapes[like])
            pieces = {name: (p, held)}
            if shapes[like].skin == 0:
                pieces = self._cut(name, p, held, shapes.get(name))
            for n, (q, h) in pieces.items():
                seen.add(n)
                if n in shapes and self._same(shapes[n], q, h, same_mesh):
                    continue
                self.shapes[n] = (q, h)
                if n not in shapes:
                    self.added[n] = like
        for p, _ in self.shapes.values():
            if len(p.positions) > 65535:
                raise ValueError("%s: %d points, at most 65535" % (p.name, len(p.positions)))

    def _held(self, p, shape):
        """Per point its bones in the game and their shares; points without any go with the nearest old point."""
        most = max(1, shape.skin)
        out = []
        for h in p.held or [()] * len(p.positions):
            sums = {}
            for node, share in h:
                if node in self.of:
                    sums[self.of[node]] = sums.get(self.of[node], 0.0) + share
            best = sorted(sums.items(), key=lambda x: -x[1])[:most]
            total = sum(w for _, w in best)
            out.append([(k, w / total) for k, w in best] if total > 0 else None)
        lost = [i for i, h in enumerate(out) if h is None]
        if lost:
            old, used = shape.held(), sorted({i for t in shape.triangles() for i in t})
            for i, n in zip(lost, bfres.nearest(shape.placed()[0], [p.positions[i] for i in lost])):
                out[i] = old[used[n]]
        return out

    def _cut(self, name, p, held, shape):
        """A shape that hangs on one bone as a whole: one piece per bone."""
        of, bones = {}, [h[0][0] for h in held]
        for t in p.triangles:
            ids = [bones[i] for i in t]
            of.setdefault(max(ids, key=ids.count), []).append(t)
        first = shape.bone if shape is not None and shape.bone in of else max(of, key=lambda b: len(of[b]))
        out = {}
        for bone in sorted(of, key=lambda b: b != first):
            if len(of) == 1:
                q = p
            else:
                used = sorted({i for t in of[bone] for i in t})
                at, q = {i: n for n, i in enumerate(used)}, Part()
                q.name, q.material, q.triangles = p.name, p.material, [tuple(at[i] for i in t) for t in of[bone]]
                for f in ("positions", "normals", "uvs", "uvs2"):
                    setattr(q, f, [getattr(p, f)[i] for i in used] if getattr(p, f) else None)
            out[name if bone == first else "%s__%s" % (name, self.bones[bone][0])] = (q, [[(bone, 1.0)]] * len(q.positions))
        return out

    def _same(self, shape, p, held, same_mesh):
        a, b = shape.placed(), (p.positions, p.normals, p.uvs if shape.placed()[2] is not None else None, p.triangles)
        if (a[2] is None) != (b[2] is None) or not same_mesh(b, a):
            return False
        old, used = shape.held(), sorted({i for t in shape.triangles() for i in t})
        spots = {}                                             # points in one place may hang on different bones (two pieces that touch)
        for n, i in enumerate(used):
            spots.setdefault(tuple(round(x, 3) for x in a[0][n]), []).append(old[i])
        for q, h, n in zip(p.positions, held, bfres.nearest(a[0], p.positions)):
            near = spots[tuple(round(x, 3) for x in a[0][n])]
            if not any(all(abs(dict(h).get(k, 0.0) - dict(g).get(k, 0.0)) < 0.03 for k in {**dict(h), **dict(g)}) for g in near):
                return False
        return True

    def _find_animations(self):
        s, self.animations, self.moved = self.scene, {}, {}
        film = self.source or self.rig
        old = film.animations()
        size = max([1e-3] + [abs(m[a][3]) for m in self.homes.values() for a in range(3)] + [abs(x) for p in s.parts for q in p.positions[::7] for x in q])
        close = [5e-4] * 6 + [1e-4 * size] * 3
        back = {i: bfres.inverse(m) for i, m in self.bind.items()}
        up, alone = [b[1] for b in self.bones], self.rig.alone(self.model)
        order = sorted(self.of, key=lambda i: self.of[i])
        for title, moves in s.animations.items():
            name = title if title in old else plain(title) if plain(title) in old else max((n for n in old if title.startswith(n + "_")), key=len, default=plain(title))
            times = [t for m in moves.values() for c in m.values() for t in (c[0][0], c[0][-1])]
            if not times or name in self.animations:
                continue
            start = min(times)
            frames = max(1, round((max(times) - start) * rig.FPS))
            was = film.tracks(name) if name in old else {}
            first = lambda b: rig.pose(was[self.bones[b][0]], self.bones[b][2], 0) if self.bones[b][0] in was else self.bones[b][2]
            rows = {self.of[i]: [] for i in order if i in moves or not s.partial}
            for f in range(frames + 1):
                world, now = s.world(moves, start + f / rig.FPS), {}
                for i in order:                                # as far as the file's bone went, the game's goes too
                    now[self.of[i]] = rig.mul(rig.mul(world[i], back[i]), self.start[i])
                for b in range(len(self.bones)):               # a bone the file does not have moves as it did
                    if b not in now:
                        bone, still = self.bones[b][0], self.bones[b][2]
                        m = rig.matrix(rig.pose(was[bone], still, f) if bone in was and not s.partial else still)
                        now[b] = rig.mul(now[up[b]], m) if up[b] >= 0 else m
                for b, row in rows.items():
                    last = row[-1] if row else first(b)
                    try:
                        row.append(rig.parts(rig.mul(bfres.inverse(now[up[b]]), now[b]) if up[b] >= 0 else now[b], last))
                    except ValueError:                         # the bone it hangs on has no size at this moment: nothing to see
                        row.append(last)
            same = name in old and old[name][1] == frames
            tracks, differs, moved = dict(was), not same, {}
            for b, row in rows.items():
                bone, still = self.bones[b][0], self.bones[b][2]
                there = [rig.pose(was[bone], still, f) for f in range(len(row))] if bone in was else [still] * len(row)
                far = 0.0                                      # the bone itself is compared, not the numbers: a turn can be written in many ways
                for x, y in zip(row, there):
                    if max(abs(p - q) for p, q in zip(x, y)) > 1e-5:
                        x, y = rig.matrix(x), rig.matrix(y)
                        far = max([far] + [abs(x[i][k] - y[i][k]) / (close[0] if k < 3 else close[8]) for i in range(3) for k in range(4)])
                if far < 4 and same and bone in was or far < 1 and bone not in was:
                    continue
                differs, moved[b] = True, row
                numbers, curves = list(tidy(row[0])), {}
                for k in range(9):
                    line = [r[k] for r in row]
                    if max(line) - min(line) > close[k]:
                        curves[k] = rig.fit(line, close[k], True)
                tracks[bone] = (numbers, curves, was[bone][2] if bone in was else alone.get(bone, 0))
            if not same:                                       # another length: what the file does not have keeps its way, cut to it
                here = {self.bones[b][0] for b in rows}
                for bone in set(was) - here:
                    tracks[bone] = (was[bone][0], {k: rig.fit([rig.value(c, f) for f in range(frames + 1)], close[k]) for k, c in was[bone][1].items()}, was[bone][2])
            if name not in old:                                # a new one names every bone, as the game's own do: one that is
                like = film.tracks(next(iter(old))) if old else {}         # left out keeps the turn of the animation before it
                rest = {bone: still for bone, _, still in (b[:3] for b in self.bones)}
                for bone in like or rest:
                    if bone in tracks:
                        continue
                    if bone in rest:
                        parts = like[bone][0] if like else (0,) * 9
                        tracks[bone] = ([None if x is None else y for x, y in zip(parts, tidy(rest[bone]))], {}, alone.get(bone, 0))
                    else:                              # (two that only say how much room a Mii takes)
                        numbers, curves, flag = like[bone]
                        tracks[bone] = ([rig.value(curves[k], 0) if k in curves else x for k, x in enumerate(numbers)], {}, flag)
            if differs:
                self.animations[name] = (frames, old[name][2] if name in old else True, tracks, name not in old)
                self.moved[name] = moved

    def any(self):
        return bool(self.new or self.shapes or self.animations)

    def trimmed(self, note):
        """The changes alone as a .glb: what a mod may pass on. The game's own shapes and movements are not in it."""
        w = Writer(note)
        need = {b for _, held in self.shapes.values() for h in held for b, _ in h} | {b for m in self.moved.values() for b in m} | set(range(len(self.old), len(self.bones)))
        for b in list(need):
            while self.bones[b][1] >= 0:
                b = self.bones[b][1]
                need.add(b)
        need = sorted(need or {0})
        at, nodes = {b: n for n, b in enumerate(need)}, []
        for b in need:
            place, turn, size = written(self.bones[b][2])
            nodes.append({"name": self.bones[b][0], "translation": place, "rotation": turn, "scale": size})
            if self.bones[b][1] >= 0:
                nodes[at[self.bones[b][1]]].setdefault("children", []).append(at[b])
        back = [bfres.inverse(self.homes[b]) for b in need]
        skin = {"joints": list(range(len(need))), "inverseBindMatrices": w.add([[m[a][c] if a < 3 else float(c == 3) for c in range(4) for a in range(4)] for m in back], "MAT4")}
        materials, meshes, acts = [], [], []
        for name, (p, held) in self.shapes.items():
            a = {"POSITION": w.add(p.positions, "VEC3", box=True), "NORMAL": w.add(p.normals, "VEC3")}
            for key, rows in (("TEXCOORD_0", p.uvs), ("TEXCOORD_1", p.uvs2)):
                if rows:
                    a[key] = w.add(rows, "VEC2")
            a["JOINTS_0"] = w.add([[at[b] for b, _ in h] + [0] * (4 - len(h)) for h in held], "VEC4", "B")
            a["WEIGHTS_0"] = w.add([[x for _, x in h] + [0.0] * (4 - len(h)) for h in held], "VEC4")
            look = self.rig.material(self.model, self.added.get(name, name))
            if look not in materials:
                materials.append(look)
            meshes.append({"primitives": [{"attributes": a, "material": materials.index(look), "indices": w.add([i for t in p.triangles for i in t], "SCALAR", "I")}]})
            nodes.append({"name": name, "mesh": len(meshes) - 1, "skin": 0})
        for name, moved in self.moved.items():
            frames, samplers, channels = self.animations[name][0], [], []
            times = w.add([second(f) for f in range(frames + 1)], "SCALAR", box=True)
            for b, rows in moved.items():
                for path, kind, take in (("translation", "VEC3", 0), ("rotation", "VEC4", 1), ("scale", "VEC3", 2)):
                    samplers.append({"input": times, "output": w.add([written(x)[take] for x in rows], kind)})
                    channels.append({"sampler": len(samplers) - 1, "target": {"node": at[b], "path": path}})
            if channels:
                acts.append({"name": name, "samplers": samplers, "channels": channels})
        w.doc["asset"]["extras"] = {"ltdsdk": {"partial": True}}
        w.doc.update(nodes=nodes, skins=[skin], scenes=[{"nodes": [0] + list(range(len(need), len(nodes)))}], scene=0)
        for key, rows in (("meshes", meshes), ("materials", [{"name": m} for m in materials]), ("animations", acts)):
            if rows:
                w.doc[key] = rows
        return w.build()

    def film(self, film, once=()):
        """Puts the changed animations into a file (a Rig)."""
        for name, (frames, loop, tracks, new) in self.animations.items():
            film.set_animation(name, frames, loop and not (new and name in once), tracks)

    def apply(self, once=()):
        """The changed model file."""
        r, m = rig.Rig(self.data), self.model
        r.add_bones(m, self.new)
        for name, like in self.added.items():
            r.add_shape(m, like, name)
        kind = {s.name: s.skin for s in dict(self.file.models)[m]}
        kind.update({n: kind[like] for n, like in self.added.items()})
        use = {n: sorted({b for h in held for b, _ in h}) for n, (_, held) in self.shapes.items()}
        smooth, rigid = r.matrices(m, [b for n in use if kind[n] > 1 for b in use[n]], [b for n in use if kind[n] == 1 for b in use[n]])
        world = r.world(m)
        for n, (p, held) in self.shapes.items():
            balls = {}
            for b in use[n]:
                back = bfres.inverse(world[b])
                q = [bfres.move(back, x) for x, h in zip(p.positions, held) if any(k == b for k, _ in h)]
                lo, hi = ([f(x[c] for x in q) for c in range(3)] for f in (min, max))
                mid = tuple((a + z) / 2 for a, z in zip(lo, hi))
                balls[b] = mid + (max(math.dist(x, mid) for x in q),)
            r.hang(m, n, balls)
        self.film(r, once)
        file = bfres.Bfres(r.build())
        for s in dict(file.models)[m]:
            if s.name in self.shapes:
                p, held = self.shapes[s.name]
                number = smooth if s.skin > 1 else rigid
                s.replace_placed(p.positions, p.normals, p.uvs, p.triangles, [[(number[b], w) for b, w in h] for h in held] if s.skin else None,
                                 {"_u1": p.uvs2} if p.uvs2 and "_u1" in s.attributes else None)
        return file.build()
