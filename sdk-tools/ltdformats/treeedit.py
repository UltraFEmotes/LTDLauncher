"""AI trees made from the game's own, described in a small JSON file (ltdkit ai build).

    {
      "tree": "DemoMyGame",                       the new tree: AI/DemoMyGame.root.ainb
      "from": "DemoPR000116",                     the game's tree it starts as (the same name as "tree" changes that tree)
      "uses": {"dice": "DemoPR000118"},           other trees whose nodes are copied, each under a short name
      "edit": [ ... ]                             what to do, in this order
    }

A name such as "WalkAround.module" is a module: a piece that trees run. "from" and "tree" are both trees or both modules.
A node is its number in the "from" tree (ltdkit ai tree lists them), or the name an earlier "copy" gave it with "as".

    {"do": "input", "node": 3, "name": "MessageLabel", "value": "MyGame_Start"}
    {"do": "input", "node": "roll", "name": "List", "blackboard": "Mii0List"}
    {"do": "property", "node": 18, "name": "Prop_Key", "value": "CoinResult"}
    {"do": "copy", "node": 17, "as": "pick"}                          with its links
    {"do": "copy", "node": 37, "of": "dice", "as": "roll", "links": false}
    {"do": "unlink", "node": "pick", "kind": "transition"}            removes all its links of a kind
    {"do": "link", "node": 4, "kind": "transition", "n": 0, "to": 18}
    {"do": "choice", "node": 4, "answer": "Choice02", "to": 20}       one more answer that leads to a node
    {"do": "ask", "node": "pick", "query": "roll", "inputs": {"Input": 0}}   inputs that take a query's outputs
    {"do": "branch", "node": "group", "to": "pick", "like": {"of": "dice", "node": 4, "n": 0}, "when": 3}
          one more child of a node, of the same make as a child link of the game (without "of": of the "from" tree as it was);
          "when": the number a selector chooses it by
    {"do": "start", "node": "group", "command": 0}                    the tree (or one of its commands) starts at this node

It holds only names and numbers, never a piece of the game's file."""
import re
import struct

from .ainbtree import PLUG_TYPES, AinbDoc, AinbError

TREE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,47}(\.module)?")
FIELDS = {                                         # do -> (needed, allowed besides)
    "input": ({"node", "name"}, {"value", "blackboard"}),
    "property": ({"node", "name", "value"}, set()),
    "copy": ({"node", "as"}, {"of", "links"}),
    "unlink": ({"node", "kind"}, set()),
    "link": ({"node", "kind", "to"}, {"n"}),
    "choice": ({"node", "answer", "to"}, set()),
    "ask": ({"node", "query", "inputs"}, set()),
    "branch": ({"node", "to", "like"}, {"when"}),
    "start": ({"node"}, {"command"}),
}


def full_name(name):
    """A tree's file name: "Walk" is Walk.root, "Walk.module" one of the pieces that trees run."""
    return name if name.endswith((".root", ".module")) else name + ".root"


def check(spec):
    if not isinstance(spec, dict):
        raise AinbError('a tree file is {"tree": ..., "from": ..., "edit": [...]}')
    for k in ("tree", "from"):
        if not isinstance(spec.get(k), str) or not TREE_NAME.fullmatch(spec[k]):
            raise AinbError('"%s" must be a tree\'s name (letters, digits and _)' % k)
    if spec["tree"].endswith(".module") != spec["from"].endswith(".module"):
        raise AinbError('"tree" and "from" must both be trees or both be modules (NAME.module)')
    uses = spec.get("uses", {})
    if not isinstance(uses, dict) or not all(isinstance(v, str) and TREE_NAME.fullmatch(v) for v in uses.values()):
        raise AinbError('"uses" is {"short name": "tree name", ...}')
    if not isinstance(spec.get("edit", []), list):
        raise AinbError('"edit" is a list')
    unknown = set(spec) - {"tree", "from", "uses", "edit", "note"}
    if unknown:
        raise AinbError("unknown: %s" % ", ".join(sorted(unknown)))


