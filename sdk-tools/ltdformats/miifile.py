"""Miis as files, and the values of a save people edit (LTDLauncher's Miis page and Save editor; ltdkit mii / save).

A shared Mii is what the game's own profile page holds: its look, names, voice, personality, birthday, gender, and whom it
can fall for. Its home, friends, level and memories belong to the island: they stay with the resident it replaces.

Two kinds of file:
  .ltdmii  LTDSDK's own (JSON). Version 1 held every per-Mii value of the save; version 2 adds whom it can fall for and face paint.
  .ltd     ShareMii's, by Star-F0rce (https://github.com/Star-F0rce/ShareMii, GPL-3.0), also used by TomodachiShare.
           The layout and the way a resident is replaced follow ShareMii, read from the port's launcher/mii_ltd.h.
A file comes from somebody else: every size and value is checked before anything is put into a save.
"""
import base64
import json
import re
import secrets
import struct
from pathlib import Path

from . import gamedata

SLOTS = gamedata.SLOTS
H = gamedata.name_hash
MAX_FILE = 12_000_000
APPEARANCE = 0x881CA27A                                       # 152 bytes: id (16), an inner name, the face and body
NAME, CALL = H("Mii.Name.Name"), H("Mii.Name.HowToCallName")  # 64 / 128 bytes, UTF-16
LOVE, LEVEL, PAINT_INDEX = 0xDFC82223, 0x9999B7D9, 0x5E32ADF4
PERSONAL = tuple(H("Mii.CharacterParam." + n) for n in ("Sociability", "Audaciousness", "Activeness", "Commonsense", "Gaiety")) \
    + tuple(H("Mii.Voice." + n) for n in ("Formant", "Speed", "Intonation", "Pitch", "Tension", "PresetType")) \
    + (0x236E2D73, 0xF3C3DE59, 0x660C5247) + (0x5D7D3F45, 0xAB8AE08B, 0x2545E583, 0x6CF484F4)   # gender, pronoun, clothes; year, day, age, month
PAINT = tuple(H("UGC.FacePaint." + n) for n in ("Price", "TextureSourceType", "State")) + (0xFFC750B6, 0xA56E42EC)   # Player.sav, 71 entries
PAINT_ON = (0x000001F4, 0x56934941, 0x1D7FADF4, 0x00008000, None)      # (the last one is the number | 0x80000)
PAINT_OFF = (0, 0xB6EEDE09, 0xAFFF8AA5, 0, 0)
ZSTD = b"\x28\xb5\x2f\xfd"


def text_of(raw):
    return raw.decode("utf-16-le", "replace").split("\0")[0]


def to_raw(text, size):
    b = text.encode("utf-16-le")
    if len(b) > size - 2:
        raise ValueError("That text is too long.")
    return b + bytes(size - len(b))


