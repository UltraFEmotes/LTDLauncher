"""A Mii's look: 152 bytes, the same in Mii.sav and in the game's memory. Offsets and limits are the editor's own table (game 1.0.0).

What goes past the limits (eyes further up, a colour of your own, one eye in another colour) is not in the look: the example mod
free-mii-parts keeps it in free-mii-parts.txt in the island's folder, one line for each list:

    5d1c03fe eyes.height=-5 eyes.left.colour=#FF0000

The look holds the number in front of the line in its inner name, FM5d1c03fe, which the game shows nowhere ("no name" else). Numbers
are steps more than the look has, colours are #RRGGBB. The number is made from the words of the line, here as in the mod."""
import re
from pathlib import Path

SIZE = 152
INNER_NAME = 16                                # 10 letters and the end
EXTRAS_FILE = "free-mii-parts.txt"
MOST = 60                                      # steps past a limit

# the parts, in the game's order: name in the extras file, start of the field names, and for each property (offset, bytes, lowest, highest)
T, C, S, ST, R, X, Y, C2 = "type", "colour", "size", "stretch", "rotation", "spacing", "height", "colour2"
PARTS = [
    ("face", "face", "Faceline", {T: (44, 1, 0, 11), C: (45, 1, 0, 113)}),
    ("hair", "hair", "HairAll", {T: (68, 2, 0, 131), C: (70, 1, 0, 99), C2: (71, 1, 0, 99)}),
    ("eyes", "eye", "Eye", {T: (78, 1, 0, 59), C: (79, 1, 0, 99), S: (80, 1, 0, 7), ST: (81, 1, 0, 6), R: (82, 1, 0, 7), X: (83, 1, 0, 12), Y: (84, 1, 0, 18), C2: (85, 1, 0, 99)}),
    ("eyebrows", "eyebrow", "Eyebrow", {T: (116, 1, 0, 23), C: (117, 1, 0, 99), S: (118, 1, 0, 8), ST: (119, 1, 0, 6), R: (120, 1, 0, 11), X: (121, 1, 0, 14), Y: (122, 1, 3, 18)}),
    ("nose", "nose", "Nose", {T: (123, 1, 0, 17), S: (124, 1, 0, 8), Y: (125, 1, 0, 18)}),
    ("mouth", "mouth", "Mouth", {T: (126, 1, 0, 35), C: (127, 1, 0, 99), S: (128, 1, 0, 8), ST: (129, 1, 0, 6), R: (130, 1, 0, 31), Y: (131, 1, 0, 18)}),
    ("beard", "beard", "Beard", {T: (132, 1, 0, 5), C: (133, 1, 0, 99)}),
    ("moustache", "moustache", "Mustache", {T: (136, 1, 0, 5), C: (137, 1, 0, 99), S: (138, 1, 0, 8), ST: (139, 1, 0, 4), Y: (140, 1, 0, 16)}),
    ("glasses", "glasses", "Glass", {T: (141, 1, 0, 19), C: (142, 1, 0, 99), S: (143, 1, 0, 7), ST: (144, 1, 0, 6), Y: (145, 1, 0, 20), C2: (147, 1, 0, 99)}),
    ("mole", "mole", None, {S: (148, 1, 0, 8), X: (149, 1, 0, 16), Y: (150, 1, 0, 30)}),
    ("ears", "ear", "Ear", {T: (75, 1, 0, 255), S: (76, 1, 0, 4), Y: (77, 1, 0, 7)}),
    ("front_hair", "front_hair", None, {T: (72, 1, 0, 255)}),
    ("back_hair", "back_hair", None, {T: (73, 1, 0, 255)}),
    ("highlight", "highlight", None, {T: (86, 1, 0, 255), S: (87, 1, 0, 14), ST: (88, 1, 0, 6), R: (89, 1, 0, 31), X: (90, 1, 0, 32), Y: (91, 1, 0, 32)}),
    ("upper_lashes", "eyelash", "EyelashUpper", {T: (92, 1, 0, 255), S: (93, 1, 0, 14), ST: (94, 1, 0, 6), R: (95, 1, 0, 31), X: (96, 1, 0, 31), Y: (97, 1, 0, 31)}),
    ("lower_lashes", "lower_eyelash", None, {T: (98, 1, 0, 255), S: (99, 1, 0, 14), ST: (100, 1, 0, 6), R: (101, 1, 0, 31), X: (102, 1, 0, 31), Y: (103, 1, 0, 31)}),
    ("upper_lids", "upper_lid", None, {T: (104, 1, 0, 255), S: (105, 1, 0, 14), ST: (106, 1, 0, 6), R: (107, 1, 0, 31), X: (108, 1, 0, 31), Y: (109, 1, 0, 36)}),
    ("lower_lids", "lower_lid", None, {T: (110, 1, 0, 255), S: (111, 1, 0, 14), ST: (112, 1, 0, 6), R: (113, 1, 0, 31), X: (114, 1, 0, 31), Y: (115, 1, 0, 36)}),
    ("makeup_lower", "makeup_lower", None, {T: (56, 1, 0, 255), C: (57, 1, 0, 99), S: (58, 1, 0, 7), ST: (59, 1, 0, 6), X: (60, 1, 0, 18), Y: (61, 1, 0, 31)}),
    ("makeup_upper", "makeup_upper", None, {T: (62, 1, 0, 255), C: (63, 1, 0, 99), S: (64, 1, 0, 7), ST: (65, 1, 0, 6), X: (66, 1, 0, 18), Y: (67, 1, 0, 31)}),
    ("short_beard", "short_beard", None, {T: (134, 1, 0, 255), C: (135, 1, 0, 99)}),
    ("wrinkles_lower", "wrinkles_lower", None, {T: (46, 1, 0, 255), S: (47, 1, 0, 7), ST: (48, 1, 0, 6), X: (49, 1, 0, 18), Y: (50, 1, 0, 31)}),
    ("wrinkles_upper", "wrinkles_upper", None, {T: (51, 1, 0, 255), S: (52, 1, 0, 7), ST: (53, 1, 0, 6), X: (54, 1, 0, 18), Y: (55, 1, 0, 31)}),
]
PROPS = {T: 0, C: 1, S: 2, ST: 3, R: 4, X: 5, Y: 6, C2: 9}      # the game's numbers for them
COLOURS = (C, C2)
SIDES = {"": 0, "left": 1, "right": 2}                          # as you look at the Mii
WITH_SIDES = {"eyes", "eyebrows", "ears", "highlight", "upper_lashes", "lower_lashes", "upper_lids", "lower_lids"}
MOVABLE = WITH_SIDES | {"nose", "mouth", "moustache", "glasses", "mole", "ears"}
SPECIAL_NAMES = {("face", C): "skin_colour", ("upper_lashes", T): "eyelashes", ("eyes", T): "eyes", ("eyebrows", T): "eyebrows", ("ears", T): "ears",
                 ("lower_lashes", T): "lower_eyelashes", ("upper_lids", T): "upper_lids", ("lower_lids", T): "lower_lids", ("eyes", C2): "eyeline_colour",
                 ("hair", C2): "hair_colour2", ("glasses", C2): "lens_colour"}


