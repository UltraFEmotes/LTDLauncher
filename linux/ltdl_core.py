"""LTDLauncher for Linux and macOS: the part without a window (mods, profiles, settings, starting the game).

The same rules as the Windows launcher (launcher/ProjectMods.cs, Profiles.cs, GameSettings.cs, SizeTable.cs): the mods live in
mod-kit/<folder>/ with a mod.json, the islands in native-test/profiles/<name>/save, and a visit with mods plays a combined
copy of the ticked mods, after a backup of the island. Needs the project's Python (native-test/upstream/deps/venv).
"""
import contextlib
import ctypes.util
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile

ROOT = Path(__file__).resolve().parent.parent
UPSTREAM = ROOT / "native-test" / "upstream"
MAC = sys.platform == "darwin"
SYSTEM = "macOS" if MAC else "Linux"
MACHINE = "Mac" if MAC else "PC"              # the word in texts
INSTALL = "bash mac/install.sh" if MAC else "linux/install.sh"
LIBRARY = ".dylib" if MAC else ".so"
BUILD = UPSTREAM / ("build-macos" if MAC else "build-linux")
WORK = BUILD / "work"
VENV_PYTHON = UPSTREAM / "deps" / "venv" / "bin" / "python"
LTDKIT = ROOT / "sdk-tools" / "ltdkit.py"
MODS = ROOT / "mod-kit"
PROFILES = ROOT / "native-test" / "profiles"
DATA = ROOT / ("mac" if MAC else "linux") / "local-data"
GAME_VERSION = "1.0.0"
VERSION = "0.3.4"
SAVE_FILES = ("Map.sav", "Mii.sav", "Player.sav")
KEEP_BACKUPS = 5
KEEP_LOGS = 20
TABLE = "System/Resource/ResourceSizeTable.Product.100.Nin_NX_NVN.rsizetable.zs"
BYTE_LIMIT = 512 * 1024 * 1024

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
MOD_VERSION = re.compile(r"\d+(?:\.\d+){1,3}(?:[-+][A-Za-z0-9.-]{1,24})?\Z")
UNLOCK = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,47}\Z")
PROFILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.\-]{0,31}\Z")

# The renderer fixes of renderer/changed, as the Windows launcher turns them on.
FIXES = {"LTD_VK_PIPE_RESCUE": "1", "LTD_VK_BC3_SUBST": "1", "LTD_VK_MEM_SPILL": "1", "LTD_VK_XFER_SYNC": "1", "LTD_VK_KEEPDEAD": "1"}


class Problem(Exception):
    """Something to tell the player, in plain words."""


# ---------------------------------------------------------------- the built game
def state():
    f = BUILD / "state.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except (OSError, ValueError):
        return {}


def mac_library(name, version):
    """macOS: one of the libraries mac/install.sh put beside Python, or Homebrew's."""
    own = Path(sys.prefix) / "lib" / ("lib%s.%d.dylib" % (name, version))
    return str(own) if own.is_file() else ctypes.util.find_library(name)


def missing_parts():
    """What of the built game is not there (empty: ready to play)."""
    s = state()
    gone = [n for n in ("tomodachi_native", "tomodachi_game" + LIBRARY, "ssbu_glslang" + LIBRARY) if not (WORK / n).is_file()]
    if not (BUILD / "binaries" / s.get("game_version", GAME_VERSION) / "main.elf").is_file():
        gone.append("main.elf")
    romfs = s.get("dump", {}).get("romfs")
    if not romfs or not Path(romfs).is_dir():
        gone.append("the unpacked game files")
    return gone


def romfs():
    r = state().get("dump", {}).get("romfs")
    if not r or not Path(r).is_dir():
        raise Problem("The unpacked game files are missing. Run %s again." % INSTALL)
    return Path(r)