def build(spec, read_tree):
    """The new tree's bytes. read_tree(name) gives the bytes of one of the game's trees."""
    check(spec)
    doc = AinbDoc.parse(read_tree(spec["from"]))
    if spec["tree"] != spec["from"]:
        doc.header[1] = doc.string(full_name(spec["tree"]))      # the file's own name
    others = {k: AinbDoc.parse(read_tree(v)) for k, v in spec.get("uses", {}).items()}
    before = AinbDoc.parse(read_tree(spec["from"]))
    names = {}

    def node(v):
        if isinstance(v, str):
            if v not in names:
                raise AinbError("no node is called %r (yet)" % v)
            return names[v]
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v < len(doc.nodes):
            raise AinbError("no node %r" % (v,))
        return v

    def kind(v):
        if v not in PLUG_TYPES:
            raise AinbError('"kind" is one of: %s' % ", ".join(k for k in PLUG_TYPES if k))
        return v

    for i, e in enumerate(spec.get("edit", []), 1):
        try:
            do = e.get("do") if isinstance(e, dict) else None
            if do not in FIELDS:
                raise AinbError('"do" is one of: %s' % ", ".join(FIELDS))
            needed, extra = FIELDS[do]
            have = set(e) - {"do", "note"}
            if needed - have or have - needed - extra:
                raise AinbError('"%s" takes: %s%s' % (do, ", ".join(sorted(needed)), " (and %s)" % ", ".join(sorted(extra)) if extra else ""))
            if do == "input":
                if ("value" in e) == ("blackboard" in e):
                    raise AinbError('"input" takes either a "value" or a "blackboard"')
                doc.set_input(node(e["node"]), e["name"], e.get("value"), blackboard=e.get("blackboard"))
            elif do == "property":
                doc.set_property(node(e["node"]), e["name"], e["value"])
            elif do == "copy":
                if not isinstance(e["as"], str) or not e["as"] or e["as"] in names:
                    raise AinbError('"as" must be a new name (got %r)' % (e["as"],))
                if "of" in e:
                    if e["of"] not in others:
                        raise AinbError('"of" is one of the names in "uses" (got %r)' % (e["of"],))
                    src, at = others[e["of"]], e["node"]
                    if isinstance(at, bool) or not isinstance(at, int) or not 0 <= at < len(src.nodes):
                        raise AinbError("%s has no node %r" % (e["of"], at))
                else:
                    src, at = doc, node(e["node"])
                names[e["as"]] = doc.clone_node(src, at, keep_plugs=e.get("links", True))
            elif do == "unlink":
                doc.remove_plugs(node(e["node"]), kind(e["kind"]))
            elif do == "link":
                have, n = len(doc.plugs(node(e["node"]), kind(e["kind"]))), e.get("n", 0)
                if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n < have:
                    raise AinbError("node %r has %d %s link(s), no number %r" % (e["node"], have, e["kind"], n))
                doc.set_plug(node(e["node"]), e["kind"], n, target=node(e["to"]))
            elif do == "choice":
                doc.add_plug(node(e["node"]), "transition", struct.pack("<iI", node(e["to"]), doc.add_transition(e["answer"])))
            elif do == "ask":
                takes = e["inputs"]
                if not isinstance(takes, dict) or not takes or not all(isinstance(o, int) for o in takes.values()):
                    raise AinbError('"inputs" is {"input name": output number, ...}')
                first = next((k for k, o in takes.items() if o == 0), None)
                if first is None:
                    raise AinbError("one of the inputs must take output 0")
                doc.use_query(node(e["node"]), node(e["query"]), first, more=[(k, o) for k, o in takes.items() if k != first])
            elif do == "branch":
                like = e["like"]
                if not isinstance(like, dict) or "node" not in like or set(like) - {"of", "node", "n"} or "of" in like and like["of"] not in others:
                    raise AinbError('"like" is {"node": number, "n": which child link} and perhaps "of": a name in "uses"')
                src, at, n = others[like["of"]] if "of" in like else before, like["node"], like.get("n", 0)
                if isinstance(at, bool) or not isinstance(at, int) or not 0 <= at < len(src.nodes):
                    raise AinbError("no node %r to be like" % (at,))
                links = src.plugs(at, "child")
                if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n < len(links):
                    raise AinbError("node %d has %d child link(s), no number %r" % (at, len(links), n))
                raw = bytearray(links[n][1])
                struct.pack_into("<iI", raw, 0, node(e["to"]), doc.string(src.pool_text(struct.unpack_from("<I", raw, 4)[0])))
                if "when" in e:
                    if len(raw) < 16:
                        raise AinbError("a link like that one has no number to choose it by")
                    struct.pack_into("<i", raw, 12, e["when"])
                doc.add_plug(node(e["node"]), "child", raw)
            elif do == "start":
                command = e.get("command", 0)
                if isinstance(command, bool) or not isinstance(command, int) or not 0 <= command < len(doc.commands):
                    raise AinbError("the tree has %d command(s), no number %r" % (len(doc.commands), command))
                doc.set_root(node(e["node"]), command)
        except (AinbError, TypeError, AttributeError, struct.error, ValueError) as err:
            raise AinbError("edit %d %s: %s" % (i, e if isinstance(e, dict) else repr(e), err)) from None
    return doc.build()