def _fields():
    out = {}
    for name, prefix, category, props in PARTS:
        for prop, (at, size, low, high) in props.items():
            key = SPECIAL_NAMES.get((name, prop)) or (prefix if prop == T else "%s_%s" % (prefix, prop))
            out[key] = {"part": name, "prop": prop, "offset": at, "size": size, "min": low, "max": high, "category": category if prop == T else None,
                        "kind": "type" if prop == T else "colour" if prop in COLOURS else "slider"}
    return out


FIELDS = _fields()
MOLE = (43, 0x80)

# The 100 colours of Miis (nn::mii CommonColor 0 to 99), as they are on the screen
COMMON = [int(x, 16) for x in (
    "2D2828 402010 5C180A 7C3A14 787880 4E3E10 885818 D0A04A 000000 6C7070 663C2C 605E30 4654A8 387058 603810 A81008 203068 A86000 787068 D85208 "
    "F00C08 F54848 F09A74 8C5040 842626 FF7366 FFA6A6 FFC0BA 732E3B 991F3D 8A173E B53E42 C71E56 B05381 C7546E FA7597 FCACC9 FFC9D8 311C40 37283D "
    "4C184D 6F42B3 855CB8 C083CC A893C9 C5ACE6 EEBEFA D2C5ED 191F40 123F66 2A82D4 57B4F2 7AC5DE 89A6FA 84BDFA A1E3FF 0B2E36 013D3B 0D4F59 236663 "
    "307E8C 4FAEB0 7AC49E 7FD4C0 87E5B6 0A4A35 437A00 027562 369970 4BAD1A 92BF0A 63C788 9EE042 96DE7E BBF2AA 99932B A69563 CCC039 CCB987 D9CC82 "
    "D5D96F D5E683 D8FA9D 7D4500 E6BB7A FEE24A FADE82 F7EA9C FAF89B A64D1E FF960D D19B69 FFB266 FFC28C E5CFB1 414141 9B9B9B BEBEBE DCD7CD FFFFFF").split()]