class Mii:
    """One Mii out of a file or a save. details is None for a look-only file (ShareMii version 1)."""
    def __init__(self, look, names=None, calls=None, details=None, love=None, paint=None):
        self.look, self.names, self.calls, self.details, self.love, self.paint = look, names, calls, details, love, paint
        self.free_parts = ""                                  # what goes beyond the editor's limits (miilook.py); only .ltdmii has it

    @property
    def name(self):
        return text_of(self.names) if self.names else ""

    # ------------------------------------------------------------ out of a save
    @classmethod
    def from_save(cls, mii, ugc, slot):
        index = struct.unpack("<i", mii.get_slot(PAINT_INDEX, slot))[0]
        paint = None
        if 0 <= index < SLOTS:
            files = [Path(ugc) / ("UgcFacePaint%03d%s" % (index, end)) for end in (".canvas.zs", ".ugctex.zs")]
            if all(f.is_file() for f in files):
                paint = tuple(f.read_bytes() for f in files)
        return cls(mii.get_slot(APPEARANCE, slot), mii.get_slot(NAME, slot), mii.get_slot(CALL, slot),
                   [mii.get_slot(h, slot) for h in PERSONAL], [mii.get_slot(LOVE, slot * 3 + k) for k in range(3)], paint)

    # ------------------------------------------------------------ files
    def ltd(self):
        paint = self.paint is not None
        out = bytes([3, paint, paint, 0]) + struct.pack("<I", 152) + self.look + b"".join(self.details) + self.names + self.calls + bytes(self.love)
        return out + (b"\xA3" * 4 + self.paint[0] + b"\xA4" * 4 + self.paint[1] if paint else b"")

    def ltdmii(self, record):
        out = {"format": "ltdsdk-mii", "version": 2, "game": "1.0.0", "name": self.name,
               "fields": {"%08x" % h: (v if isinstance(v, int) else v.hex()) for h, v in record.items()}, "love": self.love}
        if self.free_parts:
            out["free_parts"] = self.free_parts
        if self.paint:
            out["face_paint"] = [base64.b64encode(p).decode() for p in self.paint]
        return (json.dumps(out, indent=1, ensure_ascii=False) + "\n").encode("utf-8")

    @classmethod
    def read(cls, path):
        path = Path(path)
        if path.stat().st_size > MAX_FILE:
            raise ValueError("That file is too large to be a Mii.")
        data = path.read_bytes()
        m = cls._ltdmii(data) if data[:1] == b"{" else cls._ltd(data, path)
        m.check()
        return m

    @classmethod
    def _ltdmii(cls, data):
        try:
            d = json.loads(data.decode("utf-8"))
            if d.get("format") != "ltdsdk-mii":
                raise ValueError
            f = {int(k, 16): (v if isinstance(v, int) else bytes.fromhex(v)) for k, v in d["fields"].items()}
            paint = tuple(base64.b64decode(p, validate=True) for p in d["face_paint"]) if d.get("face_paint") else None
            m = cls(f[APPEARANCE], f[NAME], f[CALL], [f[h] for h in PERSONAL], [int(bool(x)) for x in d["love"]] if d.get("love") else None, paint)
            m.free_parts = d["free_parts"] if isinstance(d.get("free_parts"), str) else ""
            return m
        except (ValueError, KeyError, TypeError, AttributeError, UnicodeDecodeError):
            raise ValueError("That is not a Mii file (.ltdmii), or it is damaged.") from None

    @classmethod
    def _ltd(cls, data, path):
        m = bytearray(data)
        if len(m) < 160 or m[0] not in (1, 2, 3):
            raise ValueError("That is not a Mii file (.ltdmii or .ltd).")
        if m[0] < 3:                                          # ShareMii's own conversion of versions 1 and 2
            del m[4]
            if m[0] == 2 and len(m) > 427:
                m.insert(427, 0)
                c, u = m.find(b"\xA3" * 3), m.rfind(b"\xA3" * 3)
                if 0 <= c < u:
                    m.insert(c + 3, 0xA3)
                    m[u + 1:u + 4] = b"\xA4" * 3
                    m.insert(u + 3, 0xA4)
        if len(m) < 160 or (m[0] >= 2 and len(m) < 427):
            raise ValueError("That Mii file is cut short.")
        if struct.unpack_from("<I", m, 4)[0] != 152:
            raise ValueError("That Mii file is damaged.")
        paint = None
        if m[1] == 1 and m[2] == 1:
            c, u = m.find(b"\xA3" * 4), m.rfind(b"\xA4" * 4)
            if c < 0 or u < c + 4:
                raise ValueError("The Mii file's face paint is damaged.")
            paint = (bytes(m[c + 4:u]), bytes(m[u + 4:]))
        else:                                                 # older files keep it beside them
            beside = [path.with_name(path.name + end) for end in (".canvas.zs", ".ugctex.zs")]
            if all(f.is_file() and f.stat().st_size < MAX_FILE for f in beside):
                paint = tuple(f.read_bytes() for f in beside)
        look = bytes(m[8:160])
        if m[0] == 1:
            return cls(look, paint=paint)
        return cls(look, bytes(m[232:296]), bytes(m[296:424]), [bytes(m[160 + 4 * i:164 + 4 * i]) for i in range(18)], [int(b != 0) for b in m[424:427]], paint)

    def check(self):
        sizes = [(self.look, 152)] + ([(self.names, 64), (self.calls, 128)] if self.details else []) + [(x, 4) for x in self.details or []]
        if any(not isinstance(b, bytes) or len(b) != n for b, n in sizes) or (self.love is not None and len(self.love) != 3):
            raise ValueError("That Mii file is damaged.")
        if not any(self.look[:16]):
            raise ValueError("That Mii file holds no Mii.")
        if self.details:
            if not self.name.strip():
                raise ValueError("The Mii in that file has no name.")
            v = [struct.unpack("<i", x)[0] for x in self.details]
            if not (all(0 <= x <= 8 for x in v[:5]) and all(-200 <= x <= 200 for x in v[5:10]) and 0 <= v[14] <= 9999 and 0 <= v[15] <= 31 and 0 <= v[17] <= 12):
                raise ValueError("That Mii file holds values the game does not know.")
        if self.paint and (len(self.paint) != 2 or any(p[:4] != ZSTD for p in self.paint)):
            raise ValueError("The Mii file's face paint is damaged.")


def used_slots(mii):
    return [s for s in range(SLOTS) if any(mii.get_slot(APPEARANCE, s)[:16])]


