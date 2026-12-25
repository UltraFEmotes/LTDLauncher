"""AINB node trees, read completely (LTDSDK's own reader, written from the published layout of the format: header, commands,
nodes, blackboard, properties, input/output parameters, plugs, transitions, queries, modules, actions, replacement table).
Version 0x408 (this game) and 0x407.

    tree = AinbTree.parse(data)
    tree.to_json()          # an editable description: every node, its parameters and its links

Strings in the file are offsets into the string pool at the end; here they are decoded to text. Sections this reader keeps
as raw bytes (expressions "EXB", enum resolve entries) are kept unchanged.
"""
import hashlib
import struct

PARAM_TYPES = ("int", "bool", "float", "string", "vec3", "pointer")
BB_TYPES_408 = ("string", "s32", "u32", "f32", "bool", "vec3", "voidptr")
BB_TYPES_407 = ("string", "s32", "f32", "bool", "vec3", "voidptr")
PLUG_TYPES = ("generic", "plug01", "child", "transition", "string", "int", "plug06", "plug07", "plug08", "plug09")
NULL_INDEX = 0x7FFF


class AinbError(ValueError):
    pass


START = 4    # a node's mark: made together with the tree (the first node of every command, the states of a state machine)


class AinbDoc:
    """An AINB as editable records, written back with every section laid out again (absolute offsets recomputed).

    The string pool keeps its original order and new strings are appended, so every record that holds string offsets
    (properties, parameters, plugs, the blackboard, ...) stays valid as raw bytes. An unedited file builds byte for byte."""

    def __init__(self, data: bytes):
        t = AinbTree(data)
        d = t.data
        self.t = t
        self.header = list(struct.unpack_from("<28I", d, 4))
        self.pool_bytes = bytearray(d[t.o_pool:])
        self._pool_index = {}
        o = 0
        while o < len(self.pool_bytes):
            e = self.pool_bytes.find(b"\0", o)
            e = len(self.pool_bytes) if e < 0 else e
            self._pool_index.setdefault(self.pool_bytes[o:e].decode("utf-8", "replace"), o)
            o = e + 1
        self.commands = [bytearray(d[0x74 + 0x18 * i:0x74 + 0x18 * (i + 1)]) for i in range(t.n_commands)]
        base = 0x74 + 0x18 * t.n_commands
        self.nodes = [bytearray(d[base + 0x3C * i:base + 0x3C * (i + 1)]) for i in range(t.n_nodes)]
        self.blackboard = bytes(d[t.o_blackboard:t.blackboard_end])
        # node parameter blocks: head (0xA4) + plug table + plugs (raw, in table order)
        self.node_heads, self.node_plugs = [], []
        offs = sorted([n["param_offset"] for n in t.nodes] + [t.o_attach_index])
        for n in t.nodes:
            o = n["param_offset"]
            end = next(x for x in offs if x > o)
            info = [struct.unpack_from("<BB", d, o + 0x90 + 2 * k) for k in range(10)]
            nplugs = sum(c for c, _ in info)
            table = [_u32(d, o + 0xA4 + 4 * k) for k in range(nplugs)]
            bounds = sorted(table) + [end]
            plugs = []
            for po in table:
                nxt = bounds[bounds.index(po) + 1]
                plugs.append(bytearray(d[po:nxt]))
            if table and min(table) != o + 0xA4 + 4 * nplugs:
                raise AinbError("node %d: plugs do not follow the plug table" % n["index"])
            self.node_heads.append(bytearray(d[o:o + 0xA4]))
            self.node_plugs.append(plugs)
        self.attachment_index = bytes(d[t.o_attach_index:t.o_attach])
        self.attachments = [bytearray(d[t.o_attach + 0x10 * k:t.o_attach + 0x10 * (k + 1)]) for k in range(t.n_attachments)]
        self.attachment_params = [bytes(d[a["param_offset"]:a["param_offset"] + 0x64]) for a in t.attachments]
        att_end = t.o_attach + 0x10 * t.n_attachments + 0x64 * t.n_attachments
        if att_end != t.o_props:
            raise AinbError("attachment parameters end at %#x, properties start at %#x" % (att_end, t.o_props))
        # properties and input/output parameters: per type lists of raw entries
        poffs = list(struct.unpack_from("<6I", d, t.o_props)) + [t.o_io]
        psize = [0xC, 0xC, 0xC, 0xC, 0x14, 0xC]
        self.properties = [[bytes(d[x:x + psize[k]]) for x in range(poffs[k], poffs[k + 1], psize[k])] for k in range(6)]
        io = struct.unpack_from("<12I", d, t.o_io)
        isize, osize = [0x10, 0x10, 0x10, 0x10, 0x18, 0x14], [4, 4, 4, 4, 4, 8]
        self.inputs, self.outputs = [], []
        for k in range(6):
            self.inputs.append([bytes(d[x:x + isize[k]]) for x in range(io[2 * k], io[2 * k + 1], isize[k])])
            end = io[2 * k + 2] if k < 5 else t.o_multi
            self.outputs.append([bytes(d[x:x + osize[k]]) for x in range(io[2 * k + 1], end, osize[k])])
        self.multi = bytes(d[t.o_multi:t.o_transitions])
        # transitions: records (4 or 8 bytes) in table order
        self.transitions = []
        if t.o_transitions < t.o_query:
            first = _u32(d, t.o_transitions)
            table = [_u32(d, t.o_transitions + 4 * k) for k in range((first - t.o_transitions) // 4)]
            for r in table:
                size = 8 if _u32(d, r) & 0xFF == 0 else 4
                self.transitions.append(bytes(d[r:r + size]))
            ends = (max(table) + (8 if _u32(d, max(table)) & 0xFF == 0 else 4)) if table else t.o_transitions
            if ends != t.o_query:
                raise AinbError("transitions end at %#x, queries start at %#x" % (ends, t.o_query))
        qend = t.o_expr if t.o_expr else t.o_module
        self.queries = bytes(d[t.o_query:qend])
        self.expressions = bytes(d[t.o_expr:t.o_module]) if t.o_expr else b""
        self.modules = bytes(d[t.o_module:t.o_action])
        self.actions = bytes(d[t.o_action:t.o_bbid])
        self.bbid = bytes(d[t.o_bbid:t.o_bbid + 8])
        rest = t.o_bbid + 8
        self.x58 = b""
        if t.x58:
            if t.x58 != rest:
                raise AinbError("0x58 section at %#x, expected %#x" % (t.x58, rest))
            self.x58 = bytes(d[t.x58:t.x58 + 0x10])
            rest += 0x10
        if t.o_replace != rest:
            raise AinbError("replacement table at %#x, expected %#x" % (t.o_replace, rest))
        n_rep = struct.unpack_from("<H", d, t.o_replace + 2)[0]
        self.replacement = bytes(d[t.o_replace:t.o_replace + 8 + 8 * n_rep])
        rest = t.o_replace + 8 + 8 * n_rep
        if t.x6c != rest:
            raise AinbError("0x6C section at %#x, expected %#x" % (t.x6c, rest))
        self.x6c = bytes(d[t.x6c:t.x6c + 4])
        if t.o_enum != t.x6c + 4:
            raise AinbError("enum table at %#x, expected %#x" % (t.o_enum, t.x6c + 4))
        self.enum = bytes(d[t.o_enum:t.o_pool])

    @classmethod
    def parse(cls, data):
        return cls(data)

    def string(self, text: str) -> int:
        """The pool offset of text (appended when new)."""
        if text not in self._pool_index:
            self._pool_index[text] = len(self.pool_bytes)
            self.pool_bytes += text.encode("utf-8") + b"\0"
        return self._pool_index[text]

    # ------------------------------------------------------------------ editing
    PSIZE = (0xC, 0xC, 0xC, 0xC, 0x14, 0xC)

    def pool_text(self, off):
        e = self.pool_bytes.find(b"\0", off)
        return self.pool_bytes[off:e].decode("utf-8", "replace")

    def _head(self, i):
        h = self.node_heads[i]
        props = [list(struct.unpack_from("<II", h, 8 * t)) for t in range(6)]
        io = [list(struct.unpack_from("<4I", h, 0x30 + 16 * t)) for t in range(6)]
        plugs = [list(struct.unpack_from("<BB", h, 0x90 + 2 * t)) for t in range(10)]
        return props, io, plugs

    def _set_head(self, i, props, io, plugs):
        h = self.node_heads[i]
        for t in range(6):
            struct.pack_into("<II", h, 8 * t, *props[t])
            struct.pack_into("<4I", h, 0x30 + 16 * t, *io[t])
        for t in range(10):
            struct.pack_into("<BB", h, 0x90 + 2 * t, *plugs[t])

    def node_name(self, i):
        return self.pool_text(_u32(self.nodes[i], 8))

    def _input_at(self, i, name):
        _, io, _ = self._head(i)
        for t in range(6):
            base, count = io[t][0], io[t][1]
            for k in range(base, base + count):
                if self.pool_text(_u32(self.inputs[t][k], 0)) == name:
                    return t, k
        raise AinbError("node %d (%s) has no input %s" % (i, self.node_name(i), name))

    def blackboard_index(self, param_kind, name):
        """Index of a blackboard entry within its type (what an input's source flags hold)."""
        bbtype = {"int": "s32", "bool": "bool", "float": "f32", "string": "string", "vec3": "vec3", "pointer": "voidptr"}[param_kind]
        names = [b["name"] for b in AinbTree(self.build()).blackboard if b["type"] == bbtype]
        if name not in names:
            raise AinbError("the tree's blackboard has no %s entry %r" % (bbtype, name))
        return names.index(name)

    def add_module(self, path, category="AI"):
        """Lists a module file (e.g. 'HoldXLinkDirection.module.ainb') among the modules the tree uses."""
        n = struct.unpack_from("<I", self.modules, 0)[0]
        have = [self.pool_text(struct.unpack_from("<I", self.modules, 4 + 12 * k)[0]) for k in range(n)]
        if path in have:
            return
        self.modules = struct.pack("<I", n + 1) + bytes(self.modules[4:4 + 12 * n]) + \
            struct.pack("<III", self.string(path), self.string(category), 1) + bytes(self.modules[4 + 12 * n:])

    def set_input(self, i, name, value=None, node=None, output=0, blackboard=None):
        """An input gets a fixed value, (node=) the output of another node, or (blackboard=) a blackboard entry."""
        t, k = self._input_at(i, name)
        e = bytearray(self.inputs[t][k])
        vpos = 12 if t != 5 else 16
        if blackboard is not None:
            struct.pack_into("<hhI", e, vpos - 8, -1, 0, 0x80000000 | self.blackboard_index(PARAM_TYPES[t], blackboard))
        elif node is not None:
            struct.pack_into("<hhI", e, vpos - 8, node, output, 0)
        else:
            struct.pack_into("<hhI", e, vpos - 8, -1, 0, 0x00800000)
            kind = PARAM_TYPES[t]
            if kind == "string":
                struct.pack_into("<I", e, vpos, self.string(value))
            elif kind == "int":
                struct.pack_into("<i", e, vpos, int(value))
            elif kind == "bool":
                struct.pack_into("<I", e, vpos, 1 if value else 0)
            elif kind == "float":
                struct.pack_into("<f", e, vpos, float(value))
            elif kind == "vec3":
                struct.pack_into("<3f", e, vpos, *value)
        self.inputs[t][k] = bytes(e)

    def set_property(self, i, name, value):
        props, _, _ = self._head(i)
        for t in range(6):
            base, count = props[t]
            for k in range(base, base + count):
                e = bytearray(self.properties[t][k])
                if self.pool_text(_u32(e, 0)) != name:
                    continue
                kind = PARAM_TYPES[t]
                if kind == "string":
                    struct.pack_into("<I", e, 8, self.string(value))
                elif kind in ("int", "bool"):
                    struct.pack_into("<i", e, 8, int(value))
                elif kind == "float":
                    struct.pack_into("<f", e, 8, float(value))
                self.properties[t][k] = bytes(e)
                return
        raise AinbError("node %d has no property %s" % (i, name))

    def plugs(self, i, kind):
        """[(index in the node's plug list, raw bytes)] of one plug type."""
        _, _, info = self._head(i)
        t = PLUG_TYPES.index(kind)
        count, base = info[t]
        return [(base + k, self.node_plugs[i][base + k]) for k in range(count)]

    def set_plug(self, i, kind, n, target=None, condition=None, transition=None):
        """The n-th plug of a type: another target node, S32-selector condition, or transition index."""
        k, raw = self.plugs(i, kind)[n]
        raw = bytearray(raw)
        if target is not None:
            struct.pack_into("<i", raw, 0, target)
        if transition is not None:
            struct.pack_into("<I", raw, 4, transition)
        if condition is not None:
            struct.pack_into("<i", raw, 12, condition)
        self.node_plugs[i][k] = raw

    def add_plug(self, i, kind, raw):
        """Appends a plug of a type (raw bytes, target node first); later plug types move up one."""
        props, io, info = self._head(i)
        t = PLUG_TYPES.index(kind)
        count, base = info[t]
        if count == 0:
            base = sum(c for c, _ in info[:t])
        at = base + count
        self.node_plugs[i].insert(at, bytearray(raw))
        info[t] = [count + 1, base]
        for u in range(t + 1, 10):
            if info[u][0]:
                info[u][1] += 1
        self._set_head(i, props, io, info)

    def remove_plugs(self, i, kind):
        """Removes every plug of a type from a node (later plug types move down)."""
        props, io, info = self._head(i)
        t = PLUG_TYPES.index(kind)
        count, base = info[t]
        if not count:
            return
        del self.node_plugs[i][base:base + count]
        info[t] = [0, 0]
        for u in range(t + 1, 10):
            if info[u][0]:
                info[u][1] -= count
        self._set_head(i, props, io, info)

    def add_transition(self, command=None):
        """A transition record: command name (choice / state-end transitions, type 0) or a plain one (type 1)."""
        rec = struct.pack("<II", 0, self.string(command)) if command is not None else struct.pack("<I", 1)
        self.transitions.append(rec)
        return len(self.transitions) - 1

    def clone_node(self, src, idx, keep_plugs=True):
        """Copies node idx of src (this doc or another AinbDoc) to the end of this one; strings are remapped, the copy's
        input sources to nodes are kept as they are (fix them with set_input), its queries are dropped. Returns its index."""
        same = src is self
        remap = (lambda off: off) if same else (lambda off: self.string(src.pool_text(off)))
        head = bytearray(src.nodes[idx])
        n_attach, = struct.unpack_from("<H", head, 4)
        n_expr, _, n_multi = struct.unpack_from("<HHH", head, 0x18)
        if n_attach or n_expr or n_multi:
            raise AinbError("node %d (%s) has attachments, expressions or multi-inputs: clone_node does not copy those yet"
                            % (idx, src.node_name(idx)))
        bb_map = None
        if not same:
            name = src.node_name(idx)
            if name.endswith(".module"):
                self.add_module(name + ".ainb")
            # blackboard reads point into src's blackboard: re-map them by name (an entry this tree lacks -> the default)
            mine, theirs = AinbTree(self.build()).blackboard, AinbTree(src.build()).blackboard
            bb_map = {}
            for typ in {b["type"] for b in theirs}:
                th = [b["name"] for b in theirs if b["type"] == typ]
                mn = [b["name"] for b in mine if b["type"] == typ]
                bb_map[typ] = {k: (mn.index(n) if n in mn else None) for k, n in enumerate(th)}
        new = len(self.nodes)
        struct.pack_into("<h", head, 2, new)
        struct.pack_into("<I", head, 8, remap(_u32(head, 8)))
        struct.pack_into("<HH", head, 0x24, 0, 0)                   # base query, query count
        struct.pack_into("<H", head, 4, 0)                          # attachments
        own = "%s %d %s " % (self.pool_text(self.header[1]), new, src.node_name(idx))      # an id of its own, the same in every build
        head[0x2C:0x3C] = hashlib.md5(own.encode("utf-8") + bytes(head[0x2C:0x3C])).digest()
        props, io, info = src._head(idx)
        nprops, nio = [], []
        for t in range(6):
            base, count = props[t]
            nb = len(self.properties[t])
            for k in range(base, base + count):
                e = bytearray(src.properties[t][k])
                struct.pack_into("<I", e, 0, remap(_u32(e, 0)))
                if PARAM_TYPES[t] == "pointer":
                    struct.pack_into("<I", e, 4, remap(_u32(e, 4)))
                elif PARAM_TYPES[t] == "string":
                    struct.pack_into("<I", e, 8, remap(_u32(e, 8)))
                self.properties[t].append(bytes(e))
            nprops.append([nb if count else 0, count])
            ib, ic, ob, oc = io[t]
            nib, nob = len(self.inputs[t]), len(self.outputs[t])
            for k in range(ib, ib + ic):
                e = bytearray(src.inputs[t][k])
                struct.pack_into("<I", e, 0, remap(_u32(e, 0)))
                if PARAM_TYPES[t] == "pointer":
                    struct.pack_into("<I", e, 4, remap(_u32(e, 4)))
                elif PARAM_TYPES[t] == "string":
                    struct.pack_into("<I", e, 12, remap(_u32(e, 12)))
                vpos = 12 if t != 5 else 16
                node_src, _, flags = struct.unpack_from("<hhI", e, vpos - 8)
                if bb_map is not None and node_src < 0 and flags & 0x80000000:
                    bbtype = {"int": "s32", "bool": "bool", "float": "f32", "string": "string", "vec3": "vec3",
                              "pointer": "voidptr"}[PARAM_TYPES[t]]
                    to = bb_map.get(bbtype, {}).get(flags & 0xFFFF)
                    flags = (0x80000000 | to) if to is not None else 0x00800000
                    struct.pack_into("<hhI", e, vpos - 8, -1, 0, flags)
                elif bb_map is not None and node_src >= 0:
                    struct.pack_into("<hhI", e, vpos - 8, -1, 0, 0x00800000)    # another tree's node: default until set
                self.inputs[t].append(bytes(e))
            for k in range(ob, ob + oc):
                e = bytearray(src.outputs[t][k])
                w = _u32(e, 0)
                struct.pack_into("<I", e, 0, (w & 0xC0000000) | remap(w & 0x3FFFFFFF))
                if PARAM_TYPES[t] == "pointer":
                    struct.pack_into("<I", e, 4, remap(_u32(e, 4)))
                self.outputs[t].append(bytes(e))
            nio.append([nib if ic else 0, ic, nob if oc else 0, oc])
        plugs = []
        ninfo = [[0, 0] for _ in range(10)]
        if keep_plugs:
            for t in range(10):
                count, base = info[t]
                ninfo[t] = [count, len(plugs) if count else 0]
                for k in range(base, base + count):
                    raw = bytearray(src.node_plugs[idx][k])
                    if PLUG_TYPES[t] != "transition" and len(raw) >= 8 and not same:
                        struct.pack_into("<I", raw, 4, remap(_u32(raw, 4)))
                    plugs.append(raw)
        self.nodes.append(head)
        self.node_heads.append(bytearray(src.node_heads[idx]))
        self.node_plugs.append(plugs)
        self._set_head(new, nprops, nio, ninfo)
        return new

    def query_ordinal(self, node):
        return [i for i, n in enumerate(self.nodes) if n[6] & 1].index(node)

    def use_query(self, consumer, query_node, input_name, more=()):
        """consumer's input input_name takes query_node's first output, and each (input, output index) of more the
        others; the query becomes consumer's (one) query."""
        self.set_input(consumer, input_name, node=query_node, output=0)
        for name, out in more:
            self.set_input(consumer, name, node=query_node, output=out)
        base = len(self.queries) // 4
        self.queries += struct.pack("<HH", self.query_ordinal(query_node), 0)
        struct.pack_into("<HH", self.nodes[consumer], 0x24, base, 1)
        is_int = self._input_at(consumer, input_name)[0] == 0
        self.add_plug(consumer, "int" if is_int else "generic",
                      struct.pack("<iI", query_node, self.string(input_name)) + (b"\0" * 8 if is_int else b""))

    def set_root(self, node, command=0):
        """Let a command start at another node. The game makes a tree's nodes from the ones with this mark on: a first node
        without it isn't there when the tree starts, and the game closes."""
        old, = struct.unpack_from("<H", self.commands[command], 20)
        struct.pack_into("<H", self.commands[command], 20, node)
        if old < len(self.nodes) and old not in [struct.unpack_from("<H", c, 20)[0] for c in self.commands]:
            self.nodes[old][6] &= ~START
        self.nodes[node][6] |= START

    def build(self) -> bytes:
        out = bytearray(0x74)
        h = list(self.header)
        H = lambda name: ("version name commands nodes queries attachments outputs blackboard pool enum props transitions io "
                          "multi attach attach_index expr replace query x50 x54 x58 module category_name category action x6c "
                          "bbid").split().index(name)
        h[H("commands")], h[H("nodes")], h[H("attachments")] = len(self.commands), len(self.nodes), len(self.attachments)
        h[H("queries")] = sum(1 for n in self.nodes if n[6] & 1)
        h[H("outputs")] = sum(1 for n in self.nodes if 200 <= struct.unpack_from("<H", n, 0)[0] < 300)
        for c in self.commands:
            out += c
        node_at = len(out)
        for n in self.nodes:
            out += n
        h[H("blackboard")] = len(out)
        out += self.blackboard
        for i, (head, plugs) in enumerate(zip(self.node_heads, self.node_plugs)):
            struct.pack_into("<I", self.nodes[i], 0x14, len(out))
            out[node_at + 0x3C * i:node_at + 0x3C * (i + 1)] = self.nodes[i]
            table_at = len(out) + 0xA4
            out += head
            out += bytes(4 * len(plugs))
            for k, p in enumerate(plugs):
                struct.pack_into("<I", out, table_at + 4 * k, len(out))
                out += p
        h[H("attach_index")] = len(out)
        out += self.attachment_index
        h[H("attach")] = len(out)
        params_at = len(out) + 0x10 * len(self.attachments)
        for k, a in enumerate(self.attachments):
            struct.pack_into("<I", a, 4, params_at + 0x64 * k)
            out += a
        for p in self.attachment_params:
            out += p
        h[H("props")] = len(out)
        heads = len(out)
        out += bytes(0x18)
        for k in range(6):
            struct.pack_into("<I", out, heads + 4 * k, len(out))
            for e in self.properties[k]:
                out += e
        h[H("io")] = len(out)
        heads = len(out)
        out += bytes(0x30)
        for k in range(6):
            struct.pack_into("<I", out, heads + 8 * k, len(out))
            for e in self.inputs[k]:
                out += e
            struct.pack_into("<I", out, heads + 8 * k + 4, len(out))
            for e in self.outputs[k]:
                out += e
        h[H("multi")] = len(out)
        out += self.multi
        h[H("transitions")] = h[H("x50")] = len(out)
        table_at = len(out)
        out += bytes(4 * len(self.transitions))
        for k, r in enumerate(self.transitions):
            struct.pack_into("<I", out, table_at + 4 * k, len(out))
            out += r
        h[H("query")] = len(out)
        out += self.queries
        h[H("expr")] = len(out) if self.expressions else 0
        out += self.expressions
        h[H("module")] = len(out)
        out += self.modules
        h[H("action")] = len(out)
        out += self.actions
        h[H("bbid")] = len(out)
        out += self.bbid
        h[H("x58")] = len(out) if self.x58 else 0
        out += self.x58
        h[H("replace")] = len(out)
        out += self.replacement
        h[H("x6c")] = len(out)
        out += self.x6c
        h[H("enum")] = len(out)
        out += self.enum
        h[H("pool")] = len(out)
        out += self.pool_bytes
        out[0:4] = b"AIB "
        struct.pack_into("<28I", out, 4, *h)
        return bytes(out)


def _u32(d, o):
    return struct.unpack_from("<I", d, o)[0]


def _guid(b):
    a, b2, c = struct.unpack_from("<IHH", b, 0)
    rest = b[8:16]
    return "%08x-%04x-%04x-%s-%s" % (a, b2, c, rest[:2].hex(), rest[2:].hex())


class AinbTree:
    def __init__(self, data: bytes):
        if data[:4] != b"AIB ":
            raise AinbError("not an AINB file")
        self.data = bytes(data)
        d = self.data
        h = struct.unpack_from("<4s28I", d, 0)
        (_, self.version, self.name_off, self.n_commands, self.n_nodes, self.n_queries, self.n_attachments, self.n_outputs,
         self.o_blackboard, self.o_pool, self.o_enum, self.o_props, self.o_transitions, self.o_io, self.o_multi, self.o_attach,
         self.o_attach_index, self.o_expr, self.o_replace, self.o_query, self.x50, self.x54, self.x58, self.o_module,
         self.category_name, self.category, self.o_action, self.x6c, self.o_bbid) = h
        if self.version not in (0x407, 0x408):
            raise AinbError("AINB version %#x (0x407 and 0x408 are read)" % self.version)
        self.node_size = 0x3C
        self.pool = {}
        o = self.o_pool
        while o < len(d):
            e = d.find(b"\0", o)
            e = len(d) if e < 0 else e
            self.pool[o - self.o_pool] = d[o:e].decode("utf-8", "replace")
            o = e + 1
        self.name = self.s(self.name_off)
        self.category_text = self.s(self.category_name)
        self._read_commands()
        self._read_nodes()
        self._read_blackboard()
        self._read_properties()
        self._read_io()
        self._read_multi()
        self._read_transitions()
        self._read_queries()
        self._read_attachments()
        self._read_modules_actions()
        self._read_replacements()
        self._read_node_params()

    @classmethod
    def parse(cls, data):
        return cls(data)

    def s(self, off):
        if off not in self.pool:
            raise AinbError("string offset %#x is not the start of a pool string" % off)
        return self.pool[off]

    # ------------------------------------------------------------------ sections
    def _read_commands(self):
        d = self.data
        self.commands = []
        for i in range(self.n_commands):
            o = 0x74 + 0x18 * i
            name, = struct.unpack_from("<I", d, o)
            root, second = struct.unpack_from("<HH", d, o + 0x14)
            self.commands.append({"name": self.s(name), "guid": _guid(d[o + 4:o + 0x14]), "root": root,
                                  "secondary_root": second - 1 if second else None})

    def _read_nodes(self):
        d = self.data
        base = 0x74 + 0x18 * self.n_commands
        self.nodes = []
        for i in range(self.n_nodes):
            o = base + self.node_size * i
            (ntype, index, n_attach, flags, _pad, name, name_hash, unk1, param_off, n_expr, expr_io, n_multi, _pad2,
             base_attach, base_query, n_query, state_info) = struct.unpack_from("<HhHBBIIIIHHHHIHHI", d, o)
            if index != i:
                raise AinbError("node %d has index %d" % (i, index))
            self.nodes.append({"index": index, "type": ntype, "name": self.s(name), "name_hash": name_hash, "flags": flags,
                               "unk1": unk1, "param_offset": param_off, "expression_count": n_expr, "expression_io_size": expr_io,
                               "multi_param_count": n_multi, "attachment_count": n_attach, "base_attachment": base_attach,
                               "base_query": base_query, "query_count": n_query, "state_info": state_info,
                               "guid": _guid(d[o + 0x2C:o + 0x3C])})

    def _read_blackboard(self):
        d = self.data
        types = BB_TYPES_408 if self.version >= 0x408 else BB_TYPES_407
        o = self.o_blackboard
        head = [struct.unpack_from("<HHHH", d, o + 8 * t) for t in range(len(types))]
        info = o + 8 * len(types)
        total = sum(h[0] for h in head)
        values = info + 8 * total
        self.blackboard = []
        files = set()
        for t, (count, base, voff, _pad) in enumerate(head):
            size = {"vec3": 12, "voidptr": 0}.get(types[t], 4)
            for k in range(count):
                flags, notes = struct.unpack_from("<II", d, info + 8 * (base + k))
                entry = {"type": types[t], "name": self.s(flags & 0x3FFFFF), "inherit": (flags >> 22) & 3,
                         "notes": self.s(notes)}
                if flags >> 31:
                    entry["file"] = (flags >> 24) & 0x7F
                    files.add(entry["file"])
                if size:
                    raw = d[values + voff + size * k:values + voff + size * (k + 1)]
                    entry["value"] = {"string": lambda r: self.s(_u32(r, 0)), "s32": lambda r: struct.unpack("<i", r)[0],
                                      "u32": lambda r: _u32(r, 0), "f32": lambda r: struct.unpack("<f", r)[0],
                                      "bool": lambda r: bool(_u32(r, 0)), "vec3": lambda r: list(struct.unpack("<3f", r))}[types[t]](raw)
                self.blackboard.append(entry)
        end_values = values + sum(h[0] * {"vec3": 12, "voidptr": 0}.get(types[t], 4) for t, h in enumerate(head))
        self.blackboard_files = []
        for k in range(len(files)):
            name, *hashes = struct.unpack_from("<4I", d, end_values + 16 * k)
            self.blackboard_files.append({"file": self.s(name), "hashes": hashes})
        self.blackboard_end = end_values + 16 * len(files)

    def _read_properties(self):
        d = self.data
        offs = list(struct.unpack_from("<6I", d, self.o_props)) + [self.o_io]
        self.properties = {}
        for t, kind in enumerate(PARAM_TYPES):
            size = {"vec3": 0x14}.get(kind, 0xC)
            lst = []
            for o in range(offs[t], offs[t + 1], size):
                name = _u32(d, o)
                if kind == "pointer":
                    cls, flags = struct.unpack_from("<II", d, o + 4)
                    lst.append({"name": self.s(name), "class": self.s(cls), "flags": flags})
                    continue
                flags = _u32(d, o + 4)
                lst.append({"name": self.s(name), "flags": flags, "value": self._value(kind, d[o + 8:o + size])})
            self.properties[kind] = lst

    def _value(self, kind, raw):
        if kind == "int":
            return struct.unpack("<i", raw[:4])[0]
        if kind == "bool":
            return bool(_u32(raw, 0))
        if kind == "float":
            return struct.unpack("<f", raw[:4])[0]
        if kind == "string":
            return self.s(_u32(raw, 0))
        if kind == "vec3":
            return list(struct.unpack("<3f", raw[:12]))
        return None

    def _source(self, raw):
        node, out, flags = struct.unpack("<hhI", raw)
        return {"node": node, "output": out, "flags": flags}

    def _read_io(self):
        d = self.data
        pairs = struct.unpack_from("<12I", d, self.o_io)
        ins = pairs[0::2]
        outs = pairs[1::2]
        self.inputs, self.outputs = {}, {}
        for t, kind in enumerate(PARAM_TYPES):
            size = {"vec3": 0x18, "pointer": 0x14}.get(kind, 0x10)
            lst = []
            for o in range(ins[t], outs[t], size):
                name = _u32(d, o)
                p = o + 4
                entry = {"name": self.s(name)}
                if kind == "pointer":
                    entry["class"] = self.s(_u32(d, p))
                    p += 4
                entry["source"] = self._source(d[p:p + 8])
                p += 8
                entry["default"] = self._value(kind, d[p:o + size]) if kind != "pointer" else _u32(d, p)
                lst.append(entry)
            self.inputs[kind] = lst
            end = ins[t + 1] if t + 1 < 6 else self.o_multi
            osize = 8 if kind == "pointer" else 4
            lst = []
            for o in range(outs[t], end, osize):
                w = _u32(d, o)
                entry = {"name": self.s(w & 0x3FFFFFFF), "is_output": bool(w >> 31), "bits30": (w >> 30) & 1}
                if kind == "pointer":
                    entry["class"] = self.s(_u32(d, o + 4))
                lst.append(entry)
            self.outputs[kind] = lst

    def _read_multi(self):
        d = self.data
        self.multi = [self._source(d[o:o + 8]) for o in range(self.o_multi, self.o_transitions, 8)]

    def _read_transitions(self):
        d = self.data
        self.transitions = []
        o = self.o_transitions
        end = self.o_query
        if o >= end:
            return
        first = _u32(d, o)
        for k in range((first - o) // 4):
            r = _u32(d, o + 4 * k)
            flags = _u32(d, r)
            t = {"type": flags & 0xFF, "update_post_calc": bool(flags >> 31), "flags": flags}
            if flags & 0xFF == 0:
                t["command"] = self.s(_u32(d, r + 4))
            self.transitions.append(t)

    def _read_queries(self):
        d = self.data
        end = self.o_expr if self.o_expr else self.o_module
        self.queries = [struct.unpack_from("<HH", d, o) for o in range(self.o_query, end, 4)]
        self.expressions = d[self.o_expr:self.o_module] if self.o_expr else b""

    def _read_attachments(self):
        d = self.data
        self.attachment_index = [_u32(d, o) for o in range(self.o_attach_index, self.o_attach, 4)]
        self.attachments = []
        for k in range(self.n_attachments):
            o = self.o_attach + 0x10 * k
            name, poff, n_expr, expr_io, name_hash = struct.unpack_from("<IIHHI", d, o)
            block = d[poff:poff + 0x64]
            props = [struct.unpack_from("<II", block, 4 + 8 * t) for t in range(6)]
            self.attachments.append({"name": self.s(name), "param_offset": poff, "expression_count": n_expr,
                                     "expression_io_size": expr_io, "name_hash": name_hash, "debug": _u32(block, 0),
                                     "properties": props, "tail": block[0x34:0x64].hex()})

    def _read_modules_actions(self):
        d = self.data
        self.modules, self.actions = [], []
        n = _u32(d, self.o_module)
        for k in range(n):
            path, cat, inst = struct.unpack_from("<III", d, self.o_module + 4 + 12 * k)
            self.modules.append({"path": self.s(path), "category": self.s(cat), "instances": inst})
        n = _u32(d, self.o_action)
        for k in range(n):
            node, slot, act = struct.unpack_from("<iII", d, self.o_action + 4 + 12 * k)
            self.actions.append({"node": node, "slot": self.s(slot), "action": self.s(act)})
        self.blackboard_id = struct.unpack_from("<II", d, self.o_bbid) if self.o_bbid else None

    def _read_replacements(self):
        d = self.data
        self.replacements = None
        if not self.o_replace:
            return
        flag, _pad, n, nodes_after, attach_after = struct.unpack_from("<BBHhh", d, self.o_replace)
        entries = [struct.unpack_from("<BBhhh", d, self.o_replace + 8 + 8 * k) for k in range(n)]
        self.replacements = {"flag": flag, "node_count_after": nodes_after, "attachment_count_after": attach_after,
                             "entries": [{"type": e[0], "node": e[2], "replace": e[3], "new": e[4]} for e in entries]}

    def bb_name(self, param_kind, index):
        """The blackboard entry an input of this parameter type reads: index counts within the matching blackboard type."""
        bbtype = {"int": "s32", "bool": "bool", "float": "f32", "string": "string", "vec3": "vec3", "pointer": "voidptr"}[param_kind]
        same = [b for b in self.blackboard if b["type"] == bbtype]
        return same[index]["name"] if index < len(same) else "#%d" % index

    def describe(self):
        """A readable listing of the tree: commands, blackboard, and every node with its values, inputs and links."""
        out = ["%s (%s), %d nodes" % (self.name, self.category_text, len(self.nodes))]
        for c in self.commands:
            out.append("command %s: root node %d" % (c["name"], c["root"]))
        out.append("blackboard: " + ", ".join("%s %s%s" % (b["type"], b["name"], ("=" + repr(b["value"])) if "value" in b else "")
                                              for b in self.blackboard))
        for n in self.nodes:
            label = n["name"] or "<type %d>" % n["type"]
            out.append("[%d] %s%s" % (n["index"], label, " (query)" if n["flags"] & 1 else ""))
            for kind, props in n["properties"].items():
                for p in props:
                    out.append("      prop %s %s = %r" % (kind, p["name"], p.get("value", p.get("class"))))
            for kind, ins in n["inputs"].items():
                for i in ins:
                    src = i["source"]
                    if src["node"] >= 0:
                        how = "<- node %d output %d" % (src["node"], src["output"])
                    elif src["node"] <= -100:
                        how = "<- multi %d..+%d" % (-100 - src["node"], src["output"])
                    elif src["flags"] & 0x80000000:        # bit 31: read from the blackboard; low bits = index within the type
                        how = "<- blackboard %s" % self.bb_name(kind, src["flags"] & 0xFFFF)
                        if kind != "pointer":
                            how += " (default %r)" % (i["default"],)
                    else:
                        how = "= %r" % (i["default"],)
                    out.append("      in  %s %s %s" % (kind, i["name"], how))
            for kind, outs in n["outputs"].items():
                out.append("      out %s %s" % (kind, ", ".join(o["name"] for o in outs)))
            for kind, plugs in n["plugs"].items():
                for p in plugs:
                    tgt = p["node"]
                    extra = ""
                    if kind == "transition" and 0 <= p["word1"] < len(self.transitions):
                        tr = self.transitions[p["word1"]]
                        extra = " (transition %d%s)" % (tr["type"], " -> " + tr["command"] if "command" in tr else "")
                    elif kind in ("generic", "child", "string", "int") and p["word1"] in self.pool:
                        extra = " %r" % self.pool[p["word1"]]
                    out.append("      %s -> node %s%s" % (kind, tgt if tgt != NULL_INDEX else "none", extra))
        return "\n".join(out)

    def _read_node_params(self):
        """Each node's own properties, inputs, outputs and plugs (indices into the shared lists above)."""
        d = self.data
        for n in self.nodes:
            o = n["param_offset"]
            props = [struct.unpack_from("<II", d, o + 8 * t) for t in range(6)]
            io = [struct.unpack_from("<4I", d, o + 0x30 + 16 * t) for t in range(6)]
            plugs_info = [struct.unpack_from("<BB", d, o + 0x90 + 2 * t) for t in range(10)]
            n["properties"] = {PARAM_TYPES[t]: self.properties[PARAM_TYPES[t]][b:b + c] for t, (b, c) in enumerate(props) if c}
            n["inputs"] = {PARAM_TYPES[t]: self.inputs[PARAM_TYPES[t]][v[0]:v[0] + v[1]] for t, v in enumerate(io) if v[1]}
            n["outputs"] = {PARAM_TYPES[t]: self.outputs[PARAM_TYPES[t]][v[2]:v[2] + v[3]] for t, v in enumerate(io) if v[3]}
            n["_index_ranges"] = {"properties": props, "io": io}
            plugs = {}
            for t, (count, base) in enumerate(plugs_info):
                if not count:
                    continue
                lst = []
                for k in range(count):
                    po = _u32(d, o + 0xA4 + 4 * (base + k))
                    lst.append({"offset": po, "node": struct.unpack_from("<i", d, po)[0], "word1": _u32(d, po + 4)})
                plugs[PLUG_TYPES[t]] = lst
            n["plugs"] = plugs
            n["_plug_info"] = plugs_info