def open_with_system(path):
    """A folder or file in the system's own program for it."""
    subprocess.Popen(["open" if MAC else "xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def memory_limit():
    """macOS: how much the game may take, in MB. Graphics memory cannot be swapped out: a game that takes all of it freezes the whole Mac."""
    return (os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") >> 20) - 3072


# ---------------------------------------------------------------- mods
class Mod:
    def __init__(self, folder, manifest):
        self.folder, self.m = folder, manifest
        self.id, self.name, self.version = manifest["id"], manifest["name"], manifest["version"]
        self.kind = manifest["kind"]
        self.has_code = self.kind in ("native", "mixed")
        self.has_assets = self.kind in ("romfs", "mixed")
        self.description = manifest.get("description") if isinstance(manifest.get("description"), str) else ""
        self.author = manifest.get("author") if isinstance(manifest.get("author"), str) else ""
        self.unlocks = manifest.get("unlocks") or []
        self.clothes = manifest.get("clothes") or []
        self.parts = manifest.get("parts") or []

    @property
    def plugin(self):
        return self.folder / "plugin.so"

    @property
    def needs_build(self):
        """A code mod with its source here but no Linux plugin yet, or a source newer than the plugin."""
        src = list((self.folder / "code" / "src").glob("*.c")) + list((self.folder / "code" / "src").glob("*.cpp"))
        if not self.has_code or not src:
            return False
        return not self.plugin.is_file() or self.plugin.stat().st_mtime < max(f.stat().st_mtime for f in src)


def valid_part(name):
    return bool(name.strip()) and name not in (".", "..") and "/" not in name and "\\" not in name and not any(ord(c) < 32 for c in name)


def read_mod(folder):
    f = folder / "mod.json"
    if folder.is_symlink() or f.is_symlink():
        raise Problem("Linked mod folders are not supported.")
    if f.stat().st_size > 16384:
        raise Problem("mod.json is too large.")
    try:
        m = json.loads(f.read_text(encoding="utf-8-sig"))
    except ValueError:
        raise Problem("mod.json is not valid JSON.")
    ok = (isinstance(m, dict) and isinstance(m.get("id"), str) and ID.match(m["id"])
          and isinstance(m.get("name"), str) and 0 < len(m["name"].strip()) and len(m["name"]) <= 70 and not any(ord(c) < 32 for c in m["name"])
          and isinstance(m.get("version"), str) and MOD_VERSION.match(m["version"])
          and m.get("kind") in ("native", "romfs", "mixed")
          and m.get("entryPoint") == ("romfs" if m.get("kind") == "romfs" else "plugin.dll"))
    if not ok:
        raise Problem("Unsupported launcher mod manifest.")
    if m.get("gameVersion") != GAME_VERSION:
        raise Problem("Made for game %s; this launcher plays %s." % (str(m.get("gameVersion"))[:10], GAME_VERSION))
    u = m.get("unlocks") or []
    if (not isinstance(u, list) or len(u) > 64 or any(not isinstance(x, dict) or not UNLOCK.match(str(x.get("key", ""))) or not UNLOCK.match(str(x.get("like", ""))) for x in u)
            or len({x["key"].lower() for x in u}) != len(u)):
        raise Problem("mod.json \"unlocks\" is not valid.")
    c = m.get("clothes") or []
    if (not isinstance(c, list) or len(c) > 122 or any(not isinstance(x, dict) or not UNLOCK.match(str(x.get("key", ""))) or type(x.get("index")) is not int for x in c)
            or len({x["index"] for x in c}) != len(c)):
        raise Problem("mod.json \"clothes\" is not valid.")
    p = m.get("parts") or []
    if (not isinstance(p, list) or len(p) > 256 or any(not isinstance(x, dict) or not UNLOCK.match(str(x.get("key", ""))) or not UNLOCK.match(str(x.get("type", ""))) or type(x.get("index")) is not int for x in p)
            or len({(x["type"], x["index"]) for x in p}) != len(p)):
        raise Problem("mod.json \"parts\" is not valid.")
    mod = Mod(folder, m)
    if mod.has_assets and not (folder / "romfs").is_dir():
        raise Problem("Its romfs folder is missing.")
    if mod.has_code and not mod.plugin.is_file() and not mod.needs_build:
        raise Problem("This code mod only holds a Windows plugin.dll. Ask its author for the .ltdlmod with the source code.")
    return mod


def scan_mods():
    """-> (mods sorted by name, [(folder name, what is wrong)])"""
    good, bad = [], []
    for folder in sorted(MODS.iterdir()) if MODS.is_dir() else []:
        if not (folder / "mod.json").is_file():
            continue
        try:
            good.append(read_mod(folder))
        except (Problem, OSError) as e:
            bad.append((folder.name[:90], str(e) if isinstance(e, Problem) else "Could not read this mod."))
    count = {}
    for m in good:
        count[m.id.lower()] = count.get(m.id.lower(), 0) + 1
    bad += [(m.folder.name[:90], "Two or more mods use this id.") for m in good if count[m.id.lower()] > 1]
    return sorted((m for m in good if count[m.id.lower()] == 1), key=lambda m: m.name.lower()), bad


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_text(path, text):
    """Whole or not at all: the game or the launcher never reads half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def ticked():
    ids = read_json(DATA / "project-mods.json", [])
    return [i for i in ids if isinstance(i, str) and ID.match(i)][:32] if isinstance(ids, list) else []


def set_ticked(ids):
    ids = sorted(set(ids), key=str.lower)
    if len(ids) > 32:
        raise Problem("Tick up to 32 mods.")
    write_text(DATA / "project-mods.json", json.dumps(ids, indent=2))


# ---- which mods an island was visited with (visited-with.json in its folder, the same file on Windows), to ask before a visit
# without one of them: the game takes a mod's buildings and objects off the island for good when it saves without the mod
# (seen in the game), and gives Miis normal parts for a mod's; clothes stay in the save and only don't show
def visited_with(profile):
    """-> [{"id", "name", "places", "clothes", "parts"}]; the last three: what the mod puts on the island."""
    f = PROFILES / profile / "visited-with.json"
    m = read_json(f, {}) if f.is_file() and f.stat().st_size <= 65536 else {}
    mods = m.get("mods") if isinstance(m, dict) else None
    return [{"id": x["id"], "name": x["name"], "places": x.get("places") is True, "clothes": x.get("clothes") is True, "parts": x.get("parts") is True} for x in (mods if isinstance(mods, list) else [])
            if isinstance(x, dict) and isinstance(x.get("id"), str) and ID.match(x["id"]) and isinstance(x.get("name"), str)
            and 0 < len(x["name"]) <= 70 and not any(ord(c) < 32 for c in x["name"])][:64]


def key_hash(key):
    """The number the game's save uses for a key: MurmurHash3 (32 bit, seed 0) of its text."""
    d, h, m = key.encode(), 0, 0xFFFFFFFF

    def mix(k):
        k = k * 0xCC9E2D51 & m
        return ((k << 15 | k >> 17) & m) * 0x1B873593 & m
    whole = len(d) & ~3
    for i in range(0, whole, 4):
        h ^= mix(int.from_bytes(d[i:i + 4], "little"))
        h = ((h << 13 | h >> 19) & m) * 5 + 0xE6546B64 & m
    h ^= mix(int.from_bytes(d[whole:], "little")) ^ len(d)
    h = (h ^ h >> 16) * 0x85EBCA6B & m
    h = (h ^ h >> 13) * 0xC2B2AE35 & m
    return h ^ h >> 16


def on_island(profile, installed):
    """The installed mods whose buildings or objects stand on the island: found in Map.sav by the hash of their keys, so it also
    works for islands that were visited before visited-with.json existed, and for imported saves."""
    with_places = [m for m in installed if m.unlocks]
    f = PROFILES / profile / "save" / "Map.sav"
    if not with_places or not f.is_file() or f.stat().st_size > 64 << 20:
        return []
    raw = f.read_bytes()
    words = set(memoryview(raw[:len(raw) & ~3]).cast("I"))
    return [{"id": m.id, "name": m.name, "places": True, "clothes": bool(m.clothes), "parts": bool(m.parts)} for m in with_places if any(key_hash(u["key"]) in words for u in m.unlocks)]


def missing_all(profile, mods, installed):
    """What to ask about before a visit with these mods: earlier visits' mods and mods with buildings on the island that are not on."""
    now = {m.id.lower() for m in mods}
    found = on_island(profile, [m for m in installed if m.id.lower() not in now])
    known = {x["id"].lower() for x in found}
    return found + [x for x in missing_mods(profile, mods) if x["id"].lower() not in known]


def missing_mods(profile, mods):
    """The mods of earlier visits that are not among these."""
    now = {m.id.lower() for m in mods}
    return [x for x in visited_with(profile) if x["id"].lower() not in now]


def write_visited(profile, entries):
    f = PROFILES / profile / "visited-with.json"
    try:
        if entries:
            write_text(f, json.dumps({"mods": entries}, indent=2))
        else:
            f.unlink(missing_ok=True)
    except OSError:
        pass                                            # only a reminder: never a reason to stop a visit


def left_something(x):
    return x["places"] or x["clothes"] or x["parts"]


def remember_visit(profile, mods):
    """A visit starts: its mods, and the earlier ones that left something on the island."""
    write_visited(profile, [{"id": m.id, "name": m.name, "places": bool(m.unlocks), "clothes": bool(m.clothes), "parts": bool(m.parts)} for m in mods] + [x for x in missing_mods(profile, mods) if left_something(x)])


def forget_mods(profile, ids):
    """"Don't ask again": these are not asked about until the island is visited with them again."""
    gone = {i.lower() for i in ids}
    write_visited(profile, [x for x in visited_with(profile) if x["id"].lower() not in gone])


def missing_text(profile, missing, installed):
    """The question's words, for every way of starting a visit."""
    one = len(missing) == 1
    said = [text for what, text in (("places", "The game removes a mod's buildings and objects for good when it saves without the mod."),
                                    ("parts", "Miis with a mod's hair, eyes or other parts get normal ones for good when it saves without the mod."),
                                    ("clothes", "Clothes from a mod are hidden until it is on again.")) if any(x[what] for x in missing)]
    return ("You visited %s with %s before, but %s not switched on now:\n\n%s\n\n%s" % (
        profile, "this mod" if one else "these mods", "it is" if one else "they are",
        "\n".join(x["name"] + ("" if x["id"].lower() in installed else " (not installed any more)") for x in missing),
        " ".join(said + ["Your save is backed up before the visit."]) if said else "The island plays like the normal game without them."))


def ltdkit(*args, romfs_arg=True, timeout=900):
    """Runs the SDK. -> its output; a Problem with its last line when it stops."""
    cmd = [str(VENV_PYTHON if VENV_PYTHON.is_file() else sys.executable), "-X", "utf8", str(LTDKIT)]
    if romfs_arg:
        cmd += ["--romfs", str(romfs())]
    r = subprocess.run(cmd + [str(a) for a in args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode:
        lines = [x.strip() for x in r.stdout.splitlines() if x.strip()]
        raise Problem(lines[-1] if lines else "The SDK stopped with code %d." % r.returncode)
    return r.stdout


def packed_mods(z):
    """Mod pages pack the .ltdlmod into a .zip, often with a readme beside it: the mod files in there."""
    names = z.namelist()
    return [] if "mod.json" in names else [n for n in names if n.lower().endswith(".ltdlmod") and not n.rsplit("/", 1)[-1].startswith("._")]


def holds_mod(path):
    """Is this .zip a mod (and not an island's save)?"""
    try:
        with zipfile.ZipFile(path) as z:
            return "recipe.json" in z.namelist() or bool(packed_mods(z))
    except (zipfile.BadZipFile, OSError, ValueError):
        return False


@contextlib.contextmanager
def the_mod_file(path):
    """The .ltdlmod itself, taken out of the .zip it was downloaded in if need be (gone again afterwards)."""
    with tempfile.TemporaryDirectory(prefix="ltdl-mod-") as tmp:
        try:
            with zipfile.ZipFile(path) as z:
                mods = packed_mods(z)
                if len(mods) > 1:
                    raise Problem("This zip holds several mods. Unpack it and install the one you want.")
                if mods:
                    if z.getinfo(mods[0]).file_size > 512 << 20:
                        raise Problem("The mod in this zip is too large.")
                    path = Path(tmp) / "mod.ltdlmod"
                    with z.open(mods[0]) as f, open(path, "wb") as out:
                        shutil.copyfileobj(f, out, 1 << 20)
        except (zipfile.BadZipFile, OSError, ValueError, RuntimeError):
            raise Problem("This is not a mod file, or it is damaged.")
        yield path


def mod_file_info(path):
    """What a .ltdlmod (or the .zip it was downloaded in) says about itself."""
    with the_mod_file(path) as mod:
        return read_mod_file(mod)


def read_mod_file(path):
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            def text(n):
                if n not in names:
                    raise Problem("This is not a mod file: it has no %s." % n)
                if z.getinfo(n).file_size > 16384:
                    raise Problem("%s is too large." % n)
                return json.loads(z.read(n).decode("utf-8-sig"))
            m, recipe = text("mod.json"), text("recipe.json")
    except (zipfile.BadZipFile, OSError, ValueError):
        raise Problem("This is not a mod file, or it is damaged.")
    if not isinstance(m, dict) or m.get("ltdlmod") != 1:
        raise Problem("This .ltdlmod is made for another version of the Mod SDK.")
    steps = [s.get("do") for s in recipe.get("steps", []) if isinstance(s, dict) and isinstance(s.get("do"), str)] if isinstance(recipe, dict) else []
    code = "code build" in steps or any(n.lower() == "plugin.dll" or n.lower().startswith("code/") for n in names)
    s = lambda k: m.get(k) if isinstance(m.get(k), str) else ""
    return {"id": s("id"), "name": s("name"), "version": s("version"), "gameVersion": s("gameVersion"), "author": s("author"),
            "description": s("description"), "code": code, "steps": list(dict.fromkeys(steps))}


def install_mod_file(path):
    MODS.mkdir(parents=True, exist_ok=True)
    with the_mod_file(path) as mod:
        return ltdkit("compile", mod, "--into", MODS)


def build_code(mod):
    ltdkit("code", "build", mod.folder, romfs_arg=False, timeout=300)


class CaseMap:
    """Mods made on Windows may spell a game path with other capitals; Linux needs the game's own spelling."""
    def __init__(self, base):
        self.base, self.dirs = base, {}

    def real(self, rel):
        out, here = [], self.base
        for part in rel.split("/"):
            if here is not None:
                if here not in self.dirs:
                    try:
                        self.dirs[here] = {n.lower(): n for n in os.listdir(here)}
                    except OSError:
                        self.dirs[here] = {}
                names = self.dirs[here]
                part = names.get(part.lower(), part)
                here = here / part if part.lower() in names else None
            out.append(part)
        return "/".join(out)


def sdk(name):
    """A module of the Mod SDK's ltdformats."""
    import importlib
    if str(ROOT / "sdk-tools") not in sys.path:
        sys.path.insert(0, str(ROOT / "sdk-tools"))
    return importlib.import_module("ltdformats." + name)


def mod_settings(mod):
    """The settings a code mod offers (settings.json), and what the player chose: they are kept outside the mod's folder, so an
    update of the mod does not lose them. ([], {}) without any."""
    m = sdk("modsettings")
    f, place = mod.folder / m.FILE, DATA / "mod-settings" / (mod.id + ".json")
    try:
        if not mod.has_code or not f.is_file() or f.is_symlink() or f.stat().st_size > m.LIMIT:
            return [], {}
        rows = m.parse(f.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):                               # (ltdkit tells its author what is wrong)
        return [], {}
    try:
        chosen = json.loads(place.read_text(encoding="utf-8")) if place.is_file() and place.stat().st_size <= 262144 else {}
    except (OSError, ValueError):
        chosen = {}
    chosen = chosen if isinstance(chosen, dict) else {}
    return rows, {s["id"]: m.clean(s, chosen.get(s["id"])) for s in rows}


def save_mod_settings(mod, chosen):
    m = sdk("modsettings")
    rows, now = mod_settings(mod)
    place = DATA / "mod-settings" / (mod.id + ".json")
    place.parent.mkdir(parents=True, exist_ok=True)
    temp = place.with_suffix(".tmp")
    temp.write_text(json.dumps({s["id"]: m.clean(s, chosen.get(s["id"], now[s["id"]])) for s in rows}, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, place)


def merge_tables(paths):
    """The mods' resource size tables, combined: each entry the largest any mod asks for, the same table in every mod."""
    restbl, zs = sdk("restbl"), sdk("zs")
    table = None
    for p in paths:
        t = restbl.Restbl.parse(zs.read(p))
        if table is None:
            table = t
            continue
        for mine, other in ((table.crcs, t.crcs), (table.names, t.names)):
            for k, size in other.items():
                if size > mine.get(k, 0):
                    mine[k] = size
    built = zs.store(table.build())
    for p in paths:
        p.write_bytes(built)


def stage_mods(mods):
    """A combined copy of the mods for one visit -> its folder (TOMO_MODS). remove_stage deletes it."""
    root = DATA / "staged-mods"
    root.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=root, prefix="visit-"))
    try:
        cases, seen, tables, total, shared = CaseMap(romfs()), {}, [], 0, False
        for mod in sorted(mods, key=lambda m: m.id.lower()):
            copies = []
            if mod.has_code:
                copies.append((mod.plugin, "plugin.so"))
                for f in sorted(mod.folder.iterdir()):          # a code mod's own small settings files
                    if f.suffix.lower() in (".txt", ".json", ".ini") and f.name.lower() != "mod.json" and f.is_file() and f.stat().st_size <= 65536:
                        copies.append((f, f.name))
            assets = 0
            if mod.has_assets:
                base = mod.folder / "romfs"
                for here, folders, files in os.walk(base):
                    for n in folders + files:
                        if not valid_part(n) or os.path.islink(os.path.join(here, n)):
                            raise Problem("%s: a linked or badly named file (%s)." % (mod.name, n[:60]))
                    for n in files:
                        if n == ".DS_Store":            # the Finder's own notes
                            continue
                        src = Path(here) / n
                        rel = cases.real(src.relative_to(base).as_posix())
                        assets += 1
                        if rel == TABLE:
                            tables.append(stage / mod.id / "romfs" / rel)
                        elif rel.lower() in seen:
                            shared = True
                        seen[rel.lower()] = mod.id
                        copies.append((src, "romfs/" + rel))
                if not assets:
                    raise Problem("%s has an empty romfs folder." % mod.name)
            for src, rel in copies:
                if src.is_symlink():
                    raise Problem("%s: linked files are not supported (%s)." % (mod.name, src.name[:60]))
                total += src.stat().st_size
                if total > BYTE_LIMIT:
                    raise Problem("The ticked mods are too large together (512 MB is the limit).")
                to = stage / mod.id / rel
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, to)
        for mod in mods:                                        # what the player chose behind the mod's gear
            rows, chosen = mod_settings(mod)
            if rows:
                m = sdk("modsettings")
                (stage / mod.id / m.VALUES).write_text(m.values_text(rows, chosen), encoding="utf-8", newline="\n")
        if len(tables) > 1:
            merge_tables(tables)
        if shared:
            ltdkit("merge-stage", stage)
        return stage
    except BaseException:
        remove_stage(stage)
        raise


def remove_stage(stage):
    stage = Path(stage)
    if stage.parent == DATA / "staged-mods" and stage.name.startswith("visit-") and not stage.is_symlink():
        shutil.rmtree(stage, ignore_errors=True)


# ---------------------------------------------------------------- profiles (islands)
def is_save(folder):
    return folder.is_dir() and all((folder / f).is_file() for f in SAVE_FILES)


def profiles():
    return sorted((p.name for p in PROFILES.iterdir() if p.is_dir() and PROFILE.match(p.name)), key=str.lower) if PROFILES.is_dir() else []


def active_profile():
    names = profiles()
    try:
        saved = (DATA / "active-profile.txt").read_text(encoding="utf-8").strip()
    except OSError:
        saved = ""
    return saved if saved in names else names[0] if names else None


def make_shortcut(name):
    """A menu entry (Linux) or a small app (macOS) that opens one island without the launcher's window. Returns what it is called."""
    if not PROFILE.match(name) or name not in profiles():
        raise Problem("There is no island \"%s\"." % name)
    file = "ltdlauncher-%s-%s" % (re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower(), hashlib.sha256(name.encode()).hexdigest()[:4])
    title = "%s (LTDLauncher)" % name
    if MAC:
        app, start = Path.home() / "Applications" / (title + ".app"), Path.home() / "Applications" / "LTDLauncher.app"
        if not (start / "Contents" / "MacOS" / "LTDLauncher").is_file():
            raise Problem("LTDLauncher.app is missing. Run %s first." % INSTALL)
        (app / "Contents" / "MacOS").mkdir(parents=True, exist_ok=True)
        (app / "Contents" / "Resources").mkdir(exist_ok=True)
        shutil.copyfile(start / "Contents" / "Resources" / "icon.icns", app / "Contents" / "Resources" / "icon.icns")
        run = app / "Contents" / "MacOS" / "run"
        run.write_text("#!/bin/sh\nexec \"$HOME/Applications/LTDLauncher.app/Contents/MacOS/LTDLauncher\" --play --tell --island \"%s\"\n" % name, encoding="utf-8")
        run.chmod(0o755)
        with open(app / "Contents" / "Info.plist", "wb") as f:
            plistlib.dump({"CFBundleName": title, "CFBundleIdentifier": "io.github.ultrafemotes." + file, "CFBundleExecutable": "run", "CFBundleIconFile": "icon", "CFBundlePackageType": "APPL",
                           "CFBundleShortVersionString": VERSION, "LSMinimumSystemVersion": "14.4"}, f)
        return title + " in your Applications folder"
    share = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    start = share / "ltdlauncher" / "start.sh"
    if not start.is_file():
        start = ROOT / "linux" / "ltdlauncher.sh"
    entry = share / "applications" / (file + ".desktop")
    entry.parent.mkdir(parents=True, exist_ok=True)
    command = re.sub(r"([\"`$\\])", r"\\\1", str(start)).replace("%", "%%").replace("\\", "\\\\")      # quoted for the command, then for the file
    entry.write_text("[Desktop Entry]\nType=Application\nName=%s\nComment=Opens this island without the launcher\nExec=\"%s\" --play --tell --island \"%s\"\nIcon=%s\nTerminal=false\nCategories=Game;\n"
                     % (title, command, name, ROOT / "assets" / "logo.png"), encoding="utf-8")
    entry.chmod(0o755)
    return "\"%s\" in your application menu" % title


def set_active(name):
    if name not in profiles():
        raise Problem("There is no island \"%s\"." % name)
    write_text(DATA / "active-profile.txt", name)


def new_profile(name, source=None):
    """An empty island, or a copy of the save in source (a .zip, one of its .sav files, or its folder)."""
    if not PROFILE.match(name) or name != name.rstrip() or name.endswith("."):
        raise Problem("Use 1 to 32 letters, digits, spaces, _ . or - (starting with a letter or digit).")
    if name.lower() in (p.lower() for p in profiles()):
        raise Problem("An island \"%s\" exists already." % name)
    folder = PROFILES / name
    if source is None:
        (folder / "save").mkdir(parents=True)
        return folder
    with open_source(source) as found:
        folder.mkdir(parents=True)
        try:
            shutil.copytree(found, folder / "save")
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
    return folder


NO_SAVE = "There is no Map.sav, Mii.sav and Player.sav together in there."


@contextlib.contextmanager
def open_source(source):
    """The save folder in a chosen folder, beside a chosen .sav file, or in a .zip (unpacked while it is used)."""
    source = Path(source)
    if source.is_file() and source.suffix.lower() == ".zip":
        with tempfile.TemporaryDirectory(prefix="ltdlauncher-save-") as d:
            unpack_save(source, Path(d))
            yield Path(d)
        return
    folder = source.parent if source.is_file() else source
    folder = folder if is_save(folder) else folder / "save"
    if not is_save(folder):
        raise Problem(NO_SAVE)
    if any(p.is_symlink() for p in folder.rglob("*")):
        raise Problem("That save contains a linked file.")
    yield folder


def unpack_save(file, to):
    try:
        with zipfile.ZipFile(file) as z:
            files = [i for i in z.infolist() if not i.is_dir()]
            names = {i.filename for i in files}
            tops = sorted((n[:-7] for n in names if (n == "Map.sav" or n.endswith("/Map.sav")) and all(n[:-7] + f in names for f in SAVE_FILES)), key=len)
            if not tops:
                raise Problem(NO_SAVE)
            files = [i for i in files if i.filename.startswith(tops[0])]
            if len(files) > 20000 or sum(i.file_size for i in files) > 2_000_000_000:
                raise Problem("That .zip is too large to be a save.")
            for i in files:
                parts = i.filename[len(tops[0]):].split("/")
                if not all(valid_part(p) for p in parts):
                    raise Problem("That .zip holds a file with an unsafe name.")
                target = to.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(i) as a, open(target, "wb") as b:
                    shutil.copyfileobj(a, b)
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError):
        raise Problem("That .zip is damaged or cannot be read.")


def replace_save(name, source):
    """Puts another save into an island; the one it had is kept as a backup first."""
    if game_running():
        raise Problem("Close the game first.")
    save, temp = PROFILES / name / "save", PROFILES / name / "save.importing"
    with open_source(source) as found:
        if found.resolve() == save.resolve():
            raise Problem("That is this island's own save.")
        shutil.rmtree(temp, ignore_errors=True)
        shutil.copytree(found, temp)
    backup(name, "before-import")
    if save.exists():
        shutil.rmtree(save)
    temp.rename(save)


def export_save(name, file):
    """The island's save as a .zip (a "save" folder with the game's files), the same kind the Windows launcher makes."""
    save = PROFILES / name / "save"
    if not is_save(save):
        raise Problem("This island has no save yet.")
    if game_running():
        raise Problem("Close the game first.")
    file = Path(file)
    tmp = file.with_name(file.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(p for p in save.rglob("*") if p.is_file() and not p.is_symlink()):
                z.write(f, "save/" + f.relative_to(save).as_posix())
        os.replace(tmp, file)
    finally:
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------- Miis and the save editor (the SDK does the work and the backups)
def ltdkit_json(*args):
    lines = [x for x in ltdkit(*args, "--json").splitlines() if x.startswith("{")]
    if not lines:
        raise Problem("The SDK gave no answer.")
    return json.loads(lines[-1])


def miis(name):
    """-> [(slot, name)]"""
    if not is_save(PROFILES / name / "save"):
        return []
    return [(m["slot"], m["name"]) for m in ltdkit_json("mii", "list", "--profile", PROFILES / name)["miis"]]


def edit_check():
    if game_running():
        raise Problem("Close the game first: it would overwrite the change.")


def mii_file_name(file):
    return ltdkit_json("mii", "info", file)["name"] or Path(file).stem


def replace_mii(name, slot, file):
    edit_check()
    ltdkit("mii", "replace", slot, file, "--profile", PROFILES / name)


def export_mii(name, slot, file):
    ltdkit("mii", "export", slot, "--profile", PROFILES / name, "--out", file)


def values(name, slot=None):
    """The editor's rows: of the island (slot None) or of one Mii."""
    where = ("save", "show") if slot is None else ("mii", "details", slot)
    return ltdkit_json(*where, "--profile", PROFILES / name)["values"]


def edit_values(name, changes, slot=None):
    edit_check()
    where = ("save", "set") if slot is None else ("mii", "edit", slot)
    ltdkit(*where, *("%s=%s" % kv for kv in changes.items()), "--profile", PROFILES / name)


def no_mods(name):
    return (PROFILES / name / "no-mods.txt").is_file()


def set_no_mods(name, on):
    if on:
        write_text(PROFILES / name / "no-mods.txt", "This island is visited without mods.\n")
    else:
        (PROFILES / name / "no-mods.txt").unlink(missing_ok=True)


def last_saved(name):
    """When the island was saved last (a time stamp), or None without one."""
    save = PROFILES / name / "save"
    return (save / "Player.sav").stat().st_mtime if is_save(save) else None


def backup(name, why="before-mods"):
    save = PROFILES / name / "save"
    if not is_save(save):
        return None
    backups = PROFILES / name / "save-backups"
    dest = backups / ("%s-%s" % (why, datetime.datetime.now().strftime("%Y%m%d-%H%M%S")))
    if not dest.exists():
        shutil.copytree(save, dest)
    if why in ("before-mods", "before-import"):
        for old in sorted(backups.glob(why + "-*"), reverse=True)[KEEP_BACKUPS:]:
            shutil.rmtree(old, ignore_errors=True)
    return dest


def backups(name):
    folder = PROFILES / name / "save-backups"
    return sorted((d for d in folder.iterdir() if is_save(d)), key=lambda d: d.stat().st_mtime, reverse=True) if folder.is_dir() else []


def restore(name, chosen):
    """Puts a backup back; the save of now is kept as a backup first."""
    if game_running():
        raise Problem("Close the game first.")
    chosen = Path(chosen)
    if chosen.parent != PROFILES / name / "save-backups" or not is_save(chosen):
        raise Problem("That is not a backup of this island.")
    backup(name, "before-restore")
    save, temp = PROFILES / name / "save", PROFILES / name / "save.restoring"
    shutil.rmtree(temp, ignore_errors=True)
    shutil.copytree(chosen, temp)
    if save.exists():
        shutil.rmtree(save)
    temp.rename(save)


# ---------------------------------------------------------------- settings (the game's config/graphics.ini)
INI = BUILD / "config" / "graphics.ini"
CONTROLS = BUILD / "config" / "controllers.ini"
SETTINGS = [       # key, section, label, hint, default, [(value, words)] (None: free text): GameSettings.cs without its two OpenGL settings
    ("window", "Display", "Screen", "F11 switches in the game.", "windowed", [("windowed", "Window"), ("borderless", "Borderless"), ("fullscreen", "Full screen")]),
    ("size", "Display", "Window size", "The picture keeps its 16:9 shape.", "1280x720", [("1280x720", "1280 x 720"), ("1600x900", "1600 x 900"), ("1920x1080", "1920 x 1080"), ("2560x1440", "2560 x 1440"), ("3840x2160", "3840 x 2160")]),
    ("resolution_scale", "Display", "Resolution", "Lower is much lighter on a weak graphics chip.", "1.0", [("0.5", "540p (fastest)"), ("0.6667", "720p"), ("1.0", "1080p"), ("1.5", "1620p"), ("2.0", "4K")]),
    ("widescreen", "Display", "Widescreen", "More picture at the sides on an ultrawide monitor.", "off", [("off", "Off (16:9)"), ("auto", "Fit the screen")]),
    ("frame_rate", "Display", "Frame rate", "Automatic drops to 30 while a scene is too heavy.", "60", [("60", "60 fps"), ("auto", "Automatic"), ("30", "30 fps")]),
    ("show_fps", "Display", "Show FPS", "Frames per second: in a corner of the game, or in the window's title.", "game",
     [("game", "On the game"), ("title", "In the title bar"), ("off", "Off")]),
    ("vsync", "Display", "Vsync", "How finished frames reach the monitor.", "auto", [("auto", "Automatic"), ("display", "Follow the monitor"), ("clock", "Steady clock"), ("on", "On"), ("off", "Off (may tear)"), ("mailbox", "Mailbox")]),
    ("console_mode", "Display", "Console mode", "What the game is told. Leave it at docked.", "docked", [("docked", "Docked"), ("handheld", "Handheld")]),
    ("profile", "Graphics", "Quality", "Low sets 540p and a steady clock for weak PCs.", "custom", [("custom", "Custom"), ("low", "Low (weak PC)")]),
    ("gpu", "Graphics", "Graphics card", "auto, or part of its name (AMD, Intel, RTX).", "auto", None),
    ("anisotropic_filtering", "Graphics", "Texture filtering", "Sharper textures at flat angles.", "game", [("game", "Game"), ("2", "2x"), ("4", "4x"), ("8", "8x"), ("16", "16x")]),
    ("frame_time_overlay", "Graphics", "Frame time graph", "A small graph over the game with the time of every frame.", "off", [("off", "Off"), ("on", "On")]),
    ("stats_overlay", "Graphics", "Stats box", "Frames per second over the game (F2).", "off", [("off", "Off"), ("on", "On")]),
    ("shader_wait", "Performance", "Shader wait", "Hold shows a correct picture; skip has no late frames.", "hold", [("hold", "Hold"), ("skip", "Skip")]),
    ("shader_prepare", "Performance", "Shader preparation", "On the first start: several minutes, once.", "first_run", [("first_run", "On the first start"), ("background", "In the background"), ("off", "Off")]),
    ("shader_load", "Performance", "Shader loading", "At start uses more memory.", "start", [("start", "At start"), ("loading", "At loading screens")]),
    ("latency", "Performance", "Input delay", "Low reads the controller later in each frame.", "normal", [("normal", "Normal"), ("low", "Low"), ("lowest", "Lowest")]),
    ("runahead", "Performance", "Run-ahead", "Less input delay for more processor work. Leave off on a weak PC.", "off", [("off", "Off"), ("on", "On")]),
    ("volume", "Sound and language", "Volume", "The game's volume.", "100", [(str(v), "%d %%" % v) for v in range(0, 101, 10)]),
    ("language", "Sound and language", "Language", "Automatic follows your system.", "auto", [("auto", "Automatic"), ("ja", "Japanese"), ("en-US", "English (US)"), ("en-GB", "English (UK)"), ("fr", "French"), ("fr-CA", "French (Canada)"), ("de", "German"), ("it", "Italian"), ("es", "Spanish (Spain)"), ("es-419", "Spanish (Latin America)"), ("zh-Hans", "Chinese (simplified)"), ("zh-Hant", "Chinese (traditional)"), ("ko", "Korean"), ("nl", "Dutch")]),
    ("mouse", "Gameplay", "Mouse controls", "The mouse moves the game's hand.", "on", [("on", "On"), ("off", "Off")]),
    ("fast_menus", "Gameplay", "Faster menus and loading", "Not while a Mii speaks.", "off", [("off", "Off"), ("on", "On")]),
    ("fast_forward", "Gameplay", "Fast forward", "Tab, or both stick buttons together.", "2", [("2", "2x"), ("3", "3x"), ("4", "4x")]),
    ("fast_forward_button", "Gameplay", "Fast forward button", "Hold it down, or press it once to stay fast until you press it again.", "hold", [("hold", "Hold"), ("toggle", "Press on / off")]),
    ("discord_status", "Gameplay", "Discord status", "Friends see that you play, on which island and how many mods are on.", "name", [("name", "With the island's name"), ("plain", "Without the name"), ("off", "Off")]),
]

if MAC:            # the same page with what a Mac has: one graphics chip, two ways to show a frame, and a resolution that fits its memory
    SMALL = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") <= 8 << 30
    FOR_MAC = {        # key: (hint, default, choices); None keeps what is there
        "resolution_scale": ("720p is the best choice on a Mac with 8 GB of memory." if SMALL else "Lower is lighter for the graphics chip.", "0.6667" if SMALL else None, None),
        "vsync": (None, None, [("auto", "Automatic"), ("clock", "Steady clock"), ("on", "On"), ("off", "Off (may tear)")]),
        "profile": ("Low sets 540p. Try 720p above first: it looks better.", None, [("custom", "Custom"), ("low", "Low")]),
        "runahead": ("Less input delay for more processor work. Leave it off on a MacBook.", None, None),
    }
    SETTINGS = [s[:3] + tuple(new if new is not None else old for old, new in zip(s[3:], FOR_MAC.get(s[0], (None,) * 3))) for s in SETTINGS
                if s[0] != "gpu" or os.uname().machine != "arm64"]


def _ini_lines():
    try:
        return INI.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def _ini_key(line):
    t = line.lstrip()
    return t.split("=", 1)[0].strip().lower() if t and t[0] not in ";#[" and "=" in t else None


def get_setting(key):
    if key == "size":
        return "%sx%s" % (get_setting("width") or "1280", get_setting("height") or "720")
    default = next((s[4] for s in SETTINGS if s[0] == key), None)
    for line in _ini_lines():
        if _ini_key(line) == key:
            return line.split("=", 1)[1].split(";", 1)[0].strip()
    return default


def set_setting(key, value):
    known = next((s for s in SETTINGS if s[0] == key), None)
    value = value.strip()
    fits = known and (value in [v for v, _ in known[5]] if known[5] else 0 < len(value) <= 64 and value.isprintable() and ";" not in value)
    if not fits:
        raise Problem("Not a value of this setting: %s = %s" % (key, value))
    write_ini(zip(("width", "height"), value.split("x")) if key == "size" else [(key, value)])


def restore_defaults():
    for s in SETTINGS:
        set_setting(s[0], s[4])


def write_ini(pairs):
    lines = _ini_lines() or ["; graphics.ini: written by LTDLauncher for the native build (the game reads it at start)."]
    for k, v in pairs:
        at = next((i for i, line in enumerate(lines) if _ini_key(line) == k), None)
        if at is None:
            lines.append("%s = %s" % (k, v))
        else:
            lines[at] = "%s = %s" % (k, v)
    write_text(INI, "\r\n".join(lines) + "\r\n")


def options():
    o = read_json(DATA / "options.json", {})
    return o if isinstance(o, dict) else {}


def set_option(key, value):
    o = options()
    o[key] = value
    write_text(DATA / "options.json", json.dumps(o, indent=2))


# ---------------------------------------------------------------- the game's own menu pictures and font, for the window
THEME = DATA / "theme"
FONT = "ninP_SeuratCapie-B_003.otf"
PICTURES = [("pattern.png", "Layout/MiiEditor_Bg_00.Nin_NX_NVN.blarc.zs", "CmnFacePartsBG_00*"),
            ("title-logo.png", "Layout/Common_Title_00.Nin_NX_NVN.blarc.zs", "Title_WW_LogoS*"),
            ("pointer.png", "Layout/Common_Pointer_00.Nin_NX_NVN.blarc.zs", "Point_00*")]


def take_theme():
    """Takes them once out of the player's own game files (they are never shipped). -> True when something new is there."""
    THEME.mkdir(parents=True, exist_ok=True)
    new = False
    for name, layout, texture in PICTURES:
        if (THEME / name).is_file():
            continue
        with tempfile.TemporaryDirectory(prefix="ltdlauncher-picture-") as d:
            try:
                ltdkit("tex", "export", layout, "--name", texture, "--out", d, timeout=120)
            except (Problem, OSError, subprocess.TimeoutExpired):
                continue                                # another dump: the launcher's own drawing stays
            found = sorted(Path(d).rglob(texture + ".png"))
            if found:
                shutil.copyfile(found[0], THEME / name)
                new = True
    if not (THEME / "fonts" / FONT).is_file():
        try:
            ltdkit("font", "export", "--out", THEME / "fonts", "--match", "ninP_SeuratCapie*", timeout=120)
            new = new or (THEME / "fonts" / FONT).is_file()
        except (Problem, OSError, subprocess.TimeoutExpired):
            pass
    return new


# ---------------------------------------------------------------- how the last visit went (launcher/SessionReport.cs)
STALL = re.compile(r"NO FRAME PRESENTED FOR ([0-9.]+) s")
AGAIN = re.compile(r"frames reach the window again \(the stall lasted between ([0-9.]+) and ([0-9.]+) s\)")
FRAMES = re.compile(r"display: (\d+) frames presented")


def session_report(log, code, seconds):
    """-> (how: "good", "slow" or "bad", title, [details]) from the game's own log."""
    stall = recovered = 0.0
    closed = clean = stuck = False
    frames = fatal = None
    try:
        with open(log, encoding="utf-8", errors="replace") as f:
            for line in f:
                if len(line) > 400:
                    continue
                if line.startswith("nvn_vk_watchdog:"):
                    m, a = STALL.search(line), AGAIN.search(line)
                    if m:
                        stall, stuck = max(stall, float(m[1])), True
                    if a:
                        recovered, stuck = max(recovered, float(a[2])), False
                elif ": FATAL: " in line:
                    fatal = line.split(": FATAL: ", 1)[1].strip()[:200]
                elif line.startswith("window closed by the user"):
                    closed = True
                elif line.startswith("nvn_vk: shutdown clean"):
                    clean = True
                else:
                    m = FRAMES.match(line)
                    frames = int(m[1]) if m else frames
    except OSError:
        pass
    details = [fatal] if fatal else []
    details.append("Played %d min" % round(seconds / 60) if seconds >= 60 else "Played %d s" % seconds)
    if frames is not None:
        details.append("%s frames shown" % format(frames, ","))
    if stall >= 1:
        details.append("No new frame for the last %d s or more before it ended" % stall if stuck else "Longest pause %.1f s, then it carried on" % max(stall, recovered))
    if MAC and code == -9:
        return "bad", "The game was stopped", ["Most likely it needed more than %.0f GB of memory, the limit on this Mac" % (memory_limit() / 1024)] + details
    if code in (4, -4, -6, -7, -8, -11):
        return "bad", "The game crashed", details
    if stuck and stall >= 5:
        return "bad", "The game froze (the picture stopped)", details
    if (fatal or code) and not closed:
        return "bad", "The game could not go on" if fatal else "The game ended with code %d" % code, details
    if stall >= 5:
        return "slow", "Closed normally, with long pauses", details
    return "good", "Closed normally" if closed or clean or code == 0 else "Ended", details


# ---------------------------------------------------------------- a visit
class DiscordStatus:
    """"Playing Living the Dream Launcher" in Discord while the game runs (as launcher/DiscordStatus.cs). Talks only to the Discord app on
    this computer. Without Discord nothing happens; when it is opened later, the status appears then."""
    APP = "1585798725786148896"                         # the launcher's public number at Discord, not a key
    PLACES = ("", "app/com.discordapp.Discord", "app/dev.vencord.Vesktop", ".flatpak/com.discordapp.Discord/xdg-run", "snap.discord")

    def __init__(self, mods, island=None, folder=None, retry=30):
        self.folder, self.retry, self.ended = Path(folder or os.environ.get("XDG_RUNTIME_DIR") or "/tmp"), retry, threading.Event()
        self.island = island                            # asked in the background: reading a save takes a moment
        self.activity = {"details": "On the island", "state": "No mods" if not mods else "1 mod" if mods == 1 else "%d mods" % mods, "timestamps": {"start": int(time.time())},
                         "buttons": [{"label": "Download", "url": "https://gamebanana.com/tools/25569"}]}
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            name = " ".join((self.island() or "").split()) if self.island else ""
        except Exception:                               # a new island, or a save that cannot be read
            name = ""
        if name:
            self.activity["details"] = "On " + name[:60]
        while not self.ended.is_set():
            for path in [self.folder / place / ("discord-ipc-%d" % i) for place in self.PLACES for i in range(10)]:
                if path.exists() and not self.ended.is_set():
                    try:
                        with socket.socket(socket.AF_UNIX) as s:
                            s.settimeout(1)
                            s.connect(str(path))
                            self.talk(s)
                    except (OSError, ValueError):
                        pass
            self.ended.wait(self.retry)

    def talk(self, s):
        send = lambda kind, text: s.sendall(struct.pack("<II", kind, len(text)) + text)
        send(0, json.dumps({"v": 1, "client_id": self.APP}).encode())
        have, shown = b"", False
        while not self.ended.is_set():                  # until Discord closes it, or the game ends
            try:
                more = s.recv(65536)
            except socket.timeout:
                continue
            if not more:
                return
            have += more
            while len(have) >= 8 and len(have) >= 8 + struct.unpack_from("<I", have, 4)[0]:
                kind, length = struct.unpack_from("<II", have)
                text, have = have[8:8 + length], have[8 + length:]
                if kind == 2:
                    return
                if kind == 3:
                    send(4, text)
                if kind == 1 and not shown and json.loads(text).get("evt") == "READY":
                    send(1, json.dumps({"cmd": "SET_ACTIVITY", "nonce": str(uuid.uuid4()), "args": {"pid": os.getpid(), "activity": self.activity}}).encode())
                    shown = True

    def close(self):
        self.ended.set()


def game_running():
    """True while a game started by this launcher runs (it holds the lock file)."""
    DATA.mkdir(parents=True, exist_ok=True)
    with open(DATA / "game.lock", "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
        except OSError:
            return True


def check_clashes(mods):
    """Two mods that want the same thing are refused before anything is touched (as ProjectMods.cs does on Windows)."""
    for field, slot, text in (("unlocks", lambda x: x["key"].lower(), "Two mods both add \"%s\" (%s). Untick one of them."),
                              ("clothes", lambda x: x["index"], "Two mods add clothes in the same slot (%s). Untick one of them."),
                              ("parts", lambda x: (x["type"], x["index"]), "Two mods add a Mii part with the same number (%s). Untick one of them.")):
        taken = {}
        for m in mods:
            for x in getattr(m, field):
                other, first = taken.setdefault(slot(x), (m, x))
                if field == "unlocks":
                    if other is not m:
                        raise Problem(text % (x["key"], "%s, %s" % (other.name, m.name)))
                elif first["key"] != x["key"]:
                    raise Problem(text % ("%s from %s and %s from %s" % (first["key"], other.name, x["key"], m.name)))


class Visit:
    """One start of the game: checks, the combined mods, the save backup, the process and its log."""
    def __init__(self, profile, mods, seconds=0, extra_env=None, say=lambda text: None, game_menu=False):
        gone = missing_parts()
        if gone:
            raise Problem("The game is not built yet (missing: %s). Run %s first." % (", ".join(gone), INSTALL))
        if mods and no_mods(profile):
            raise Problem("The island \"%s\" is set to be visited without mods." % profile)
        check_clashes(mods or [])
        self.stage = self.process = self.log = self.discord = None
        self.notes = []                                 # things the player should know that did not stop the visit
        self.profile = PROFILES / profile
        DATA.mkdir(parents=True, exist_ok=True)
        self.lock = open(DATA / "game.lock", "a")
        try:
            try:
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise Problem("The game is running already.")
            for old in (DATA / "staged-mods").glob("visit-*") if (DATA / "staged-mods").is_dir() else []:
                remove_stage(old)                       # left by a visit that was cut off
            if mods:
                for m in mods:
                    if m.needs_build:
                        say("Building %s for %s" % (m.name, SYSTEM))
                        build_code(m)
                say("Combining %d mod%s" % (len(mods), "" if len(mods) == 1 else "s"))
                self.stage = stage_mods(mods)
                backup(profile)
                for m in mods:
                    for u in m.unlocks:
                        if is_save(self.profile / "save"):
                            try:
                                ltdkit("place", "unlock", u["key"], "--like", u["like"], "--profile", self.profile)
                            except Problem as e:            # e.g. the original is not unlocked on this island yet
                                self.notes.append(str(e))
                dressed = [m for m in mods if m.clothes]        # the clothes the mods add, put in the wardrobe once
                if dressed and is_save(self.profile / "save"):
                    ltdkit("cloth", "unlock", "--profile", self.profile, *[x for m in dressed for x in ("--mod", m.folder)])
            elif any(left_something(x) for x in missing_all(profile, [], scan_mods()[0])) and is_save(self.profile / "save"):
                backup(profile)                         # without a mod that added something: the island may lose it
            self.env = self.environment(extra_env or {}, game_menu)
            write_ini([("menu", "on" if game_menu else "off")])     # and graphics.ini agrees, as on Windows
            logs = DATA / "logs"
            logs.mkdir(exist_ok=True)
            for old in sorted(logs.glob("game_*.log"), reverse=True)[KEEP_LOGS - 1:]:
                old.unlink()
            self.log = logs / datetime.datetime.now().strftime("game_%Y%m%d_%H%M%S.log")
            say("Starting the game")
            elf = BUILD / "binaries" / state().get("game_version", GAME_VERSION) / "main.elf"
            self.started = time.monotonic()
            with open(self.log, "wb") as out:
                limit = ["/usr/sbin/taskpolicy", "-m", str(memory_limit())] if MAC else []
                self.process = subprocess.Popen(limit + [str(WORK / "tomodachi_native"), str(elf), str(int(seconds))], cwd=WORK, env=self.env,
                                                stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
            if get_setting("discord_status") != "off":
                name = lambda: next(v["value"] for v in ltdkit_json("save", "show", "--profile", self.profile)["values"] if v["key"] == "island")
                self.discord = DiscordStatus(len(mods or []), None if get_setting("discord_status") == "plain" else name)
            remember_visit(profile, mods)
        except BaseException:
            self.close()
            raise

    def environment(self, extra, game_menu=False):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("RECOMP_", "SSBU_", "TOMO_", "LTD_"))}
        env.update(SSBU_ROMFS=str(romfs()), SSBU_USERDATA=str(self.profile), SSBU_RENDERER="vk", SSBU_OS_CONSOLE_CORES="1", SSBU_KEYBOARD_PLAYER="1",
                   SSBU_PREPARE="0", SSBU_SHOW="1", SSBU_MENU="1" if game_menu else "0")    # the F1 page only to remap buttons: the launcher holds the settings
        if (BUILD / "sysdata" / "fonts").is_dir():
            env["SSBU_FONTS"] = str(BUILD / "sysdata" / "fonts")
        if not options().get("without_renderer_fixes"):      # always on; the option is only for finding a problem (by hand, in the options file)
            env.update(FIXES)
        elif MAC:            # never without this one: Apple's compiler runs out of memory on the game's portrait encoder and no island loads
            env["LTD_VK_BC3_SUBST"] = "1"
        if get_setting("fast_forward_button") == "toggle":
            env["LTD_FF_TOGGLE"] = "1"
        driver = UPSTREAM / "deps" / "venv" / "share" / "vulkan" / "icd.d" / "MoltenVK_icd.json"      # by its place now: the folder may have moved
        if MAC and driver.is_file():
            env["VK_DRIVER_FILES"] = str(driver)
        none = DATA / "no-mods"                        # without mods: an empty folder, or the port looks in a default one
        none.mkdir(exist_ok=True)
        env["TOMO_MODS"] = str(self.stage or none)
        env.update(extra)
        return env

    def wait(self):
        code = self.process.wait()
        self.seconds = time.monotonic() - self.started
        self.close()
        return code

    def report(self):
        return session_report(self.log, self.process.returncode, self.seconds)

    def stop(self):
        if self.process and self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGTERM)

    def close(self):
        if self.discord:
            self.discord.close()
        if self.stage:
            remove_stage(self.stage)
            self.stage = None
        if not self.lock.closed:
            self.lock.close()