def new_id():
    """A Mii id as Nintendo makes them: random, with the UUID mark (10xx xxxx) in byte 8. The game calls a save with any
    other id corrupted (why copied Miis were refused until December 2026)."""
    b = bytearray(secrets.token_bytes(16))
    b[8] = b[8] & 0x3F | 0x80
    return bytes(b)


def check_enums(mii, m):
    for h, raw in zip(PERSONAL, m.details or []):
        t, _, e = mii.table[h]
        if t == "EnumArray" and struct.unpack("<I", raw)[0] not in e["Values"]:
            raise ValueError("That Mii file holds values the game does not know.")


def replace(mii, player, slot, m):
    """Puts m over the resident in slot (both saves changed in memory). Returns the face paint files to write: {name: bytes}."""
    if slot not in used_slots(mii):
        raise ValueError("There is no Mii in slot %d." % slot)
    missing = [h for h in (APPEARANCE, NAME, CALL, LOVE, LEVEL, PAINT_INDEX) + PERSONAL if h not in mii.table] + [h for h in PAINT if h not in player.table]
    if missing:
        raise ValueError("This save's layout is not the one Mii files are made for.")
    check_enums(mii, m)
    look = bytearray(m.look)
    others = {mii.get_slot(APPEARANCE, s)[:16] for s in used_slots(mii) if s != slot}
    if look[8] & 0xC0 != 0x80 or bytes(look[:16]) in others:  # the same Mii twice on one island: the copy gets its own id
        look[:16] = new_id()
    files, index = {}, struct.unpack("<i", mii.get_slot(PAINT_INDEX, slot))[0]
    if m.paint:
        look[39] = 1
        if not 0 <= index < SLOTS:
            taken = {struct.unpack("<i", mii.get_slot(PAINT_INDEX, s))[0] for s in range(SLOTS)}
            index = next((i for i in range(SLOTS) if i not in taken), None)
            if index is None:
                raise ValueError("Every face paint place of this island is in use.")
        mii.set_slot(PAINT_INDEX, slot, struct.pack("<i", index))
        for h, v in zip(PAINT, PAINT_ON):
            player.set_slot(h, index, struct.pack("<I", index | 0x80000 if v is None else v))
        files = {"UgcFacePaint%03d%s" % (index, end): p for end, p in zip((".canvas.zs", ".ugctex.zs"), m.paint)}
    elif 0 <= index < SLOTS:                                  # the new Mii has none: the old one's is let go
        mii.set_slot(PAINT_INDEX, slot, struct.pack("<i", -1))
        for h, v in zip(PAINT, PAINT_OFF):
            player.set_slot(h, index, struct.pack("<I", v))
    mii.set_slot(APPEARANCE, slot, bytes(look))
    if m.details:
        for h, raw in zip(PERSONAL, m.details):
            mii.set_slot(h, slot, raw)
        mii.set_slot(NAME, slot, m.names)
        mii.set_slot(CALL, slot, m.calls)
        if m.love and struct.unpack("<i", mii.get_slot(LEVEL, slot))[0] < 2:      # past level 1 a resident keeps whom it can fall for
            for k in range(3):
                mii.set_slot(LOVE, slot * 3 + k, m.love[k])
    return files


# ---------------------------------------------------------------- the save editor's values
# key, label, kind, field, extra. Kinds: int (min, max), text (most letters), enum (names shown for the game's own).
PERSONALITY = "1 to 8, like the five sliders of the game's Mii maker"
SAVE_VALUES = (
    ("money", "Money", "money", "Player.Money", (0, 99999999), "Your wallet."),
    ("island", "Island name", "text", "Player.IslandName", 15, ""),
    ("player", "Your name", "text", "Player.Name", 15, "The name the Miis know you by."),
    ("player_call", "How your name is said", "text", "Player.HowToCallName", 30, "Leave it empty to say it as written."),
    ("hemisphere", "Hemisphere", "enum", "Player.Hemisphere", {"North": "North (summer in July)", "South": "South (summer in January)"}, "Sets the island's seasons."),
)
MII_VALUES = (
    ("name", "Name", "text", NAME, 15, ""),
    ("call", "How the name is said", "text", CALL, 30, "Leave it empty to say it as written."),
    ("gender", "Gender", "enum", 0x236E2D73, {"Male": "Male", "Female": "Female", "Third": "Non-binary"}, ""),
    ("pronoun", "Pronouns", "enum", 0xF3C3DE59, {"He": "He", "She": "She", "They": "They"}, ""),
    ("clothes", "Clothes style", "enum", 0x660C5247, {"Male": "Men's", "Female": "Women's", "Both": "Both"}, ""),
    ("year", "Birth year", "int", 0x5D7D3F45, (1900, 2026), ""),
    ("month", "Birth month", "int", 0x6CF484F4, (1, 12), ""),
    ("day", "Birthday", "int", 0xAB8AE08B, (1, 31), ""),
    ("sociability", "Sociability", "int", PERSONAL[0], (1, 8), PERSONALITY),
    ("audaciousness", "Audaciousness", "int", PERSONAL[1], (1, 8), ""),
    ("activeness", "Activeness", "int", PERSONAL[2], (1, 8), ""),
    ("commonsense", "Common sense", "int", PERSONAL[3], (1, 8), ""),
    ("gaiety", "Gaiety", "int", PERSONAL[4], (1, 8), ""),
    ("speed", "Voice speed", "int", PERSONAL[6], (0, 100), ""),
    ("pitch", "Voice pitch", "int", PERSONAL[8], (0, 100), ""),
    ("depth", "Voice depth", "int", PERSONAL[5], (0, 100), ""),
    ("tension", "Voice tension", "int", PERSONAL[9], (-50, 100), ""),
    ("intonation", "Voice intonation", "int", PERSONAL[7], (0, 5), ""),
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff\ufffe\uffff]")