def nearest(rgb):
    split = lambda c: (c >> 16, c >> 8 & 255, c & 255)
    r, g, b = split(rgb)
    return min(range(100), key=lambda i: (lambda c: 3 * (r - c[0]) ** 2 + 6 * (g - c[1]) ** 2 + 2 * (b - c[2]) ** 2)(split(COMMON[i])))


# ---------------------------------------------------------------- the extras: a dict {(part, prop, side): value}, names as in PARTS, PROPS, SIDES
def _number(names, i):
    return next(n for n, k in names.items() if k == i)


def ordered(extras):
    part = {name: i for i, (name, *_) in enumerate(PARTS)}
    return sorted(extras.items(), key=lambda kv: (part[kv[0][0]], PROPS[kv[0][1]], SIDES[kv[0][2]]))


def number_of(extras):
    part = {name: i for i, (name, *_) in enumerate(PARTS)}
    h = 2166136261
    for (p, prop, side), value in ordered(extras):
        for word in (part[p] << 16 | PROPS[prop] << 8 | SIDES[side], value & 0xFFFFFFFF):
            for b in word.to_bytes(4, "little"):
                h = (h ^ b) * 16777619 & 0xFFFFFFFF
    return h or 1


def words_of(extras):
    return " ".join("%s%s.%s=%s" % (p, "." + side if side else "", prop, "#%06X" % v if prop in COLOURS else v) for (p, prop, side), v in ordered(extras))


def read_words(text):
    """The extras in a line of words; what is not one of ours is left out (the text can come from somebody else's file)."""
    extras, names = {}, {name for name, *_ in PARTS}
    for w in text.split()[:200]:
        name, _, value = w.partition("=")
        bits = name.split(".")
        side = bits[1] if len(bits) == 3 else ""
        if len(bits) not in (2, 3) or bits[0] not in names or bits[-1] not in PROPS or side not in SIDES or side and bits[0] not in WITH_SIDES:
            continue
        colour = bits[-1] in COLOURS
        if re.fullmatch(r"#?[0-9A-Fa-f]{6}" if colour else r"-?[0-9]{1,2}", value):
            v = int(value.lstrip("#"), 16) if colour else int(value)
            if colour or v and abs(v) <= MOST and bits[0] in MOVABLE:
                extras[bits[0], bits[-1], side] = v
    return extras


def read_lines(path):
    """{number: extras} of a free-mii-parts.txt (none: empty)."""
    out = {}
    if not Path(path).is_file():
        return out
    for line in Path(path).read_text(encoding="ascii", errors="replace").splitlines():
        first, _, words = line.partition(" ")
        if not re.fullmatch(r"[0-9a-f]{8}", first):
            continue
        number, extras = int(first, 16), read_words(words)
        if number and extras:
            out[number] = extras
    return out


def ticket(look):
    m = re.fullmatch(r"FM([0-9a-f]{8})\0", look[INNER_NAME:INNER_NAME + 22].decode("utf-16-le", "replace"))
    return int(m[1], 16) if m else 0


def with_ticket(look, number):
    name = "FM%08x" % number if number else "no name" if ticket(look) else None
    return look if name is None else look[:INNER_NAME] + name.encode("utf-16-le").ljust(22, b"\0") + look[INNER_NAME + 22:]


def add_line(path, extras):
    """Makes sure the file has these extras and returns their number."""
    if not extras:
        return 0
    lines, number = read_lines(path), number_of(extras)
    while number in lines and lines[number] != extras:
        number = number + 1 & 0xFFFFFFFF or 1
    if number not in lines:
        with open(path, "a", encoding="ascii", newline="\n") as f:
            f.write("%08x %s\n" % (number, words_of(extras)))
    return number


