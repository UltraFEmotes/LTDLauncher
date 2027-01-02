"""The game's list of Mii moves (AS/Mii.root.asb): new entries, so that AI trees can play animations a mod added (ltdkit move build).

An entry is a name for the AI trees (their input ASName) and the name of an animation in Model/AnimationProduct.bfres.zs. The list of
commands (sorted by name) and the list of nodes go to the end of the file with the new rows in them; everything else stays as it is.

Everyday moves play only what is in AnimationProduct. "take" puts animations of the game's scenes (Model/AnimationDemo...) there, too, out of
the player's own game: {"take": {"AnimationDemoDM104071": ["SwimBreaststroke*"]}, "moves": {...}}."""
import hashlib
import re
import struct

LIST = "AS/Mii.root.asb"
COMMAND, NODE = 48, 36
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
SOME = re.compile(r"[A-Za-z][A-Za-z0-9_*?]{0,63}")
LIMIT = 200


class MovesError(ValueError):
    pass


def check(spec):
    """{"moves": {"MyMod_Wave": "MyModWave", ...}} -> the moves in it, and what it takes from other files of the game."""
    moves, take = (spec.get(k, {}) if isinstance(spec, dict) else None for k in ("moves", "take"))
    if not isinstance(moves, dict) or not isinstance(take, dict) or not (moves or take) or set(spec) - {"moves", "take", "note"}:
        raise MovesError('a file of moves is {"moves": {"name for the AI trees": "name of the animation", ...}}')
    for name, plays in moves.items():
        if not NAME.fullmatch(name) or not isinstance(plays, str) or not NAME.fullmatch(plays):
            raise MovesError("%r: %r: names have letters, digits and _ (up to 64)" % (name, plays))
    for file, some in take.items():
        if not NAME.fullmatch(file) or not file.startswith("Animation") or not isinstance(some, list) or not some or not all(isinstance(x, str) and SOME.fullmatch(x) for x in some):
            raise MovesError('"take" is {"AnimationDemo...": ["name of an animation, * for any letters", ...]}')
    return moves, take


def count(data):
    return struct.unpack_from("<I", data, 12)[0]


def _parts(data):
    u = lambda f, o: struct.unpack_from("<" + f, data, o)
    if data[:4] != b"ASB " or u("I", 4)[0] != 0x41B:
        raise MovesError("this is not a list of moves LTDSDK knows")
    commands, at_commands, nodes, at_nodes = u("4I", 12)
    pool = u("I", 0x3C)[0]

    def text(at):
        return bytes(data[pool + at:data.index(b"\0", pool + at)]).decode("utf-8")
    rows = [bytes(data[at_commands + COMMAND * i:at_commands + COMMAND * (i + 1)]) for i in range(commands)]
    return rows, bytes(data[at_nodes:at_nodes + NODE * nodes]), pool, text


def names(data):
    rows, _, _, text = _parts(data)
    return [text(struct.unpack_from("<I", r)[0]) for r in rows]


def add(data, moves, owner):
    """The list with the new moves in it. owner: the mod's id, so that two mods' entries never get the same number."""
    d = bytearray(data)
    rows, nodes, pool, text = _parts(d)
    have = [text(struct.unpack_from("<I", r)[0]) for r in rows]
    if have != sorted(have):
        raise MovesError("the game's list of moves is not in the order LTDSDK expects")
    if len(moves) > LIMIT:
        raise MovesError("at most %d moves in one mod" % LIMIT)
    total = len(nodes) // NODE
    last = struct.unpack_from("<9I", nodes, NODE * (total - 1))

    def string(s):
        at = len(d) - pool
        d.extend(s.encode() + b"\0")
        return at

    def even():
        while len(d) % 8:
            d.append(0)
    number = lambda s: hashlib.md5(("%s/%s" % (owner, s)).encode()).digest()
    rows, new, plays = list(zip(have, rows)), [], []
    for name, clip in sorted(moves.items()):
        if name in have:
            raise MovesError("there is a move %s already (in the game, or built into this mod before)" % name)
        rows.append((name, struct.pack("<3If3I", string(name), 0, 0, -1.0, 0, 0, 0) + number("command " + name) + struct.pack("<I", total + len(plays))))
        plays.append((name, string(clip)))
    even()
    for name, clip in plays:
        new.append(struct.pack("<5I", 0x1000003, 0, len(d), last[3], last[4]) + number("node " + name))
        d.extend(struct.pack("<11I", 0, clip, *[0] * 9))
    even()
    struct.pack_into("<2I", d, 12, len(rows), len(d))
    d.extend(b"".join(r for _, r in sorted(rows, key=lambda r: r[0])))
    even()
    struct.pack_into("<2I", d, 20, total + len(new), len(d))
    d.extend(nodes + b"".join(new))
    return bytes(d)


def room(new, old):
    """What the longer list needs in memory beside its bigger file (2 Jan 2027: with its own bytes only, the game closed while it loaded)."""
    more = count(new) - count(old)
    return max(0x4000, 0xA00 * more) if more > 0 else 0