def _field(spec):
    return H(spec[3]) if isinstance(spec[3], str) else spec[3]


def _raw(save, h, slot):
    t, v, e = save.table[h]
    if slot is not None:
        return save.get_slot(h, slot)
    if t in gamedata.INLINE:
        return struct.pack("<I", v)
    return bytes(save.data[v:v + {"WString32": 64, "WString64": 128}[t]])


def describe(save, specs, slot=None):
    """The editor's rows: [{key, label, kind, value, ...}]; a value this save has no field for is left out."""
    rows = []
    for spec in specs:
        key, label, kind, _, extra, hint = spec
        h = _field(spec)
        if h not in save.table:
            continue
        raw, e = _raw(save, h, slot), save.table[h][2]
        row = {"key": key, "label": label, "kind": kind, "hint": hint}
        if kind == "text":
            row.update(value=text_of(raw), max=extra)
        elif kind == "enum":
            now = dict(zip(e["Values"], e["RawValues"])).get(struct.unpack("<I", raw)[0], "")
            row.update(value=now, choices=[[k, v] for k, v in extra.items()])
        else:
            row.update(value=struct.unpack("<i", raw)[0], min=extra[0], max=extra[1])
        rows.append(row)
    return rows


def change(save, specs, changes, slot=None):
    """Applies {key: text} to a save in memory; returns [(label, old, new)] of what really changed."""
    known, done = {s[0]: s for s in specs}, []
    now = {r["key"]: r for r in describe(save, specs, slot)}
    for key, text in changes.items():
        if key not in now:
            raise ValueError("There is no value named %s here. Values: %s." % (key, ", ".join(now)))
        spec, row = known[key], now[key]
        h, label = _field(spec), spec[1]
        if str(row["value"]) == str(text):
            continue
        if row["kind"] == "text":
            text = str(text).strip()
            if _CONTROL.search(text) or len(text.encode("utf-16-le")) // 2 > row["max"]:
                raise ValueError("%s: up to %d letters." % (label, row["max"]))
            if not text and key in ("name", "island", "player"):
                raise ValueError("%s can't be empty." % label)
            raw = to_raw(text, {"WString32": 64, "WString64": 128}[save.table[h][0].replace("Array", "")])
        elif row["kind"] == "enum":
            e = save.table[h][2]
            if text not in dict(row["choices"]):
                raise ValueError("%s: one of %s." % (label, ", ".join(k for k, _ in row["choices"])))
            raw = struct.pack("<I", e["Values"][e["RawValues"].index(text)])
        else:
            try:
                n = int(str(text).strip())
            except ValueError:
                raise ValueError("%s: a whole number." % label) from None
            if not row["min"] <= n <= row["max"]:
                raise ValueError("%s: %d to %d." % (label, row["min"], row["max"]))
            raw = struct.pack("<i", n)
        if slot is not None:
            save.set_slot(h, slot, raw)
        else:
            save.set_value(h, raw)
        done.append((label, row["value"], text))
    if slot is not None:
        if {"speed", "pitch", "depth", "tension", "intonation"} & {k for k in changes if str(now[k]["value"]) != str(changes[k])}:
            e = save.table[PERSONAL[10]][2]                   # a voice set by hand is no preset any more
            save.set_slot(PERSONAL[10], slot, struct.pack("<I", e["Values"][e["RawValues"].index("Custom")]))
        after ={r["key"]: r["value"] for r in describe(save, specs, slot)}
        if done and {"day", "month"} & set(changes) and after.get("day", 1) > (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[max(1, after.get("month", 1)) - 1]:
            raise ValueError("That month has no day %d." % after["day"])
    return done
