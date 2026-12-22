"""MSBP message project (MsgPrjBn, version 4): the names of the message tags, from the game's own project.msbp.

TGG2 lists the tag groups (group number, its tags, name), TAG2 the tags (their parameters, name), TGP2 the parameters
(type, name; a list parameter names its items in TGL2). Read only: the tools use it to show {{Color:0000}} instead of
{{0.3:0000}} and to print a tag reference. Parameter bytes are never reinterpreted, so text round-trips exactly.
"""
import struct

PARAM_TYPES = {0: "u8", 1: "u16", 2: "u32", 3: "s8", 4: "s16", 5: "s32", 6: "f32", 8: "str", 9: "list"}


class Tag:
    def __init__(self, group, index, group_name, name, params):
        self.group, self.index, self.group_name, self.name, self.params = group, index, group_name, name, params

    @property
    def code(self):
        return "%d.%d" % (self.group, self.index)

    def describe(self):
        parts = []
        for pname, ptype, items in self.params:
            parts.append("%s: %s" % (pname, ", ".join("%s=%d" % (it, i) for i, it in enumerate(items)) if items else ptype))
        return "%-30s %-7s %s" % (self.group_name + "." + self.name, self.code, "; ".join(parts) or "(no parameters)")


def _table(body):
    n = struct.unpack_from("<H", body, 0)[0]
    offs = struct.unpack_from("<%dI" % n, body, 4)
    return [body[o:(offs[i + 1] if i + 1 < n else len(body))] for i, o in enumerate(offs)]


def _cstr(b, at):
    return b[at:b.index(b"\0", at)].decode("utf-8", "replace")


def parse(data: bytes):
    """All tags of the project, as a list of Tag."""
    if data[:8] != b"MsgPrjBn":
        raise ValueError("not an MSBP file")
    count = struct.unpack_from("<H", data, 0x0E)[0]
    pos, secs = 0x20, {}
    for _ in range(count):
        magic = data[pos:pos + 4].decode("ascii")
        size = struct.unpack_from("<I", data, pos + 4)[0]
        secs[magic] = data[pos + 16:pos + 16 + size]
        pos += 16 + size
        pos += -pos % 16
    if not {"TGG2", "TAG2", "TGP2"} <= secs.keys():
        return []
    items = _table(secs["TGL2"]) if "TGL2" in secs else []
    params = []
    for p in _table(secs["TGP2"]):
        ptype = p[0]
        if ptype == 9:
            n = struct.unpack_from("<H", p, 2)[0]
            idx = struct.unpack_from("<%dH" % n, p, 4)
            params.append((_cstr(p, 4 + 2 * n), "list", [_cstr(items[i], 0) for i in idx]))
        else:
            params.append((_cstr(p, 1), PARAM_TYPES.get(ptype, "type%d" % ptype), []))
    tags = []
    for t in _table(secs["TAG2"]):
        n = struct.unpack_from("<H", t, 0)[0]
        idx = struct.unpack_from("<%dH" % n, t, 2)
        tags.append((_cstr(t, 2 + 2 * n), [params[i] for i in idx]))
    out = []
    for g in _table(secs["TGG2"]):
        gid, n = struct.unpack_from("<HH", g, 0)
        idx = struct.unpack_from("<%dH" % n, g, 4)
        gname = _cstr(g, 4 + 2 * n)
        for local, ti in enumerate(idx):
            name, ps = tags[ti]
            out.append(Tag(gid, local, gname, name, ps))
    return out


def names(tags):
    """(group, index) -> the token name: the tag's own name where it is unique, else Group.Name."""
    count = {}
    for t in tags:
        count[t.name] = count.get(t.name, 0) + 1
    return {(t.group, t.index): (t.name if count[t.name] == 1 else t.group_name + "." + t.name) for t in tags}