# ---------------------------------------------------------------- reading and changing a look
def get(look):
    out = {k: int.from_bytes(look[f["offset"]:f["offset"] + f["size"]], "little") for k, f in FIELDS.items()}
    out["mole"] = 1 if look[MOLE[0]] & MOLE[1] else 0
    return out


def show_extras(extras):
    """The extras in the words of mii set: what the field is with them."""
    key = {(f["part"], f["prop"]): k for k, f in FIELDS.items()}
    out = {}
    for (p, prop, side), v in ordered(extras):
        name = key.get((p, prop)) or "%s_%s" % (next(prefix for n, prefix, *_ in PARTS if n == p), prop)
        out[(side + "_" if side else "") + name] = "#%06X" % v if prop in COLOURS else "%+d" % v
    return out


def change(look, extras, changes, parts=None):
    """changes: {"eye_height": "-5", "left_eye_colour": "#FF0000", ...}. Returns (look, extras). Raises ValueError."""
    look, extras = bytearray(look), dict(extras)
    prefixes = {prefix: name for name, prefix, *_ in PARTS}
    for given, value in changes.items():
        value = str(value).strip()
        if given == "mole":
            look[MOLE[0]] = look[MOLE[0]] | MOLE[1] if int(value) else look[MOLE[0]] & ~MOLE[1] & 0xFF
            continue
        side, key = "", given
        for s in ("left", "right"):
            if given.startswith(s + "_"):
                side, key = s, given[len(s) + 1:]
        f = FIELDS.get(key)
        if f is None:                                         # what the game has no number for: a mouth to the side, turned glasses
            prefix, _, prop = key.rpartition("_")
            if prefixes.get(prefix) not in MOVABLE or prop not in (ST, R, X):
                raise ValueError("No look field %s. Fields: %s, mole. In front of those of the eyes and eyebrows: left_ or right_." % (given, ", ".join(FIELDS)))
            f = {"part": prefixes[prefix], "prop": prop, "kind": "slider", "min": 0, "max": 0, "offset": None}
        part, prop = f["part"], f["prop"]
        if side and part not in WITH_SIDES:
            raise ValueError("%s: %s has no left and right." % (given, part))
        off = value.lower() in ("off", "none")
        if f["kind"] == "colour" and (value.startswith("#") or side or off):
            if off:
                extras.pop((part, prop, side), None)
                continue
            try:
                rgb = int(value[1:], 16) if value.startswith("#") else COMMON[int(value)]
            except (ValueError, IndexError):
                rgb = -1
            if not 0 <= rgb <= 0xFFFFFF or value.startswith("#") and len(value) != 7:
                raise ValueError("%s: a colour is #RRGGBB, or 0 to 99 for one of the game's." % given)
            extras[part, prop, side] = rgb
            if not side:
                look[f["offset"]] = nearest(rgb)               # without the mod: the nearest the game has
                for s in ("left", "right"):
                    extras.pop((part, prop, s), None)
            continue
        if off:
            value = "0"
            if not side and f["offset"] is not None:
                raise ValueError("%s: give a number." % given)
        try:
            v = int(value)
        except ValueError:
            raise ValueError("%s: %r is not a number." % (given, value)) from None
        if side:
            v -= look[f["offset"]] + extras.get((part, prop, ""), 0)
            if off:
                v = 0
        else:
            for s in ("", "left", "right") if f["kind"] == "colour" else ("",):
                extras.pop((part, prop, s), None)
        near = v if side else max(f["min"], min(f["max"], v))
        if side or near != v:
            if part not in MOVABLE or f["kind"] != "slider":
                raise ValueError("%s: %d is not from %d to %d." % (given, v, f["min"], f["max"]))
            more = v if side else v - near
            if abs(more) > MOST:
                raise ValueError("%s: that is more than %d steps past the game's limit." % (given, MOST))
            if more:
                extras[part, prop, side] = more
            else:
                extras.pop((part, prop, side), None)
        if side or f["offset"] is None:
            continue
        if parts is not None and f.get("category") in parts and v not in parts[f["category"]]:
            raise ValueError("%s: the game has no %s part %d (it has %s)." % (given, f["category"], v, ", ".join(map(str, sorted(parts[f["category"]])))))
        look[f["offset"]:f["offset"] + f["size"]] = near.to_bytes(f["size"], "little")
    return bytes(look), extras
