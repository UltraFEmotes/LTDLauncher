"""Miis with a certain little quirk say a line now and then while they walk (ltdkit quirk clone --say).

Each such quirk has a module of its own, AI/Say_<quirk>.module.ainb: does this Mii have the quirk? Then say one of its lines
soon after setting off, and another one every now and then for as long as the walk lasts. The game's two modules for walking
somewhere run it beside the walk itself, in the way the game's own "passes gas" quirk is run beside what a Mii does, so it
never holds anybody up. Several quirks (and several mods) stand side by side in the same trees: hang() puts all of them in."""
import struct

from .ainbtree import START, AinbDoc
from .gamedata import murmur3_32

PREFIX = "Say_"
WALKS = ("WalkToPositionAction.module", "WalkToActorAction.module")         # every walk of a Mii on its own; scenes and groups have others
WALKERS = ("WalkToPositionExecutor.module", "WalkToActorExecutor.module")
QUIRK_TREE, TALK_TREE, CALL_TREE = "HabitBreakGasCyclicEmitDecorator.module", "TalkInSleep.module", "WalkSingle.root"


def _find(doc, name, kind=None):
    return next(i for i in range(len(doc.nodes)) if doc.node_name(i) == name and (kind is None or doc.nodes[i][0] == kind))


def _children(doc, i):
    return [struct.unpack_from("<i", raw, 0)[0] for _, raw in doc.plugs(i, "child")]


def module_name(quirk):
    return PREFIX + quirk + ".module"


def say_module(tree, quirk, table, label, every):
    """The module's bytes. tree(name): the bytes of one of the game's trees; table, label: where its lines are; every: (least, most) seconds."""
    doc, gas = AinbDoc.parse(tree(TALK_TREE)), AinbDoc.parse(tree(QUIRK_TREE))
    doc.header[1] = doc.string(module_name(quirk))
    talk, wait = _find(doc, "TalkMessageLabelAction"), _find(doc, "RandomWaitSecAction.module")
    loop = next(i for i in range(len(doc.nodes)) if wait in _children(doc, i))
    line = next(i for i in range(len(doc.nodes)) if talk in _children(doc, i))
    soon, start = doc.clone_node(doc, wait), doc.clone_node(doc, line)                   # first a short wait, then the loop: line, wait, line ...
    for node, seconds in ((soon, (0.5, min(3.0, max(0.5, every[0])))), (wait, every)):
        for name, sec in zip(("In_MinSec", "In_MaxSec"), seconds):
            doc.set_input(node, name, value=float(sec))
    doc.set_input(_children(doc, line)[0], "Sec", value=0.1)
    doc.set_plug(loop, "child", 0, target=line)
    doc.set_plug(loop, "child", 1, target=wait)
    two = [bytearray(raw) for _, raw in doc.plugs(start, "child")[:2]]
    doc.remove_plugs(start, "child")
    for raw, to in zip(two, (soon, loop)):
        struct.pack_into("<i", raw, 0, to)
        doc.add_plug(start, "child", raw)
    doc.set_property(talk, "Prop_Mstxt", table)
    doc.set_input(talk, "MessageLabel", value=label)
    always, has, me, nothing = (doc.clone_node(gas, _find(gas, n)) for n in ("SuccessSelector", "IsMiiHabitAffectedSelector", "MyselfActorQuery", "NullAction"))
    doc.remove_plugs(me, "generic")
    doc.remove_plugs(has, "generic")
    doc.set_input(has, "HabitName", value=quirk)
    doc.use_query(has, me, "ActorHandle")
    doc.set_plug(always, "child", 0, target=has)
    doc.set_plug(has, "child", 0, target=start)
    doc.set_plug(has, "child", 1, target=nothing)
    doc.set_root(always)
    return doc.build()


def talkers(data):
    """The say modules a tree runs."""
    doc = AinbDoc.parse(data)
    return sorted({n for n in map(doc.node_name, range(len(doc.nodes))) if n.startswith(PREFIX)})


def hang(tree, data, modules):
    """A walking tree (its bytes) with these say modules beside every walk in it."""
    modules = sorted(set(modules) - set(talkers(data)))
    if not modules:
        return data
    doc, gas = AinbDoc.parse(data), AinbDoc.parse(tree(QUIRK_TREE))
    both = next(i for i in range(len(gas.nodes)) if gas.nodes[i][0] == 3)                # "do both, until the first one is done"

    def call(name):
        calls = AinbDoc.parse(tree(CALL_TREE))
        i = _find(calls, "WalkAroundIntermission.module")
        struct.pack_into("<II", calls.nodes[i], 8, calls.string(name), murmur3_32(name.encode()))
        return doc.clone_node(calls, i)

    count = len(doc.nodes)
    beside = [i for i in range(count) if any(doc.node_name(c).startswith(PREFIX) for c in _children(doc, i))]
    if not beside:
        for walk in [i for i in range(count) if doc.node_name(i) in WALKERS]:
            par = doc.clone_node(gas, both)
            doc.nodes[par][6] &= ~START
            for i in range(count):
                for n, c in enumerate(_children(doc, i)):
                    if c == walk:
                        doc.set_plug(i, "child", n, target=par)
            for c, command in enumerate(doc.commands):
                if struct.unpack_from("<H", command, 20)[0] == walk:
                    doc.set_root(par, c)
            doc.set_plug(par, "child", 0, target=walk)
            doc.set_plug(par, "child", 1, target=call(modules[0]))
            beside.append(par)
        modules = modules[1:]
    for name in modules:
        for par in beside:
            raw = bytearray(doc.plugs(par, "child")[1][1])
            struct.pack_into("<i", raw, 0, call(name))
            doc.add_plug(par, "child", raw)
    return doc.build()
