"""A mod's own settings: settings.json beside its mod.json. LTDLauncher shows them behind the gear on the mod's card, keeps the
player's choices outside the mod's folder (an update of the mod does not lose them) and writes them into ltd-settings.txt for
each visit, one "id=value" per line. ltdmod.h reads them: ltd_setting, ltd_setting_on, ltd_setting_int, ltd_setting_has.

    {"settings": [
      {"id": "weather", "type": "multi", "name": "Weather", "options": ["Rain", "Snow"], "default": ["Snow"]},
      {"id": "amount", "type": "slider", "name": "How much", "min": 1, "max": 10, "default": 5}
    ]}

Every value is a text: on/off (toggle), the option (choice), options with | between them (multi), a whole number (slider),
the text (text), #RRGGBB (color)."""
import json
import re

FILE, VALUES = "settings.json", "ltd-settings.txt"
TYPES = ("toggle", "choice", "multi", "slider", "text", "color")
KEYS = {"id", "type", "name", "hint", "default", "options", "min", "max", "step"}
ID, COLOR = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}"), re.compile(r"#[0-9A-Fa-f]{6}")
MOST = 40
LIMIT = 65536


def line(text):
    return "".join(" " if ord(c) < 32 or ord(c) == 127 else c for c in text).strip()


def clean(s, value):
    """The value as the mod gets it; the setting's default for anything that does not fit."""
    if not isinstance(value, str):
        return s["default"]
    kind = s["type"]
    if kind == "toggle":
        return value if value in ("on", "off") else s["default"]
    if kind == "choice":
        return value if value in s["options"] else s["default"]
    if kind == "multi":
        picked = value.split("|") if value else []
        return "|".join(o for o in s["options"] if o in picked) if all(p in s["options"] for p in picked) else s["default"]
    if kind == "slider":
        if not re.fullmatch(r"-?[0-9]{1,9}", value):
            return s["default"]
        v = min(max(int(value), s["min"]), s["max"]) - s["min"]
        return str(min(s["min"] + (v + s["step"] // 2) // s["step"] * s["step"], s["max"]))
    if kind == "color":
        return value.upper() if COLOR.fullmatch(value) else s["default"]
    return line(value)[:s["max"]]


def is_ours(text):
    """False for a settings.json that only the mod itself reads."""
    try:
        data = json.loads(text)
    except ValueError:
        return True
    return isinstance(data, dict) and "settings" in data


def parse(text):
    """settings.json -> its settings, every field filled in. ValueError says what is wrong."""
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ValueError("%s is not valid JSON: %s" % (FILE, e))
    rows = data.get("settings") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not 0 < len(rows) <= MOST:
        raise ValueError('%s: write {"settings": [ ... ]} with 1 to %d settings.' % (FILE, MOST))
    out, seen = [], set()
    for n, r in enumerate(rows, 1):
        def bad(why):
            raise ValueError("%s, setting %d%s: %s" % (FILE, n, " (%s)" % r["id"] if isinstance(r, dict) and isinstance(r.get("id"), str) else "", why))
        if not isinstance(r, dict):
            bad("it has to be { ... }.")
        if not isinstance(r.get("id"), str) or not ID.fullmatch(r["id"]):
            bad('"id" is letters, digits and _, at most 32, and starts with a letter.')
        if r["id"].lower() in seen:
            bad("this id is there twice.")
        seen.add(r["id"].lower())
        if r.get("type") not in TYPES:
            bad('"type" is one of: ' + ", ".join(TYPES) + ".")
        extra = sorted(set(r) - KEYS)
        if extra:
            bad("unknown: " + ", ".join(extra) + ".")
        s = {"id": r["id"], "type": r["type"], "options": [], "min": 0, "max": 0, "step": 1}
        for key, most in (("name", 60), ("hint", 200)):
            v = r.get(key, r["id"] if key == "name" else "")
            if not isinstance(v, str) or len(v) > most or key == "name" and not line(v):
                bad('"%s" is a text of at most %d characters.' % (key, most))
            s[key] = line(v)
        kind, d = s["type"], r.get("default")
        if kind in ("choice", "multi"):
            o = r.get("options")
            if not isinstance(o, list) or not (2 if kind == "choice" else 1) <= len(o) <= 24 or not all(isinstance(x, str) and 0 < len(x) <= 40 and x == line(x) and "|" not in x for x in o) or len(set(o)) != len(o):
                bad('"options" is a list of %d to 24 different texts (at most 40 characters, no |).' % (2 if kind == "choice" else 1))
            s["options"] = o
        whole = lambda v: isinstance(v, int) and not isinstance(v, bool) and abs(v) < 10 ** 9
        if kind == "slider":
            lo, hi, step = r.get("min", 0), r.get("max", 10), r.get("step", 1)
            if not (whole(lo) and whole(hi) and whole(step)) or lo >= hi or step < 1 or step > hi - lo:
                bad('"min", "max" and "step" are whole numbers, with min below max.')
            s.update(min=lo, max=hi, step=step)
        elif kind == "text":
            most = r.get("max", 60)
            if not whole(most) or not 1 <= most <= 200:
                bad('"max", the longest text, is 1 to 200.')
            s["max"] = most
        if d is None:
            d = {"toggle": False, "choice": s["options"][0] if s["options"] else "", "multi": [], "slider": s["min"], "text": "", "color": "#FFFFFF"}[kind]
        if kind == "toggle" and isinstance(d, bool):
            v = "on" if d else "off"
        elif kind == "multi" and isinstance(d, list) and all(isinstance(x, str) for x in d):
            v = "|".join(x for x in s["options"] if x in d) if set(d) <= set(s["options"]) else None
        elif kind == "slider" and whole(d) and s["min"] <= d <= s["max"]:
            v = str(d)
        elif kind in ("choice", "text", "color") and isinstance(d, str):
            v = d
        else:
            v = None
        s["default"] = "\0"
        if v is None or clean(s, v) != (v.upper() if kind == "color" else v):
            bad('"default" does not fit: %s.' % json.dumps(d, ensure_ascii=False))
        s["default"] = clean(s, v)
        out.append(s)
    return out


def values_text(settings, chosen):
    """ltd-settings.txt: what the player chose (id -> text), the defaults for the rest."""
    chosen = chosen if isinstance(chosen, dict) else {}
    return "".join("%s=%s\n" % (s["id"], clean(s, chosen.get(s["id"]))) for s in settings)