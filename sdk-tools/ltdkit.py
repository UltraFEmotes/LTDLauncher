#!/usr/bin/env python3
"""LTDSDK kit: turn the game's own data into editable files and back into a romfs mod for LTDLauncher.

Run with the project's bundled Python (it has the zstandard module):
    native-test\\upstream\\deps\\python\\python.exe sdk-tools\\ltdkit.py <command> ...

Text and dialogue (the Mals message archives, one per language: USen, EUen, JPja, ...):
    text find "phrase" [--lang USen]                  where a line lives (file and label)
    text tags [--lang USen]                            every text tag by name ({{Color:0000}}, {{PageBreak}}, ...)
    text export --out DIR [--lang USen] [--match GLOB]  messages as editable .txt files
    text build DIR --mod MODDIR [--lang USen|all]        your edited .txt files -> MODDIR/romfs/Mals/<lang>.Product.100.sarc.zs

Gameplay data (BYML parameter files: *.bgyml, *.byml.zs):
    data list [--match GLOB]                           the files, by folder
    data find "Key or string"                          which files mention it
    data export "Game/MarketParam/*" --out DIR         editable .json files
    data build DIR --mod MODDIR                        your edited .json files -> MODDIR/romfs/<same path>
                                                       (a .json may hold only the keys you change)

Textures (BNTX: Tex/*.bntx.zs, and the UI's inside Layout/*.blarc.zs):
    tex find "Balloon"                                 texture files / layout textures by name
    tex info "Layout/Balloon_Icon_00*"                 sizes, formats, mips
    tex export "Layout/Balloon_Icon_00*" --out DIR     PNGs, as the game samples them
    tex build DIR --mod MODDIR [--resize] [--format ASTC_4x4]
                                                       your edited PNGs -> MODDIR/romfs/<same file> (stored uncompressed)

Sounds (streams in Sound/Resource/Stream: music, ambience; and the 1057 short ones in Sound/Resource/*.bars.zs):
    sound list --match "BGM_*"                         length, channels, rate, loop
    sound export "BGM_FirstBoot_02a*" --out DIR        WAV files
    sound build DIR --mod MODDIR [--loop S E]          your replacement WAVs -> MODDIR/romfs/Sound/Resource/...
    sound pack DIR --out DIR2 [--kbps 128]             music as .opus, about a tenth of the size, for a mod you share

Places (island buildings and objects: actor packs + RSDB rows):
    place list [--match "*Fountain*"]                  key, category, price, shop listing, name label
    place clone ObjDrinkingFountain --as ObjMine --mod MODDIR [--price N] [--label LBL]
                                                       a copy under a new key (run again with the same MODDIR for more)
                [--shop NAME | --code NAME]            a shop with its own stock, or a building that runs your code (examples/own-buildings)
    place look KEY --mod MODDIR                        its own model and textures, so the original keeps its look
    place play KEY [--animation Auto] --mod MODDIR     plays an animation of its model all the time
    place walls KEY --fit [--door X Z] --mod MODDIR    walls, door and paths that fit its own model

Clothing (added next to the game's own clothes, never in place of them):
    cloth list [--match "*cat*"]                      key, English name, type, colours, price
    cloth clone "Cat cap" --as ClothHeadwearMine --mod MODDIR [--title TEXT] [--price N] [--colors N] [--give N]
                                                       a new piece with its own pictures, icons, name and price
                                                       (see-through parts of its picture are cut out of it)
    cloth cutouts                                      which parts of the body clothes can hide, so that the body never pokes through
    cloth cutout ClothTopsMine --hide chest,arm --mod MODDIR
                                                       the same for a piece you already have (also: cloth clone ... --hide chest,arm)
    cloth sign DIR --as ClothHeadwearMine --mod MODDIR  a flat sign above the head, from one PNG

What Miis eat, get and do (all of it added, never in place of the game's):
    food clone "Apple pie" --as MoonPie --mod MODDIR [--title TEXT] [--price N] [--taste Sweet]
    goods clone Guitar --as CatGuitar --mod MODDIR [--title TEXT] [--item ItemGuitar=ItemMine] [--say LINE ...]
                                                       a level-up gift Miis use, with your item and words
    quirk clone WalkFloat --as Superhero --mod MODDIR [--title TEXT] [--stand QUIRK] [--say LINE ...]
                                                       a little quirk; it can take parts from several and talk on the way
    quirk clone VoiceLoud --as BritishAccent --mod MODDIR --accent british
                                                       Miis with it have an accent

Fonts:
    font build DIR --mod MODDIR [--where talk]         the game writes with your own .ttf or .otf

Menus (the pieces of a Layout/*.blarc.zs):
    layout show MiiEditor_Global                       its pieces: name, place, size
    layout clone L_BtnGlobal_02 --layout MiiEditor_Global --as L_BtnGlobal_03 --mod MODDIR [--hidden]
                                                       one more button, text or picture; a code mod gives it something to do

3D models:
    model list [--match "MiiHair*"]                    models and their shapes
    model export MiiNose03 --out DIR                   as OBJ files for Blender
    model build DIR --mod MODDIR                       the changed shapes back into the mod's model
    model export NAME --rig --out DIR                  as one .glb with bones and animations: add your own, then model build
    model export AnimationProduct --rig --animation "Walk*" --out DIR
                                                       how the Miis move, one .glb per animation

Mii parts (added to the Mii editor's lists, never in place of the game's):
    part list [--type Eye]                             the types, or the parts of one type
    part clone Eye009 --as EyeMine --mod MODDIR        a new eye (mouth, eyebrow, ...) with its own pictures and icon
    part clone HairAll012 --as HairMine --mod MODDIR   the same for hair, heads, noses, glasses, beards and ears: a copy of the model too

Every build also raises the mod's entries in the game's resource size table when a file grew (the game refuses a file
bigger than its entry).

Reads the game files you dumped from your own copy (native-test/build/state.json names them); never writes into them.
"""
import argparse
import array
import concurrent.futures
import copy
import fnmatch
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ltdformats import dreams, pages, bflyt, bfres, gltf, rig, walls, zs, sarc, msbt, msbp, msbpcolor, byml, bymljson, restbl, bntx, bwav, opus, bars, bfont, gamedata, miifile, miilook, modsettings, ainb, ainbtree, treeedit, talktree  # noqa: E402
from ltdformats import moves  # noqa: E402

VERSION = "0.4.2"
WINDOWS = os.name == "nt"
PLUGIN = "plugin.dll" if WINDOWS else "plugin.so"      # the built file of a code mod; mod.json says plugin.dll on both
LANGS = ["USen", "USes", "USfr", "EUen", "EUde", "EUes", "EUfr", "EUit", "EUnl", "JPja", "KRko", "CNzh", "TWzh"]
MOD_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
HEADER = "# LTDSDK text export | {lang} | {file}\n# Edit the text under a label. Keep the '@ label' lines. Tags look like {{{{Color:0000}}}} or {{{{PageBreak}}}} (ltdkit text tags lists them).\n"


def find_romfs(arg):
    if arg:
        p = Path(arg)
    else:
        state = HERE.parent / "native-test" / "build" / "state.json"
        if not WINDOWS:
            state = HERE.parent / "native-test" / "upstream" / ("build-macos" if sys.platform == "darwin" else "build-linux") / "state.json"
        if not state.is_file():
            raise SystemExit("No game files found: pass --romfs <your dumped romfs folder>.")
        p = Path(json.loads(state.read_text(encoding="utf-8"))["dump"]["romfs"])
        if not p.is_dir():
            p = state.parent / "dump" / "romfs"
    if not (p / "Mals").is_dir():
        raise SystemExit("Not a romfs folder of this game (no Mals folder): %s" % p)
    return p


def mals_path(romfs, lang):
    if lang not in LANGS:
        raise SystemExit("Unknown language %r. One of: %s" % (lang, " ".join(LANGS)))
    return Path(romfs) / "Mals" / ("%s.Product.100.sarc.zs" % lang)


def load_archive(romfs, lang):
    return sarc.Sarc.parse(zs.read(mals_path(romfs, lang)))


def project_tags(s):
    """The tags of the archive's project.msbp (empty when it has none)."""
    for name in s.names():
        if name.endswith(".msbp"):
            return msbp.parse(s.get(name))
    return []


def tag_names(s):
    return msbp.names(project_tags(s))


# ---------------------------------------------------------------- the editable text form of one MSBT
def to_text(m, lang, name):
    out = [HEADER.format(lang=lang, file=name)]
    for i, text in enumerate(m.texts):
        out.append("@ %s\n" % m.label_of(i))
        lines = text.split("\n")
        out.append("".join(("\\" + ln if ln.startswith(("@", "\\", "#")) else ln) + "\n" for ln in lines))
    return "".join(out)


def from_text(content):
    """label -> text, in file order. Lines starting with '#' before the first label are comments."""
    entries, label, lines = [], None, []
    for ln in content.split("\n"):
        if ln.startswith("@ "):
            if label is not None:
                entries.append((label, "\n".join(lines)))
            label, lines = ln[2:].strip(), []
        elif label is None:
            if ln.strip() and not ln.startswith("#"):
                raise ValueError("text before the first '@ label' line: %r" % ln[:40])
        else:
            lines.append(ln[1:] if ln.startswith("\\") else ln)
    if label is not None:
        if lines and lines[-1] == "":
            lines.pop()                         # the file's final newline
        entries.append((label, "\n".join(lines)))
    return entries


COLOUR_TOKEN = re.compile(r"\{\{(/?)Color:#([0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?)\}\}")


MESSAGE_SYSTEM = "Parameter/MessageSystem/System.ui__MessageSystem.bgyml"


def message_colours(romfs, mod, colors):
    """The colour tag's number picks an entry of MessegeColor in the message system's parameters (one entry in the game:
    the orange of {{Color:0000}}, a top / bottom gradient and a darker pair; the colour table of project.msbp is not
    used: tested 18 Dec 2026). Writes that file into the mod with an entry per custom colour, solid in that colour."""
    target = mod / "romfs" / MESSAGE_SYSTEM
    doc = byml.Document.parse(zs.read(target if target.is_file() else Path(romfs) / MESSAGE_SYSTEM))
    table = doc.root["MessegeColor"]
    for i, (r, g, b, a) in enumerate(colors):
        if i == 0:
            continue
        c = {"A": a / 255, "B": b / 255, "G": g / 255, "R": r / 255}
        c = {k: struct.unpack("<f", struct.pack("<f", v))[0] for k, v in c.items()}
        entry = {"BottomColor": dict(c), "DarkBottomColor": dict(c), "DarkTopColor": dict(c), "TopColor": dict(c)}
        while len(table) <= i:
            table.append(dict(entry))
        table[i] = entry
    write_mod_file(mod, MESSAGE_SYSTEM, doc.build())
    return MESSAGE_SYSTEM


def custom_colours(text, archive, state):
    """{{Color:#RRGGBB}} (or #RRGGBBAA) -> the game's colour tag with the index of that colour, which is added to the
    archive's message project (project.msbp) when it is new. {{Color:ffff}} still goes back to the text's colour."""
    def sub(m):
        if "table" not in state:
            name = next(n for n in archive.names() if n.endswith(".msbp"))
            state["name"], state["table"] = name, msbpcolor.ColorTable(archive.get(name))
        index = state["table"].add(msbpcolor.parse_hex(m.group(2)))
        return "{{%sColor:%s}}" % (m.group(1), struct.pack("<H", index).hex())
    return COLOUR_TOKEN.sub(sub, text)


# ---------------------------------------------------------------- commands
def cmd_find(a):
    romfs = find_romfs(a.romfs)
    s = load_archive(romfs, a.lang)
    names = tag_names(s)
    needle = a.phrase.casefold()
    hits = 0
    for name in s.names():
        if not name.endswith(".msbt"):
            continue
        m = msbt.Msbt.parse(s.get(name), names)
        for i, text in enumerate(m.texts):
            plain = msbt.TOKEN.sub("", text)
            if needle in plain.casefold():
                hits += 1
                if hits <= a.limit:
                    print("%s  @ %s\n    %s" % (name, m.label_of(i), text.replace("\n", "\n    ")))
    print("%d match%s in %s%s" % (hits, "" if hits == 1 else "es", a.lang, " (first %d shown)" % a.limit if hits > a.limit else ""))
    return 0


def cmd_tags(a):
    s = load_archive(find_romfs(a.romfs), a.lang)
    tags = project_tags(s)
    if not tags:
        raise SystemExit("This archive has no message project: use {{group.type}} numbers.")
    names = msbp.names(tags)
    print("Write a tag as {{Name}} or {{Name:hex}} (its parameter bytes), a closing tag as {{/Name}}. Numbers ({{0.3:0000}}) work too.")
    print("Parameters are bytes in order; a list parameter is one byte holding the item's number.\n")
    for t in tags:
        print("{{%s}}%s" % (names[(t.group, t.index)], " " * max(1, 34 - len(names[(t.group, t.index)]))) + t.describe())
    return 0


def cmd_export(a):
    romfs = find_romfs(a.romfs)
    s = load_archive(romfs, a.lang)
    names = tag_names(s)
    out = Path(a.out) / a.lang
    files = entries = 0
    for name in s.names():
        if not name.endswith(".msbt") or (a.match and not fnmatch.fnmatch(name, a.match)):
            continue
        m = msbt.Msbt.parse(s.get(name), names)
        target = out / (name + ".txt")
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(to_text(m, a.lang, name))
        files += 1
        entries += len(m.texts)
    if not files:
        raise SystemExit("No message file matched %r." % a.match)
    print("Exported %d message file(s), %d lines, to %s" % (files, entries, out))
    print("Edit them, keep only the files you changed if you like, then: text build %s --mod <your mod folder> --lang %s" % (a.out, a.lang))
    return 0


def text_files(folder, lang):
    """The text files of one language: those in the folder of its name, else those that are in no language's folder."""
    src = Path(folder) / lang
    if src.is_dir():
        return src, sorted(src.rglob("*.msbt.txt"))
    src = Path(folder)
    return src, [p for p in sorted(src.rglob("*.msbt.txt")) if p.relative_to(src).parts[0] not in LANGS]


def cmd_build(a):
    romfs = find_romfs(a.romfs)
    if a.lang == "all":                          # the same lines in every language (names of new things); <dir>/<language> holds translations
        there = [x for x in LANGS if text_files(a.dir, x)[1]]
        done = 1
        for lang in there:
            one = copy.copy(a)
            one.lang, one.more = lang, lang != there[-1]
            done = min(done, cmd_build(one))
        if not there:
            raise SystemExit("No *.msbt.txt files in %s." % a.dir)
        return done
    src, edited = text_files(a.dir, a.lang)
    if not edited:
        raise SystemExit("No *.msbt.txt files in %s." % src)
    # the archive as this mod has it already (lines an earlier step or command changed), else the game's: building on the
    # game's copy dropped the mod's earlier lines (found 19 Dec 2026: a second text build wiped ai clone's lines)
    s = sarc.Sarc.parse(table_current(romfs, a.mod, "Mals/" + mals_path(romfs, a.lang).name))
    names = tag_names(s)
    known = set(s.names())
    colours = {}                                 # the archive's colour table, once a custom colour is used
    changed_files, changed_lines, report = 0, 0, []
    for path in edited:
        name = path.relative_to(src).as_posix()[:-len(".txt")]
        if name not in known:
            raise SystemExit("%s: the game has no message file %s in %s." % (path, name, a.lang))
        m = msbt.Msbt.parse(s.get(name), names)
        n = 0
        for label, text in from_text(path.read_text(encoding="utf-8")):
            text = custom_colours(text, s, colours)
            try:
                index = m.index_of(label)
            except KeyError:
                try:                             # a label the game lacks: a new entry, which mods (place clone --label, code) can use
                    m.add(label, text)
                except ValueError as e:
                    raise SystemExit("%s: new label %r in %s: %s" % (path, label, name, e))
                n += 1
                report.append("  %s @ %s (new label)" % (name, label))
                continue
            try:
                if m.set_text(index, text):
                    n += 1
                    report.append("  %s @ %s" % (name, label))
            except ValueError as e:
                raise SystemExit("%s, label %s: %s" % (path, label, e))
        if n:
            s.set(name, m.build())
            changed_files += 1
            changed_lines += n
    if not changed_lines:
        print("Nothing differs from the game's text: no mod written.")
        return 1
    extra = []
    if colours:
        s.set(colours["name"], colours["table"].rebuild())
        print("Custom colours: " + ", ".join("#%02x%02x%02x%02x = {{Color:%s}}" % (c + (struct.pack("<H", i).hex(),))
                                             for i, c in enumerate(colours["table"].colors) if i))
        # (message_colours() is NOT called: a MessegeColor list longer than the game's one entry crashes the game while it
        # loads, "Prepare Thread" writing address 0x10, tested 18 Dec 2026 with 2 and 4 entries. Custom colours need a code mod.)
        raise SystemExit("Custom colours per word ({{Color:#RRGGBB}}) are not possible yet: the game's colour tag is only an on/off "
                         "switch (its number is ignored), drawn in ONE highlight colour. Use {{Color:0000}} ... {{Color:ffff}}, and change "
                         "that colour (or make it a top-to-bottom gradient) with a data mod of " + MESSAGE_SYSTEM + " (see README).")
    mod = Path(a.mod)
    rel = "Mals/" + mals_path(romfs, a.lang).name
    write_mod_file(mod, rel, s.build())
    for r in extra:
        print("Wrote %s (the text colours the game draws)" % (mod / "romfs" / r))
    print("Changed %d line(s) in %d message file(s):" % (changed_lines, changed_files))
    print("\n".join(report[:40]) + ("\n  ..." if len(report) > 40 else ""))
    if not getattr(a, "more", False):
        finish_mod(mod, romfs, a, [rel] + extra, "your .txt files")
    return 0


# ---------------------------------------------------------------- mod output shared by every build command
RESTBL_PATH = "System/Resource/ResourceSizeTable.Product.100.Nin_NX_NVN.rsizetable.zs"


def write_mod_file(mod, rel, data):
    target = Path(mod) / "romfs" / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    zs.write(target, data)
    return target


def model_growth(new, old):
    """What a model with more shapes, bones or animations needs beside its bigger file. The game sets up about 12 KB per shape (measured
    over 68 of its models); an entry that is too small crashes it while it loads (24 Dec 2026: 2 shapes more, 10 KB too little)."""
    a, b = rig.Rig(zs.read(new)), rig.Rig(zs.read(old))
    count = lambda r: (sum(len(r.shapes(m)) for m in r.models()), sum(len(r.bones(m)) for m in r.models()), len(r.animations()))
    return sum(max(0, x - y) * room for x, y, room in zip(count(a), count(b), (16384, 1024, 1024)))


def sync_restbl(mod, romfs):
    """Raises the size-table entry of every file in the mod that is bigger than the game's own, by exactly the growth (the
    game refuses a file bigger than its entry: tested 18 Dec 2026, text then shows layout placeholders). Writes the table
    stored uncompressed so the launcher can merge the tables of several mods; removes it when nothing grew."""
    root = Path(mod) / "romfs"
    target = root / RESTBL_PATH
    table = restbl.Restbl.parse(zs.read(Path(romfs) / RESTBL_PATH))
    copies = recorded_copies(mod)
    raised = []
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root).as_posix()
        if not f.is_file() or rel == RESTBL_PATH:
            continue
        entry, stock = table.get(rel), Path(romfs) / rel
        source = copies.get(rel)
        if not stock.is_file() and entry is None and source and table.get(source) is not None and (Path(romfs) / source).is_file():
            need = table.get(source) + max(0, zs.size(f) - zs.size(Path(romfs) / source))
            if rel.endswith(".bfres.zs") and zs.size(f) != zs.size(Path(romfs) / source):
                need += model_growth(f, Path(romfs) / source)
            table.set(rel, need)
            raised.append((rel, 0, need))
            continue
        if not stock.is_file() and entry is None:
            # a file the game does not have (an added actor, icon, ...): the entry of a file of the same kind next to it,
            # minus its size, plus this one's size (the game reserves a fixed overhead per kind of file)
            extra = sibling_overhead(table, Path(romfs), rel)
            if extra is not None:
                table.set(rel, zs.size(f) + extra)
                raised.append((rel, 0, zs.size(f) + extra))
            continue
        if entry is None or not stock.is_file():
            continue
        grow = max(0, zs.size(f) - zs.size(stock))
        if rel.endswith(".bfres.zs") and zs.size(f) != zs.size(stock):
            grow += model_growth(f, stock)
        if rel == moves.LIST and grow:
            grow += moves.room(f.read_bytes(), stock.read_bytes())
        if grow > 0:
            table.set(rel, entry + grow)
            raised.append((rel, entry, entry + grow))
    if (root / AI_PACK).is_file():
        # each script in the AI pack has an entry of its own: without one a new script does not start (1 Jan 2027: a dream stayed white)
        old = {name: len(data) for name, data, _ in sarc.Sarc.parse(zs.read(Path(romfs) / AI_PACK)).files}
        spare = max((table.get(name) or 0) - size for name, size in old.items())
        for name, data, _ in sarc.Sarc.parse(zs.read(root / AI_PACK)).files:
            entry = table.get(name)
            if entry is None or name in old and len(data) > old[name]:
                need = len(data) + spare if entry is None else entry + len(data) - old[name]
                table.set(name, need)
                raised.append((name, entry or 0, need))
    if raised:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_bytes(zs.store(table.build()))
        os.replace(tmp, target)
    elif target.exists():
        target.unlink()
    return raised


COPIES_FILE = ".ltdkit-copies.json"     # in the mod folder (not under romfs): {copy's romfs path: the game file it copies}


def record_copies(mod, pairs):
    """Remember which game file each copied file comes from: its size-table entry is then the original's (plus growth).
    (19 Dec 2026: a model's entry is 1.03x to 2.77x its file size, model by model; a copied supermarket model given its file size
    plus a fixed margin got 94 KB too little, and placing it crashed the game in a bump allocator that ran past its buffer.)"""
    f = Path(mod) / COPIES_FILE
    data = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    data.update(pairs)
    f.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def recorded_copies(mod):
    f = Path(mod) / COPIES_FILE
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}


def sibling_overhead(table, romfs, rel):
    folder, name = (romfs / rel).parent, rel.rsplit("/", 1)[-1]
    kind = name.split(".", 1)[1] if "." in name else ""
    if not folder.is_dir():
        return None
    seen = []                                   # the overhead varies a little (388..404 for actor packs): take the largest of a few
    for f in sorted(folder.glob("*." + kind)):
        entry = table.get(f.relative_to(romfs).as_posix())
        if entry is not None:
            seen.append(entry - zs.size(f))
            if len(seen) == 24:
                break
    return max(seen) if seen else None


def finish_mod(mod, romfs, a, written, share_what):
    mod = Path(mod)
    manifest = mod / "mod.json"
    if not manifest.exists():
        mod_id = a.id or re.sub(r"[^A-Za-z0-9_.-]", "", mod.name) or "MyMod"
        if not MOD_ID.fullmatch(mod_id):
            raise SystemExit("Choose a mod id with --id (letters, digits, _ . -).")
        manifest.write_text(json.dumps({"id": mod_id, "name": a.name or mod_id, "version": "0.1.0", "gameVersion": a.game_version,
                                        "kind": "romfs", "entryPoint": "romfs"}, indent=2) + "\n", encoding="utf-8")
    if COMPILING:                                    # (a mod with many steps: once, at the end)
        return
    for rel in written:
        print("Wrote %s" % (mod / "romfs" / rel))
    print_sizes(mod, romfs)
    print("Put the folder %s in the project's mod-kit folder, then tick it in LTDLauncher > Mods." % mod)
    print("The built files contain the game's own data: keep them local. To share the mod: ltdkit pack (a .ltdlmod holds only %s)." % share_what)


def print_sizes(mod, romfs):
    for rel, old, new in sync_restbl(mod, romfs):
        if old:
            print("Size table: %s grew, entry %d -> %d (written to the mod's own size table)" % (rel, old, new))
        else:
            print("Size table: new file %s, entry %d (written to the mod's own size table)" % (rel, new))


# ---------------------------------------------------------------- gameplay data (BYML parameter files)
BYML_SUFFIXES = (".bgyml", ".byml", ".byml.zs", ".bgyml.zs")


def byml_files(romfs, pattern=None):
    root = Path(romfs)
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root).as_posix()
        if f.is_file() and rel.endswith(BYML_SUFFIXES) and "esetb" not in rel and (not pattern or fnmatch.fnmatch(rel, pattern)):
            yield rel


def cmd_data_list(a):
    romfs = find_romfs(a.romfs)
    groups = {}
    for rel in byml_files(romfs, a.match):
        groups.setdefault(rel.rsplit("/", 1)[0] if "/" in rel else ".", []).append(rel)
    for folder, files in groups.items():
        print("%-60s %5d file(s)   e.g. %s" % (folder, len(files), files[0].rsplit("/", 1)[-1]))
    print("%d BYML file(s). Export some with: data export \"<pattern>\" --out <folder>" % sum(len(v) for v in groups.values()))
    return 0


def cmd_data_find(a):
    romfs = find_romfs(a.romfs)
    needle, hits = a.text.encode("utf-8"), 0
    for rel in byml_files(romfs, a.match):
        data = zs.read(Path(romfs) / rel)
        if needle in data:
            hits += 1
            if hits <= a.limit:
                print(rel)
    print("%d file(s) contain %r%s" % (hits, a.text, " (first %d shown)" % a.limit if hits > a.limit else ""))
    return 0


def cmd_data_export(a):
    romfs = find_romfs(a.romfs)
    files = list(byml_files(romfs, a.pattern))
    if not files:
        raise SystemExit("No BYML file matches %r (data list shows them)." % a.pattern)
    if len(files) > a.max:
        raise SystemExit("%d files match; narrow the pattern or pass --max %d." % (len(files), len(files)))
    out = Path(a.out)
    for rel in files:
        doc = byml.Document.parse(zs.read(Path(romfs) / rel))
        target = out / (rel + ".json")
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(bymljson.dumps(doc.root) + "\n")
    print("Exported %d file(s) to %s. Edit the values, then: data build %s --mod <your mod folder>" % (len(files), out, a.out))
    return 0


ROWS_SUFFIX = ".rows.json"


def apply_rows(romfs, mod, path):
    """A row patch (<anything>.rows.json) on one table of rows (RSDB/*.rstbl.byml.zs):
        {"table": "RSDB/MinigameParam.Product.100.rstbl.byml.zs",
         "change": {"<row id>": {only the fields you change}},
         "add":    [{"copy": "<row id>", "set": {"__RowId": "<new id>", ...fields that differ}}],
         "remove": ["<row id>"]}
    Rows are found by __RowId (or "key": "<field>"). The patch is laid over the table as the mod has it already (an earlier
    step of the same mod), else the game's, so a mod carries only its own rows, never the game's table."""
    try:
        spec = bymljson.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise SystemExit("%s: %s" % (path, e))
    if not isinstance(spec, dict) or not isinstance(spec.get("table"), str):
        raise SystemExit('%s: a row patch needs "table": "RSDB/<Table>.Product.100.rstbl.byml.zs".' % path)
    unknown = set(spec) - {"table", "key", "change", "add", "remove", "note"}
    if unknown:
        raise SystemExit("%s: unknown field(s) %s (table, key, change, add, remove)." % (path, ", ".join(sorted(unknown))))
    rel = spec["table"].replace("\\", "/").lstrip("/")
    if ".." in rel.split("/") or not (Path(romfs) / rel).is_file():
        raise SystemExit("%s: the game has no table %s." % (path, rel))
    doc = byml.Document.parse(table_current(romfs, mod, rel))
    rows = list(doc.root) if isinstance(doc.root, list) else None
    if not rows or not all(isinstance(r, dict) for r in rows):
        raise SystemExit("%s: %s is not a table of rows." % (path, rel))
    key = spec.get("key") or "__RowId"
    if not all(key in r for r in rows):
        raise SystemExit('%s: the rows of %s have no "%s" (set "key" to the field that names a row).' % (path, rel, key))
    ids = [r[key] for r in rows]
    was_sorted = all(isinstance(i, str) for i in ids) and [i.encode() for i in ids] == sorted(i.encode() for i in ids)
    at = {i: n for n, i in enumerate(ids)}
    report = []

    def row_of(rid, what):
        if rid not in at:
            raise SystemExit("%s: %s: %s has no row %r." % (path, what, rel, rid))
        return at[rid]

    for rid, patch in (spec.get("change") or {}).items():
        n = row_of(rid, "change")
        try:
            new = bymljson.merge(rows[n], patch)
        except ValueError as e:
            raise SystemExit("%s: change %s: %s" % (path, rid, e))
        report += ["  %s" % c for c in diff(rows[n], new, rid)]
        rows[n] = new
    for add in spec.get("add") or []:
        if not isinstance(add, dict) or "copy" not in add or not isinstance(add.get("set"), dict) or key not in add["set"]:
            raise SystemExit('%s: each "add" is {"copy": "<row id>", "set": {"%s": "<new id>", ...}}.' % (path, key))
        try:
            new = bymljson.merge(rows[row_of(add["copy"], "add")], add["set"])
        except ValueError as e:
            raise SystemExit("%s: add %s: %s" % (path, add["set"][key], e))
        if new[key] in at:
            raise SystemExit("%s: add: %s already has a row %r (change it instead)." % (path, rel, new[key]))
        at[new[key]] = len(rows)
        rows.append(new)
        report.append("  + %s (a copy of %s)" % (new[key], add["copy"]))
    gone = set()
    for rid in spec.get("remove") or []:
        row_of(rid, "remove")
        gone.add(rid)
        report.append("  - %s" % rid)
    rows = [r for r in rows if r[key] not in gone]
    if was_sorted:
        rows.sort(key=lambda r: r[key].encode())
    if rows == list(doc.root):
        print("%s: no change" % path.name)
        return None
    doc.root = rows
    write_mod_file(mod, rel, doc.build())
    print("%s: %s, %d change(s)" % (path.name, rel, len(report)))
    for line in report[:16]:
        print(line)
    if len(report) > 16:
        print("  ...")
    return rel


def cmd_data_build(a):
    romfs = find_romfs(a.romfs)
    src = Path(a.dir)
    edited = sorted(src.rglob("*.json"))
    if not edited:
        raise SystemExit("No .json files in %s." % src)
    written = []
    row_patches = [p for p in edited if p.name.endswith(ROWS_SUFFIX)]
    edited = [p for p in edited if not p.name.endswith(ROWS_SUFFIX)]
    for path in edited:
        rel = path.relative_to(src).as_posix()[:-len(".json")]
        stock = Path(romfs) / rel
        if not rel.endswith(BYML_SUFFIXES) or not stock.is_file():
            raise SystemExit("%s: the game has no BYML file %s." % (path, rel))
        doc = byml.Document.parse(zs.read(stock))
        try:
            root = bymljson.merge(doc.root, bymljson.loads(path.read_text(encoding="utf-8")))
        except ValueError as e:
            raise SystemExit("%s: %s" % (path, e))
        if root == doc.root:
            continue
        changes = diff(doc.root, root)
        doc.root = root
        try:
            data = doc.build()
        except (TypeError, ValueError, OverflowError) as e:
            raise SystemExit("%s: %s" % (path, e))
        write_mod_file(a.mod, rel, data)
        written.append(rel)
        print("%s: %d change(s)" % (rel, len(changes)))
        for c in changes[:12]:
            print("  " + c)
        if len(changes) > 12:
            print("  ...")
    for path in row_patches:                       # after whole-file edits: a row patch lays itself over those too
        rel = apply_rows(romfs, a.mod, path)
        if rel and rel not in written:
            written.append(rel)
    if not written:
        print("Nothing differs from the game's data: no mod written.")
        return 1
    finish_mod(a.mod, romfs, a, written, "your .json files")
    return 0


# ---------------------------------------------------------------- textures (BNTX in Tex/ and in the layout archives)
def tex_containers(romfs, pattern=None, mod=None):
    """Texture files of the game, and with mod also the ones only that mod has (e.g. a place look's own copies)."""
    seen, kinds = set(), (".bntx.zs", ".bntx", ".blarc.zs")
    roots = ([Path(mod) / "romfs"] if mod else []) + [Path(romfs)]
    if pattern and not set(pattern) & set("*?[\\") and ".." not in pattern and pattern.startswith(("Tex/", "Layout/", "Icon/")) \
            and pattern.endswith(kinds) and any((r / pattern).is_file() for r in roots):      # one exact file: no need to look through all of them
        yield pattern
        return
    for root in roots:
        for folder in ("Tex", "Layout", "Icon"):
            if not (root / folder).is_dir():
                continue
            for f in sorted((root / folder).rglob("*")):
                rel = f.relative_to(root).as_posix()
                if rel not in seen and rel.endswith(kinds) and (not pattern or fnmatch.fnmatch(rel, pattern)) and f.is_file():
                    seen.add(rel)
                    yield rel


def open_textures(romfs, rel, mod=None):
    """[(inner path or '', Bntx)] of a romfs file (the mod's version when it has one), plus the SARC when it is a layout archive."""
    own = Path(mod) / "romfs" / rel if mod else None
    data = zs.read(own if own is not None and own.is_file() else Path(romfs) / rel)
    if rel.endswith(".blarc.zs"):
        s = sarc.Sarc.parse(data)
        return [(n, bntx.Bntx.parse(s.get(n))) for n in s.names() if n.endswith(".bntx")], s
    return [("", bntx.Bntx.parse(data))], None


def cmd_tex_find(a):
    romfs = find_romfs(a.romfs)
    needle, hits = a.text.casefold(), 0
    for rel in tex_containers(romfs):
        if rel.endswith(".blarc.zs"):
            names = [t.name for _, b in open_textures(romfs, rel)[0] for t in b.textures]
            found = [n for n in names if needle in n.casefold()]
            if not found and needle in rel.casefold():
                found = names
        else:
            found = [rel.rsplit("/", 1)[-1]] if needle in rel.casefold() else []
        if found:
            hits += 1
            if hits <= a.limit:
                print("%s%s" % (rel, ("  ->  " + ", ".join(found[:8]) + (" ..." if len(found) > 8 else "")) if rel.endswith(".blarc.zs") else ""))
    print("%d file(s) match %r%s" % (hits, a.text, " (first %d shown)" % a.limit if hits > a.limit else ""))
    return 0


def cmd_tex_info(a):
    romfs = find_romfs(a.romfs)
    for rel in tex_containers(romfs, a.pattern):
        for inner, b in open_textures(romfs, rel)[0]:
            print(rel + (" : " + inner if inner else ""))
            for t in b.textures:
                print("  " + t.describe())
    return 0


def cmd_tex_export(a):
    romfs = find_romfs(a.romfs)
    files = list(tex_containers(romfs, a.pattern, getattr(a, "mod", None)))
    if not files:
        raise SystemExit("No texture file matches %r (tex find helps)." % a.pattern)
    if len(files) > a.max:
        raise SystemExit("%d files match; narrow the pattern or pass --max %d." % (len(files), len(files)))
    out, n, skipped = Path(a.out), 0, []
    for rel in files:
        for inner, b in open_textures(romfs, rel, getattr(a, "mod", None))[0]:
            folder = out / rel / inner if inner else out / rel
            for t in b.textures:
                if getattr(a, "name", None) and not fnmatch.fnmatchcase(t.name, a.name):
                    continue
                if not t.supported():
                    skipped.append("%s %s: %s" % (rel, t.name, t.why_not()))
                    continue
                folder.mkdir(parents=True, exist_ok=True)
                t.image().save(folder / (t.name + ".png"))
                n += 1
    print("Exported %d texture(s) to %s" % (n, out))
    for s in skipped[:10]:
        print("  skipped " + s)
    print("Edit the PNGs (same size), delete the ones you don't change, then: tex build %s --mod <your mod folder>" % a.out)
    return 0


def colour_past_edge(img, reach=6):
    """The colours of the solid part carried on under its soft edge and a little past it, the way the game's own eyes and mouths
    are stored: a paint program leaves nothing (black) there, which shows as a jagged edge once the picture is made smaller."""
    from PIL import Image
    w, h = img.size
    px = [tuple(q) for q in struct.iter_unpack("4B", img.tobytes())]
    colour = {i: p[:3] for i, p in enumerate(px) if p[3] == 255}
    ring = list(colour)
    for _ in range(reach):
        found = {}
        for i in ring:
            x, y = i % w, i // w
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                j = ny * w + nx
                if 0 <= nx < w and 0 <= ny < h and j not in colour and j not in found:
                    found[j] = colour[i]
        colour.update(found)
        ring = list(found)
    out = Image.new("RGBA", (w, h))
    out.putdata([colour.get(i, p[:3]) + (p[3],) for i, p in enumerate(px)])
    return out


def paint_small(romfs, mod, painted):
    """The game shows Tex/Lo/<model>[.NN].bntx.zs, small versions of a model's pictures, from far away and until the big ones are
    loaded. They are made from the big ones here ({name: image}). Returns the files written."""
    from PIL import Image
    files = {}
    for name, img in painted.items():
        base, _, number = name.partition(".")
        words = base.split("_")
        for n in range(len(words), 0, -1):                       # PlusShop_Building_Alb.01 -> PlusShop_Building.01, PlusShop.01
            rel = "Tex/Lo/%s%s.bntx.zs" % ("_".join(words[:n]), "." + number if number else "")
            if (Path(mod) / "romfs" / rel).is_file() or (Path(romfs) / rel).is_file():
                files.setdefault(rel, []).append((name, img))
                break
    written = []
    for rel, items in files.items():
        b, done = open_textures(romfs, rel, mod)[0][0][1], 0
        for name, img in items:
            t = next((t for t in b.textures if t.name == name), None)
            if t is None or not t.supported():
                continue
            t.replace(img.resize((t.width, t.height), Image.BOX))
            done += 1
        if done:
            write_mod_file(mod, rel, b.build())
            written.append(rel)
    return written


HOLES_FILE = ".ltdkit-holes.json"       # in the mod folder: the masks cut_holes changed


def cut_holes(romfs, mod, holes, given):
    """See-through parts painted into the picture of a mod's own clothes: cut into the mask clothes have for that (all colours share
    it). holes: {"..._Body": the see-through channel of each picture, None without any}; given: the masks the modder painted."""
    from PIL import Image, ImageChops
    f = Path(mod) / HOLES_FILE
    known = set(json.loads(f.read_text(encoding="utf-8"))) if f.is_file() else set()
    masks = {}
    for base, channels in holes.items():
        channels, rel = [c for c in channels if c is not None], "Tex/%s_Msk.bntx.zs" % base
        here = Path(mod) / "romfs" / rel
        if not here.is_file():
            if channels:
                print("%s: this piece has no cut-out mask, so the see-through parts of its picture stay solid." % base)
            continue
        if not channels and rel not in known:
            continue
        doc, source = bntx.Bntx.parse(zs.read(here)), recorded_copies(mod).get(rel)
        t = start = doc.textures[0]
        if rel in known and rel not in given and source and (Path(romfs) / source).is_file():        # built again: from the uncut one
            start = bntx.Bntx.parse(zs.read(Path(romfs) / source)).textures[0]
        if not channels and start is not t:                       # no hole left: the game's own mask, bit for bit
            t.take(start)
            write_mod_file(mod, rel, doc.build())
            masks[t.name] = t.image()
            known.discard(rel)
            print("%s: whole again" % rel)
            continue
        size = max([(t.width, t.height)] + [c.size for c in channels])
        mask = start.image().convert("RGBA").getchannel("R").resize(size)
        for c in channels:
            mask = ImageChops.darker(mask, c.resize(size))
        if size != (t.width, t.height):
            t.resize(*size)
        t.replace(Image.merge("RGBA", (mask,) * 4))
        write_mod_file(mod, rel, doc.build())
        masks[t.name] = t.image()
        (known.add if channels else known.discard)(rel)
        print("%s: %s" % (rel, "cut out where the picture is see-through" if channels else "whole again"))
    if known or f.is_file():
        f.write_text(json.dumps(sorted(known)) + "\n", encoding="utf-8")
    return masks


def cmd_tex_build(a):
    from PIL import Image
    romfs = find_romfs(a.romfs)
    src = Path(a.dir)
    pngs = sorted(src.rglob("*.png"))
    if not pngs:
        raise SystemExit("No .png files in %s." % src)
    groups = {}
    for png in pngs:
        parts = png.relative_to(src).parts
        cut = next((i for i in range(1, len(parts)) if (Path(romfs) / Path(*parts[:i])).is_file() or (Path(a.mod) / "romfs" / Path(*parts[:i])).is_file()), None)
        if cut is None:
            raise SystemExit("%s: no game texture file in its path (keep the folders tex export made)." % png)
        groups.setdefault("/".join(parts[:cut]), []).append(("/".join(parts[cut:-1]), png.stem, png))
    written, painted, holes = [], {}, {}
    for rel, items in groups.items():
        containers, archive = open_textures(romfs, rel, a.mod)
        by_inner = dict(containers)
        changed = set()
        for inner, name, png in items:
            if inner not in by_inner:
                raise SystemExit("%s: %s has no texture file %r" % (png, rel, inner))
            try:
                t = by_inner[inner].get(name)
            except KeyError:
                t = by_inner[inner].textures[0]                    # an icon copied by SDK 0.2.0 could keep the original's name: such a mod still builds
                if (Path(romfs) / rel).is_file() or len(by_inner[inner].textures) != 1 or t.name == name:
                    raise SystemExit("%s: %s has no texture %r" % (png, rel, name))
            img = Image.open(png).convert("RGBA")
            own = rel.startswith("Tex/") and not (Path(romfs) / rel).is_file()      # a picture of the mod's own copy may have any size
            piece = re.fullmatch(r"(\w*Cloth\w+)_Alb(\.\d+)?", name) if own else None
            if piece:
                seen = img.getextrema()[3][0] < 128
                holes.setdefault(piece[1], []).append(img.getchannel("A") if seen else None)
                if seen:
                    img = colour_past_edge(img)
                    img.putalpha(255)
            other_size = img.size != (t.width, t.height)
            if other_size and not (own or a.resize):
                raise SystemExit("%s: the game's picture is %d x %d, this one %d x %d. For another size on purpose: tex build --resize" % (png, t.width, t.height, *img.size))
            if not other_size and (not a.format or bntx.gfx_name(t.gfx).rsplit("_", 1)[0] == a.format.upper().replace("X", "x")) and img.tobytes() == t.image().tobytes():
                continue
            try:
                try:
                    if a.format:
                        t.reformat(a.format)
                except bntx.CannotHold as e:             # colours and reliefs together: each keeps to its kind
                    print("%s; it stays %s" % (e, bntx.gfx_name(t.gfx)))
                if other_size:
                    t.resize(*img.size)
            except ValueError as e:
                raise SystemExit("%s: %s" % (png, e))
            if rel == PARTS_PACK and t.gfx >> 8 == 0x2D and img.getextrema()[3][0] < 255:
                img = colour_past_edge(img)
            try:
                t.replace(img)
            except ValueError as e:
                raise SystemExit("%s: %s" % (png, e))
            changed.add(inner)
            if rel.startswith("Tex/") and rel.count("/") == 1:
                painted[name] = img
            print("%s%s: %s replaced (encoded as %s, %d mip level(s))" % (rel, " : " + inner if inner else "", name, bntx.gfx_name(t.gfx), t.mips))
        if not changed:
            continue
        if archive is not None:
            for inner in changed:
                archive.set(inner, by_inner[inner].build())
            data = archive.build()
        else:
            data = by_inner[""].build()
        write_mod_file(a.mod, rel, data)
        written.append(rel)
    masks = cut_holes(romfs, a.mod, holes, set(groups))
    painted.update(masks)
    written += ["Tex/%s.bntx.zs" % m for m in masks if "Tex/%s.bntx.zs" % m not in written]
    if not written:
        print("No image differs from the game's: no mod written.")
        return 1
    for name in {name for rel, items in groups.items() if rel.startswith("Tex/Lo/") for _, name, _ in items}:
        painted.pop(name, None)                                 # you painted the small one yourself
    small = paint_small(romfs, a.mod, painted)
    if small:
        print("Made the small versions, too (seen from far away): %d file(s)" % len(small))
    finish_mod(a.mod, romfs, a, written + small, "your PNG files")
    return 0


def cmd_tex_clone(a):
    """A one-texture file (an icon) under a new name, to paint: nothing of the game's is replaced."""
    romfs = find_romfs(a.romfs)
    rel = a.source.replace("\\", "/")
    if not rel.startswith(("Icon/", "Tex/")) or not rel.endswith(".bntx.zs") or ".." in rel or not (Path(romfs) / rel).is_file():
        raise SystemExit("No texture file %s (ltdkit tex find lists them; one of Icon/ or Tex/)." % a.source)
    folder, old = rel.rsplit("/", 1)[0], rel.rsplit("/", 1)[1][:-len(".bntx.zs")]
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", a.new_key):
        raise SystemExit("The new name must be letters, digits and _.")
    out = "%s/%s.bntx.zs" % (folder, a.new_key)
    if (Path(romfs) / out).exists() or (Path(a.mod) / "romfs" / out).exists():
        raise SystemExit("There is a file %s already (in the game or this mod)." % out)
    data = zs.read(Path(romfs) / rel)
    names = [t.name for t in bntx.Bntx.parse(data).textures]
    if names != [old]:
        raise SystemExit("%s holds %s, not one texture called like the file: it cannot be copied." % (rel, ", ".join(names)))
    data, ok = rename_bntx_texture(data, old, a.new_key)
    if not ok:
        raise SystemExit("%s: its texture's name could not be changed." % rel)
    write_mod_file(a.mod, out, data)
    record_copies(a.mod, {out: rel})
    print("%s is a copy of %s. Paint it: ltdkit tex export %s --mod %s --out <folder>" % (out, rel, out, a.mod))
    finish_mod(a.mod, romfs, a, [out], "the command you ran")
    return 0


# ---------------------------------------------------------------- pages of a mod's own (a new screen, filled by codemod/include/ltdpage.h)
def cmd_page_add(a):
    romfs = find_romfs(a.romfs)
    if not pages.NAME.match(a.page):
        raise SystemExit("A page's name has 3 to 24 letters and numbers and starts with a capital, e.g. WeatherPage.")
    source = layout_file(romfs, pages.OPTIONS)
    rel = source.replace(pages.OPTIONS, a.page)
    tables = {"RSDB/UIScreen.Product.100.rstbl.byml.zs": pages.screen_row, "UI/LayoutArchiveCategory.Product.100.byml.zs": pages.menu_files}
    if (romfs / rel).is_file():
        raise SystemExit("The game has a menu %s itself: give the page another name." % a.page)
    archive, inner, options = open_layout(romfs, None, source)
    page = pages.layout(options, open_layout(romfs, None, layout_file(romfs, pages.VOICE))[2], a.page)
    archive.files = sorted(([n.replace(pages.OPTIONS, a.page), page.build() if n == inner else bytes(raw), align] for n, raw, align in archive.files), key=lambda f: sarc.name_hash(f[0], archive.key))
    write_mod_file(a.mod, rel, archive.build())
    for table, add in tables.items():
        doc = byml.Document.parse(table_current(romfs, a.mod, table))
        add(doc.root, a.page)
        write_mod_file(a.mod, table, doc.build())
    print("%s: a page of your own. ltdpage.h shows it: ltd_page_init(\"%s\")" % (rel, a.page))
    finish_mod(a.mod, romfs, a, [rel, *tables], "your recipe.json")
    return 0


# ---------------------------------------------------------------- menus (BFLYT in Layout/)
def layout_file(romfs, name):
    name = name.replace("\\", "/").rsplit("/", 1)[-1].split(".")[0]
    hits = sorted((Path(romfs) / "Layout").glob(name + ".*blarc.zs"))
    if not hits:
        near = sorted({f.name.split(".")[0] for f in (Path(romfs) / "Layout").glob("*%s*" % re.sub(r"[^A-Za-z0-9_]", "", name))})
        raise SystemExit("No layout %s.%s" % (name, " Did you mean: " + ", ".join(near[:12]) if near else ""))
    return "Layout/" + hits[0].name


def open_layout(romfs, mod, rel):
    archive = sarc.Sarc.parse(table_current(romfs, mod, rel))
    inner = next(n for n in archive.names() if n.endswith(".bflyt"))
    return archive, inner, bflyt.Bflyt.parse(archive.get(inner))


def cmd_layout_show(a):
    romfs = find_romfs(a.romfs)
    rel = layout_file(romfs, a.name)
    for p in open_layout(romfs, a.mod, rel)[2].panes():
        print("%s%-*s %s  at %g, %g  size %g x %g%s" % ("  " * p.depth, max(1, 40 - 2 * p.depth), p.name, p.kind[:3], *p.place, *p.size, "" if p.visible else "  (hidden)"))
    return 0


def cmd_layout_clone(a):
    romfs = find_romfs(a.romfs)
    rel = layout_file(romfs, a.layout)
    archive, inner, layout = open_layout(romfs, a.mod, rel)
    try:
        layout.clone(a.pane, a.key, tuple(a.move or (0.0, 0.0)), False if a.hidden else None, a.code_text and a.text is None)
        if a.text is not None:
            layout.set_words(a.key, a.text, lambda name: open_layout(romfs, a.mod, layout_file(romfs, name))[2])
    except KeyError:
        raise SystemExit("%s has no piece %s (ltdkit layout show %s lists them)." % (rel, a.pane, a.layout))
    except ValueError as e:
        raise SystemExit("%s: %s" % (rel, e))
    archive.set(inner, layout.build())
    write_mod_file(a.mod, rel, archive.build())
    print("%s: %s is a copy of %s%s" % (rel, a.key, a.pane, ", hidden until a code mod shows it" if a.hidden else ""))
    finish_mod(a.mod, romfs, a, [rel], "your recipe.json")
    return 0


# ---------------------------------------------------------------- 3D models (BFRES in Model/)
def model_files(romfs, pattern, mod=None):
    """Model files by name (MiiNose03, a pattern, or the whole path), the mod's own first."""
    name = pattern.replace("\\", "/").rsplit("/", 1)[-1]
    name = name[:-len(".bfres.zs")] if name.endswith(".bfres.zs") else name
    seen = []
    for root in ([Path(mod) / "romfs"] if mod else []) + [Path(romfs)]:
        for f in sorted((root / "Model").glob(name + ".bfres.zs")) if (root / "Model").is_dir() else []:
            rel = "Model/" + f.name
            if rel not in seen:
                seen.append(rel)
    return seen


def model_data(romfs, mod, rel):
    own = Path(mod) / "romfs" / rel if mod else None
    return zs.read(own if own is not None and own.is_file() else Path(romfs) / rel)


def open_model(romfs, mod, rel):
    return bfres.Bfres.parse(model_data(romfs, mod, rel))


def cmd_model_list(a):
    romfs = find_romfs(a.romfs)
    files = model_files(romfs, a.match, a.mod)
    if len(files) > 60:
        print("%d model files match. Give a longer name to see their shapes, e.g. --match 'MiiHair*01*'." % len(files))
        print("  " + "\n  ".join(f[len("Model/"):-len(".bfres.zs")] for f in files[:60]) + "\n  ...")
        return 0
    for rel in files:
        r = rig.Rig(model_data(romfs, a.mod, rel)) if a.rig else None
        for model, shapes in open_model(romfs, a.mod, rel).models:
            print("%-28s %s" % (rel[len("Model/"):-len(".bfres.zs")], model))
            if a.rig:
                bones = r.bones(model)
                print("    bones: " + ", ".join(b[0] + (" (on %s)" % bones[b[1]][0] if b[1] >= 0 else "") for b in bones))
            for s in shapes:
                print("    %-40s %6d triangles, %6d points" % (s.name, len(s.triangles()), len(s.near()[0])))
        films = {k: v for k, v in r.animations().items() if fnmatch.fnmatchcase(k, a.animation or "*")} if r else {}
        if r and not r.models():
            print("%s (animations%s)" % (path_stem(rel), " of the Miis" if mii_films(rel) else " only"))
        for name, (_, frames, loop) in films.items():
            print("    animation %-30s %4d frames%s" % (name, frames, ", loops" if loop else ""))
    print("%d model file(s). Take one to Blender: ltdkit model export <name> --out <folder>" % len(files))
    return 0


MII_SKELETON, MII_BODY, MII_HEAD = "BodySkeleton", "BodyBaseDefault", "MiiHead00"


def mii_films(rel):
    """Files with nothing but animations of the Miis (AnimationProduct: walking, waving, dancing, ...)."""
    return path_stem(rel).startswith("Animation")


def export_films(romfs, a, rel, data, folder):
    """Animations without a model of their own: each a .glb with the Miis' skeleton, and a body and a head to see it by."""
    if not mii_films(rel):
        raise SystemExit("%s holds animations of things that are moved about as a whole, without a skeleton: not supported." % rel)
    films = [x for x in rig.Rig(data).animations() if fnmatch.fnmatchcase(x, a.animation or "*")]
    if not films or len(films) > max(a.max, 40):
        raise SystemExit("%d of its animations match. Choose with --animation, e.g. --animation 'DancePeppy*' (ltdkit model list --match %s --rig shows them%s)." % (len(films), path_stem(rel), "; more than 40 at once: --max %d" % len(films) if films else ""))
    look = lambda name: zs.read(Path(romfs) / "Model" / (name + ".bfres.zs"))
    head = next(s for s in rig.Rig(look(MII_HEAD)).shapes(MII_HEAD) if s.startswith("Head"))
    wear = [(look(MII_BODY), MII_BODY, None, None), (look(MII_HEAD), MII_HEAD, head, "Head")]
    for name in films:
        raw, _ = gltf.to_glb(look(MII_SKELETON), MII_SKELETON, "LTDSDK", data, (name,), wear)
        (folder / (name + ".glb")).write_bytes(raw)
        print("%s: %d frames" % (folder / (name + ".glb"), rig.Rig(data).animations()[name][1]))
    return len(films)


def cmd_model_export(a):
    romfs = find_romfs(a.romfs)
    files = model_files(romfs, a.name, a.mod)
    if not files:
        raise SystemExit("No model %r (ltdkit model list --match '*...*' finds them)." % a.name)
    if len(files) > a.max:
        raise SystemExit("%d models match; narrow the name or pass --max %d." % (len(files), len(files)))
    n = 0
    for rel in files:
        folder = Path(a.out) / rel
        folder.mkdir(parents=True, exist_ok=True)
        if a.rig:
            data = model_data(romfs, a.mod, rel)
            if not rig.Rig(data).models():
                n += export_films(romfs, a, rel, data, folder)
                continue
            for model in rig.Rig(data).models():
                raw, films = gltf.to_glb(data, model, "LTDSDK")
                (folder / (model + ".glb")).write_bytes(raw)
                print("%s: %d bone(s), %d shape(s), %s" % (folder / (model + ".glb"), len(rig.Rig(data).bones(model)), len(rig.Rig(data).shapes(model)),
                                                          "animations: " + ", ".join(films) if films else "no animations"))
                n += 1
            continue
        for model, shapes in open_model(romfs, a.mod, rel).models:
            (folder / (model + ".obj")).write_text(bfres.to_obj({s.name: s.placed() for s in shapes}, "%s, made from the game's files: keep the object names" % model), encoding="utf-8")
            print("%s: %s" % (folder / (model + ".obj"), ", ".join("%s (%d triangles)" % (s.name, len(s.triangles())) for s in shapes)))
            n += 1
    if a.rig:
        print("%d .glb file(s). In Blender set Output > Frame Rate to 30, import (glTF 2.0), change it, export as glTF Binary over the same file, then:" % n)
    else:
        print("%d OBJ file(s). Change them in Blender, keep the object names and the folders, delete the files you don't change, then:" % n)
    print("  ltdkit model build %s --mod <your mod folder>" % a.out)
    return 0


def same_mesh(a, b):
    """Two meshes of the same points and triangles, whatever their order (Blender writes them in another one). The numbers in an
    OBJ file are rounded, so points are matched by place, not by sorting them."""
    if len(a[3]) != len(b[3]) or (a[2] is None) != (b[2] is None):
        return False
    size = max(max(abs(x) for x in p) for p in a[0])
    near = bfres.nearest(a[0], b[0])
    if any(math.dist(a[0][n], p) > 3e-5 * max(1.0, size) for n, p in zip(near, b[0])):
        return False
    place, first = {}, []                                     # points in one place (a seam of the picture) count as one
    for n, m in enumerate(bfres.nearest(a[0], a[0])):
        first.append(place.setdefault(tuple(round(x, 4) for x in a[0][m]), n))
    left = {}

    def corners(mesh, ids):
        for t in mesh[3]:
            turns = [t[k:] + t[:k] for k in range(3)]
            t = min(turns, key=lambda t: [ids[i] for i in t])
            yield tuple(ids[i] for i in t), [(mesh[1][i] if mesh[1] else None, mesh[2][i] if mesh[2] else ()) for i in t]

    for key, looks in corners(a, first):
        left.setdefault(key, []).append(looks)
    alike = lambda s, t: all((p is None or q is None or math.dist(p, q) < 0.1) and all(abs(x - y) < 3e-4 * max(1.0, abs(x)) for x, y in zip(u, v)) for (p, u), (q, v) in zip(s, t))      # the game keeps them in half precision
    for key, looks in corners(b, [first[n] for n in near]):
        hit = next((k for k, x in enumerate(left.get(key, ())) if alike(x, looks)), None)
        if hit is None:
            return False
        left[key].pop(hit)
    return True


def changed_shapes(romfs, base, folder, like=None):
    """The OBJ files of a folder against the models they came from: [(model file's path, Bfres, model, {shape: mesh})], changed shapes only.
    base: the mod whose models are used; like: (for pack) the game file a mod's copy was made from."""
    out, open_files = [], {}
    objs = sorted(Path(folder).rglob("*.obj"))
    for path in objs:
        parts = path.relative_to(folder).parts
        rel = "/".join(parts[:-1])
        if not rel.endswith(".bfres.zs") or not ((Path(romfs) / rel).is_file() or (Path(base) / "romfs" / rel).is_file()):
            raise SystemExit("%s: no model file in its path (keep the folders model export made)." % path)
        source = (like or {}).get(rel, rel) if like is not None else rel
        if rel not in open_files:
            open_files[rel] = open_model(romfs, None if like is not None and (Path(romfs) / source).is_file() else base, source)
        file = open_files[rel]
        position = [m for m, _ in file.models]
        name = path.stem
        if name not in position and source != rel:                  # a copy's model has the copy's name
            old, new = path_stem(source), path_stem(rel)
            name = old + name[len(new):] if name.startswith(new) else name
        if name not in position:
            raise SystemExit("%s: %s has no model %s (it has %s)." % (path, rel, path.stem, ", ".join(position)))
        shapes = {s.name: s for s in dict(file.models)[name]}
        if source != rel:                                          # and so have the shapes that are named after the model
            old, new = path_stem(source), path_stem(rel)
            shapes = {new + n[len(old):] if n == old or n.startswith((old + "_", old + ".")) else n: s for n, s in shapes.items()}
        try:
            objects = bfres.from_obj(path.read_text(encoding="utf-8", errors="replace"))
        except ValueError as e:
            raise SystemExit("%s: %s" % (path, e))
        found, seen = {}, set()
        for o, mesh in objects.items():
            # Blender may add the mesh's name or .001 after the object's
            hit = [s for s in shapes if o == s or o.startswith((s + "_", s + "."))] or (list(shapes) if len(shapes) == 1 and len(objects) == 1 else [])
            if not hit:
                raise SystemExit("%s: the object %r is none of the model's shapes: %s. Join it to one of them (Ctrl+J in Blender) or give it that name." % (path, o, ", ".join(shapes)))
            s = max(hit, key=len)
            if s in seen:
                raise SystemExit("%s: two objects for the shape %s: join them (Ctrl+J in Blender)." % (path, s))
            seen.add(s)
            if not same_mesh(mesh, shapes[s].placed()):
                found[s] = mesh
        out.append((rel, file, name, found, path))
    if not objs and not any(Path(folder).rglob("*.glb")):
        raise SystemExit("No .obj or .glb files in %s." % folder)
    return out


def changed_rigs(romfs, base, folder, like=None):
    """The .glb files of a folder against the models they came from: (model file's path, model, gltf.Changes, .glb file). like: as above."""
    films = {}                                             # files with animations of the Miis: each opened once
    for path in sorted(Path(folder).rglob("*.glb")):
        rel, name = "/".join(path.relative_to(folder).parts[:-1]), path.stem
        if not rel.endswith(".bfres.zs") or not ((Path(romfs) / rel).is_file() or (Path(base) / "romfs" / rel).is_file()):
            raise SystemExit("%s: no model file in its path (keep the folders model export made)." % path)
        source = (like or {}).get(rel, rel)
        if rel in films:
            data = None
        elif like is not None and (Path(romfs) / source).is_file():
            data = zs.read(Path(romfs) / source)
            if source != rel:
                data = rename_look(data, path_stem(source), path_stem(rel))
        else:
            data = model_data(romfs, base, rel)
        models = rig.Rig(data).models() if data else []
        if not models and mii_films(rel):                  # an animation of the Miis: the file's name is its name
            if rel not in films:
                films[rel] = rig.Rig(data), zs.read(Path(romfs) / "Model" / (MII_SKELETON + ".bfres.zs"))
            try:
                yield rel, name, gltf.Changes(films[rel][1], MII_SKELETON, gltf.Scene(path.read_bytes()), same_mesh, films[rel][0], name), path
            except (ValueError, KeyError, IndexError, struct.error) as e:
                raise SystemExit("%s: %s" % (path, e if isinstance(e, ValueError) else "this .glb file is damaged (%r)" % e))
            continue
        if name not in models:
            raise SystemExit("%s: %s has no model %s (it has %s)." % (path, rel, name, ", ".join(models)))
        try:
            yield rel, name, gltf.Changes(data, name, gltf.Scene(path.read_bytes()), same_mesh), path
        except (ValueError, KeyError, IndexError, struct.error) as e:
            raise SystemExit("%s: %s" % (path, e if isinstance(e, ValueError) else "this .glb file is damaged (%r)" % e))


def fit_face(romfs, mod, rel, file, model, meshes):
    """The eyes and the mouth are drawn on a sheet just in front of the head (Mask). It follows a new head, unless the modder gave
    the sheet a shape too. Worked out from the game's own head every time, so building twice gives the same."""
    part = lambda shapes: {s.name.split("__")[0]: s for s in shapes}
    here, source = part(dict(file.models)[model]), recorded_copies(mod).get(rel, rel)
    if not {"Head", "Mask"} <= set(here) or not {here["Head"].name, here["Mask"].name} & set(meshes) or not (Path(romfs) / source).is_file():
        return
    head, sheet = here["Head"], here["Mask"]
    game = part(open_model(romfs, None, source).models[[m for m, _ in file.models].index(model)][1])
    game = {k: game[k].placed() for k in ("Head", "Mask")}
    now, own = meshes.get(head.name) or head.placed(), meshes.pop(sheet.name, None)
    if own is not None and not same_mesh(own, game["Mask"]):
        meshes[sheet.name] = own
        if bfres.covered(own, now):
            print("  Note: %s covers part of %s, so an eye or the mouth may be hidden. Move %s further to the front." % (head.name, sheet.name, sheet.name))
        return
    fitted = game["Mask"] if same_mesh(now, game["Head"]) else bfres.follow(game["Mask"], game["Head"], now)
    if not same_mesh(fitted, sheet.placed()):
        meshes[sheet.name] = fitted
        print("%s: the eyes and the mouth (%s) follow the new head" % (model, sheet.name))


def cmd_model_build(a):
    romfs = Path(find_romfs(a.romfs))
    done, written, still, films = {}, [], {}, {}
    for rel, file, model, meshes, path in changed_shapes(romfs, a.mod, a.dir):
        fit_face(romfs, a.mod, rel, file, model, meshes)
        for name, mesh in meshes.items():
            s = next(s for s in dict(file.models)[model] if s.name == name)
            size = lambda pts: max(max(p[c] for p in pts) - min(p[c] for p in pts) for c in range(3))
            before, now = size(s.near()[0]), size(mesh[0])
            try:
                s.replace_placed(*mesh)
            except ValueError as e:
                raise SystemExit("%s: %s" % (path, e))
            print("%s: %s has a new shape: %d triangles, %d points" % (model, name, len(mesh[3]), len(mesh[0])))
            if not before / 8 < now < before * 8:
                print("  Note: it is %.3g big and the original %.3g. If that is not what you want, export from Blender with scale 1." % (now, before))
            if len(mesh[3]) > 12000:
                print("  Note: that is a lot for one part; every Mii that wears it is drawn with all of them, near or far.")
            done[rel] = file
            still.setdefault(path_stem(rel), set()).add(model)
    for rel, file in done.items():
        write_mod_file(a.mod, rel, file.build())
        written.append(rel)
    for rel, model, c, path in changed_rigs(romfs, a.mod, a.dir):
        if not c.any():
            continue
        try:
            if c.source:                                   # all animations of a file, then the file
                c.film(c.source, a.once or ())
                films[rel] = c.source
            else:
                write_mod_file(a.mod, rel, c.apply(a.once or ()))
        except ValueError as e:
            raise SystemExit("%s: %s" % (path, e))
        written += [rel] if rel not in written else []
        if c.new:
            print("%s: new bone(s) %s" % (model, ", ".join("%s (on %s)" % (n, c.bones[up][0]) for n, up, _ in c.new)))
        for name, (p, held) in c.shapes.items():
            print("%s: %s %s: %d triangles, %d points, on %s" % (model, name, "is new" if name in c.added else "has a new shape", len(p.triangles), len(p.positions),
                                                              ", ".join(sorted({c.bones[b][0] for h in held for b, _ in h}))))
            if name not in c.added:
                still.setdefault(path_stem(rel), set()).add(model)
        for name, (frames, loop, _, new) in c.animations.items():
            print("%s: animation %s %s: %d frames (%.1f seconds)%s" % (model, name, "is new" if new else "has changed", frames, frames / rig.FPS, ", loops" if loop and name not in (a.once or ()) else ""))
    for rel, film in films.items():
        write_mod_file(a.mod, rel, film.build())
    if not written:
        print("Nothing differs from the model in use: nothing written.")
        return 1
    for rel in written:
        if rel in films:
            print("Note: a changed animation is the same for every Mii. A .glb file with a new name adds an animation instead.")
        elif (romfs / rel).is_file():
            print("Note: %s is the game's own model, so this changes it for everything that uses it. To add a new one instead, copy it first (ltdkit part clone, cloth clone or place look)." % rel)
    # what swings: the physics move bones, so a new shape swings when it hangs on them
    units = []
    for table, fields in (("RSDB/ClothModelParam.Product.100.rstbl.byml.zs", ("ModelUnit",)), (PARTS_TABLE, ("ModelUnit", "ModelUnitForHat"))):
        if (Path(a.mod) / "romfs" / table).is_file():
            units += [r[f] for r in table_look(Path(a.mod) / "romfs" / table).root for f in fields if isinstance(r.get(f), dict) and r[f].get("PhivePhcl")]
    for name in sorted(still):
        unit = next((u for u in units if path_stem(u["Fmdb"]) == name), None)
        physics = romfs / "Phive/Cloth" / (path_stem(unit["PhivePhcl"]) + ".Nin_NX_NVN.bphcl") if unit else None
        if physics is None or not physics.is_file():
            continue
        data, r = physics.read_bytes(), rig.Rig(model_data(romfs, a.mod, "Model/%s.bfres.zs" % name))
        names = [b[0] for b in r.bones(r.models()[0])]
        moved = [b for b in names if b.encode() + b"\0" in data and not re.match(r"Skl_|Spine|Neck|Hip|Waist$|Root|Head$|Head_|Z_|Headwear_Root", b)]
        used = {names[i] for s in bfres.Bfres.parse(r.build()).shapes() for h in s.held() for i, _ in h}
        swing = [b for b in moved if b in used]
        print("%s: %s" % (name, "swings where it hangs on %s." % ", ".join(swing) if swing else "does not swing: nothing hangs on %s (weight points to it in Blender, ltdkit model export --rig)." % ", ".join(moved)))
    finish_mod(a.mod, romfs, a, written, "the files you made in Blender")
    return 0


# ---------------------------------------------------------------- sounds (BWAV: streams for music and ambience, short ones in BARS archives)
def stream_files(romfs, pattern=None):
    root = Path(romfs) / "Sound" / "Resource" / "Stream"
    for f in sorted(root.glob("*.bwav")):
        rel = f.relative_to(Path(romfs)).as_posix()
        if not pattern or fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(f.name, pattern) or fnmatch.fnmatch(f.stem, pattern):
            yield rel


def sound_archives(romfs):
    return ["Sound/Resource/" + f.name for f in sorted((Path(romfs) / "Sound" / "Resource").glob("*.bars.zs"))]


def short_sounds(romfs, pattern=None):
    """(archive, name, BWAV) of the short sounds; an archive's beginnings of streams are left out."""
    for rel in sound_archives(romfs):
        b = bars.Bars.parse(zs.read(Path(romfs) / rel))
        for s in sorted(b.sounds, key=lambda s: s.name):
            wave = b.wave(s.name)
            if wave is not None and not bars.is_head(wave) and (not pattern or fnmatch.fnmatch(s.name, pattern) or fnmatch.fnmatch(s.name + ".bwav", pattern)):
                yield rel, s.name, wave


def cmd_sound_list(a):
    romfs = find_romfs(a.romfs)
    n = m = 0
    for rel in stream_files(romfs, a.match):
        with open(Path(romfs) / rel, "rb") as f:
            head = f.read(0x10 + 0x4C * 8)
        try:
            print("%-56s %s" % (rel.rsplit("/", 1)[-1], bwav.Bwav.parse(head).describe()))
        except ValueError as e:
            print("%-56s (%s)" % (rel.rsplit("/", 1)[-1], e))
        n += 1
    for rel, name, wave in short_sounds(romfs, a.match):
        print("%-56s %s  (short, %s)" % (name, bwav.Bwav.parse(wave).describe(), rel.rsplit("/", 1)[-1].split(".")[0]))
        m += 1
    print("%d stream file(s) in Sound/Resource/Stream, %d short sound(s)" % (n, m))
    return 0


def write_wav(target, b):
    import wave
    chans = b.decode()
    target.parent.mkdir(parents=True, exist_ok=True)
    inter = array.array("h", bytes(2 * len(chans) * len(chans[0])))
    for i, c in enumerate(chans):
        inter[i::len(chans)] = c
    with wave.open(str(target), "wb") as w:
        w.setnchannels(len(chans)); w.setsampwidth(2); w.setframerate(b.rate)
        w.writeframes(inter.tobytes())


def cmd_sound_export(a):
    romfs = find_romfs(a.romfs)
    found = [(rel, None) for rel in stream_files(romfs, a.pattern)] + [("%s/%s.bwav" % (rel, name), wave) for rel, name, wave in short_sounds(romfs, a.pattern)]
    if not found:
        raise SystemExit("No sound matches %r (sound list shows them)." % a.pattern)
    if len(found) > a.max:
        raise SystemExit("%d sounds match; narrow the pattern or pass --max %d." % (len(found), len(found)))
    for rel, wave in found:
        b = bwav.Bwav.parse(wave if wave is not None else (Path(romfs) / rel).read_bytes())
        target = Path(a.out) / (rel + ".wav")
        write_wav(target, b)
        print("%s  %s" % (target, b.describe()))
    print("Replace the WAVs (16-bit PCM, any rate and length), then: sound build %s --mod <your mod folder>" % a.out)
    return 0


SOUND_TYPES = (".wav", ".opus")


def sound_files(folder):
    """[(file, the game's sound it replaces)] of a mod's sound folder: X.bwav.wav, or X.bwav.opus (packed)."""
    found = {}
    for p in sorted(Path(folder).rglob("*.bwav.*")):
        rel = p.relative_to(folder).as_posix()
        if p.suffix in SOUND_TYPES and rel[:-len(p.suffix)].endswith(".bwav"):
            other = found.setdefault(rel[:-len(p.suffix)], p)
            if other != p:
                raise SystemExit("%s and %s replace the same sound: keep one of them." % (other, p))
    return [(p, rel) for rel, p in sorted(found.items())]


def read_sound(path, b):
    """(channels, own rate, loop) of a WAV or Opus file, the channels and the loop as the game's sound b needs them."""
    if Path(path).suffix != ".opus":
        return (*read_wav(path, b), None)
    try:
        chans, loop = opus.read(Path(path).read_bytes())
    except ValueError as e:
        raise SystemExit("%s: %s." % (path, e))
    chans = fit_channels(chans, len(b.channels))
    if b.rate != opus.RATE:
        chans = [bwav.resample(c, opus.RATE, b.rate) for c in chans]
        loop = loop and (loop[0] * b.rate // opus.RATE, min(loop[1] * b.rate // opus.RATE, len(chans[0])))
    return chans, opus.RATE, loop


def fit_channels(chans, want):
    """Mono -> both sides, stereo -> mixed down."""
    nch = len(chans)
    if nch == want:
        return chans
    return [chans[0]] * want if nch == 1 else [array.array("h", (sum(s) // nch for s in zip(*chans)))] * want if want == 1 else chans[:want]


def read_wav(path, b):
    """A WAV's channels at the rate and with the number of channels of the game's sound b, and the WAV's own rate."""
    import wave
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2 or w.getcomptype() != "NONE":
            raise SystemExit("%s: save it as 16-bit PCM WAV." % path)
        nch, rate = w.getnchannels(), w.getframerate()
        pcm = array.array("h")
        pcm.frombytes(w.readframes(w.getnframes()))
    if not len(pcm):
        raise SystemExit("%s: there is no sound in it." % path)
    chans = fit_channels([pcm[i::nch] for i in range(nch)], len(b.channels))
    return [bwav.resample(c, rate, b.rate) for c in chans], rate


def game_sound(romfs, rel, archives):
    """The game's BWAV for a WAV's place: Sound/Resource/Stream/X.bwav, or Sound/Resource/Y.bars.zs/X.bwav. None: there is none."""
    folder, _, name = rel.rpartition("/")
    if not folder.endswith(".bars.zs"):
        path = Path(romfs) / rel
        return path.read_bytes() if path.is_file() else None
    if not (Path(romfs) / folder).is_file():
        return None
    if folder not in archives:
        archives[folder] = bars.Bars.parse(zs.read(Path(romfs) / folder))
    try:
        wave = archives[folder].wave(name[:-len(".bwav")])
    except KeyError:
        return None
    return None if bars.is_head(wave) else wave


def side_by_side(items, work, most=4):
    """work(item) of each item, in their order, several at once (the C helpers leave the other processors to the others)."""
    n = max(1, min(most, os.cpu_count() or 1))
    with concurrent.futures.ThreadPoolExecutor(n) as pool:
        waiting = []
        for item in items:
            waiting.append(pool.submit(work, item))
            if len(waiting) > n:
                yield waiting.pop(0).result()
        while waiting:
            yield waiting.pop(0).result()


def cmd_sound_build(a):
    romfs = find_romfs(a.romfs)
    src = Path(a.dir)
    sounds = sound_files(src)
    if not sounds:
        raise SystemExit("No *.bwav.wav or *.bwav.opus files in %s (keep the names sound export made)." % src)
    written, game, ours = [], {}, {}

    def archive(rel):                                         # this mod's version, when it has one already
        if rel not in ours:
            path = Path(a.mod) / "romfs" / rel
            ours[rel] = bars.Bars.parse(zs.read(path if path.is_file() else Path(romfs) / rel))
        return ours[rel]
    changed = set()

    def stocks():
        for path, rel in sounds:
            stock = game_sound(romfs, rel, game)
            if stock is None:
                raise SystemExit("%s: the game has no %s." % (path, rel))
            yield path, rel, bwav.Bwav.parse(stock)

    def convert(job):
        path, rel, b = job
        chans, rate, loop = read_sound(path, b)
        before = b.decode()
        if list(chans) == before:
            return rel, b, chans, rate, before, None
        if a.loop:
            start, end = (int(float(x) * b.rate) for x in a.loop)
            loop = (start, min(end, len(chans[0])))
        return rel, b, chans, rate, before, bwav.with_adpcm(b, chans, b.rate, loop)
    for rel, b, chans, rate, before, data in side_by_side(stocks(), convert):
        if data is None:
            continue
        folder, _, name = rel.rpartition("/")
        name = name[:-len(".bwav")]
        if folder.endswith(".bars.zs"):
            archive(folder).replace(name, data)
            archive(folder).describe(name, before, chans)
            changed.add(folder)
        else:
            target = Path(a.mod) / "romfs" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            written.append(rel)
            for other in sound_archives(romfs):               # its beginning, which the game plays while it opens the stream
                if any(s.name == name for s in archive(other).sounds):
                    archive(other).replace(name, bars.head_of(data, archive(other).wave(name)))
                    archive(other).describe(name, before, chans)
                    changed.add(other)
        print("%s: %.1f s -> %.1f s, %d ch, %d Hz DSP-ADPCM%s" % (rel, b.samples / b.rate, len(chans[0]) / b.rate, len(chans), b.rate,
                                                       "" if rate == b.rate else " (resampled from %d Hz)" % rate))
    for rel in sorted(changed):
        write_mod_file(a.mod, rel, ours[rel].build())
        written.append(rel)
    if not written:
        print("No WAV differs from the game's sound: no mod written.")
        return 1
    finish_mod(a.mod, romfs, a, written, "your WAV files (if they are yours to share)")
    return 0


def cmd_sound_pack(a):
    romfs, src, out, game = find_romfs(a.romfs), Path(a.dir), Path(a.out), {}
    sounds = sound_files(src)
    if not sounds:
        raise SystemExit("No *.bwav.wav files in %s (keep the names sound export made)." % src)
    if out.resolve() == src.resolve():
        raise SystemExit("--out must be another folder: your WAVs stay as they are.")
    before = after = 0
    for path, rel in sounds:
        stock = game_sound(romfs, rel, game)
        if stock is None:
            raise SystemExit("%s: the game has no %s." % (path, rel))
        b, data, kind = bwav.Bwav.parse(stock), path.read_bytes(), path.suffix
        if kind == ".wav" and "/Stream/" in "/" + rel:         # the short sounds are small anyway and stay exact
            chans, rate = read_wav(path, b)
            if [list(c) for c in chans] == [list(c) for c in b.decode()]:
                print("%s: not changed, left out" % rel)
                continue
            loop = tuple(int(float(x) * b.rate) for x in a.loop) if a.loop else None
            if b.rate != opus.RATE:
                chans, loop = [bwav.resample(c, b.rate, opus.RATE) for c in chans], loop and tuple(x * opus.RATE // b.rate for x in loop)
            if loop:
                loop = loop[0], min(loop[1], len(chans[0]))
                if not 0 <= loop[0] < loop[1]:
                    raise SystemExit("%s: the loop is not inside the sound." % path)
            data, kind = opus.write(chans, loop, a.kbps), ".opus"
        target = out / (rel + kind)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        before, after = before + path.stat().st_size, after + len(data)
        print("%s: %.1f -> %.1f MB" % (target.relative_to(out).as_posix(), path.stat().st_size / 1e6, len(data) / 1e6))
    print("Together %.1f -> %.1f MB. Put them into your mod's sound folder in place of the WAVs. They need LTDLauncher 0.3.2 or newer." % (before / 1e6, after / 1e6))
    return 0


# ---------------------------------------------------------------- Miis (Mii.sav)
APPEARANCE = 0x881CA27A        # 70 x 152 bytes: create id (16), the Mii's own name (UTF-16), its face and body
NAME_FIELDS = (0x2499BFDA, 0x3A5EDA05)     # 70 x WString32 / WString64: the names shown in the game (found with a test Mii)


def load_fields(romfs):
    return gamedata.FieldList(byml.Document.parse(zs.read(Path(romfs) / "GameData" / "GameDataList.Product.100.byml.zs")).root)


def mii_save_path(profile):
    p = Path(profile)
    for cand in (p / "save" / "Mii.sav", p / "Mii.sav", p):
        if cand.is_file() and cand.name == "Mii.sav":
            return cand
    raise SystemExit("No Mii.sav in %s (give the profile folder that holds save\\Mii.sav)." % profile)


def game_running():
    import subprocess
    if not WINDOWS:
        for f in Path("/proc").glob("[0-9]*/comm"):
            try:
                if f.read_text().strip() == "tomodachi_nativ":      # (Linux keeps 15 letters of a program's name)
                    return True
            except OSError:
                pass
        return False
    r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace")
    return any(n in r.stdout.lower() for n in ("tomodachi_play.exe", "tomodachi_fixes.exe", "tomodachi_native.exe"))


def mii_name(save, slot):
    for h in NAME_FIELDS:
        if h in save.table:
            s = save.get_slot(h, slot).decode("utf-16-le", "replace").split("\0")[0]
            if s:
                return s
    rec = save.get_slot(APPEARANCE, slot)
    return rec[16:40].decode("utf-16-le", "replace").split("\0")[0]


def used_slots(save):
    return [s for s in range(gamedata.SLOTS) if any(save.get_slot(APPEARANCE, s)[:16])]


def open_mii_save(a):
    path = mii_save_path(a.profile)
    return path, gamedata.Save(path.read_bytes(), load_fields(find_romfs(a.romfs)))


class IslandSave:
    """A profile's save opened for editing. write() refuses while the game runs, keeps a copy of the whole save first
    (save-backups/<why>-<time>, the last 10 of each kind; Profile > Manage > Restore puts one back), then replaces the files."""
    KEEP = 10

    def __init__(self, a):
        self.path = mii_save_path(a.profile)
        self.folder = self.path.parent
        fields = load_fields(find_romfs(a.romfs))
        self.mii = gamedata.Save(self.path.read_bytes(), fields)
        p = self.folder / "Player.sav"
        if not p.is_file():
            raise SystemExit("No Player.sav beside %s." % self.path)
        self.player = gamedata.Save(p.read_bytes(), fields)

    def write(self, why, files=None):
        import datetime
        if game_running():
            raise SystemExit("The game is running: close it first (it would overwrite the change).")
        if self.folder.name != "save":
            raise SystemExit("Give the profile folder that holds the save folder.")
        backups = self.folder.parent / "save-backups"
        backups.mkdir(exist_ok=True)
        stamp = why + "-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = next(b for b in (backups / (stamp + end) for end in ("", *("-%d" % i for i in range(2, 100)))) if not b.exists())
        shutil.copytree(self.folder, backup)
        new = {self.folder / "Ugc" / n: b for n, b in (files or {}).items()}
        for name, save in (("Player.sav", self.player), ("Mii.sav", self.mii)):
            data = save.build()
            if data != (self.folder / name).read_bytes():
                new[self.folder / name] = data
        for target, data in new.items():                      # everything is on the disk before the first file is replaced
            target.parent.mkdir(exist_ok=True)
            target.with_name(target.name + ".tmp").write_bytes(data)
        for target in new:
            os.replace(target.with_name(target.name + ".tmp"), target)
        for old in sorted(backups.glob(why + "-*"), reverse=True)[self.KEEP:]:
            if (old / "Mii.sav").is_file():
                shutil.rmtree(old)
        print("Saved (backup of the save from before: %s)" % backup)


def write_mii_save(path, save):
    import datetime
    if game_running():
        raise SystemExit("The game is running: close it first (it would overwrite the change).")
    backups = path.parent.parent / "save-backups"            # beside the save folder: the game's folder keeps its 3 files
    backups.mkdir(exist_ok=True)
    backup = backups / ("Mii.sav." + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(path, backup)
    tmp = path.with_name("Mii.sav.tmp")
    tmp.write_bytes(save.build())
    os.replace(tmp, path)
    print("Saved %s (backup: %s)" % (path, backup))

def cmd_mii_list(a):
    path, save = open_mii_save(a)
    slots = used_slots(save)
    rows = [{"slot": s, "name": mii_name(save, s), "id": save.get_slot(APPEARANCE, s)[:16].hex()} for s in slots]
    if a.json:
        print(json.dumps({"save": str(path), "slots": gamedata.SLOTS, "miis": rows}, ensure_ascii=False))
        return 0
    for r in rows:
        print("slot %2d  %-24s id %s" % (r["slot"], r["name"], r["id"]))
    print("%d Mii(s), %d free slot(s) in %s" % (len(rows), gamedata.SLOTS - len(rows), path))
    return 0


def cmd_mii_export(a):
    path, save = open_mii_save(a)
    if a.slot not in used_slots(save):
        raise SystemExit("Slot %d holds no Mii." % a.slot)
    m = miifile.Mii.from_save(save, path.parent / "Ugc", a.slot)
    target = Path(a.out)
    m.free_parts = miilook.words_of(mii_extras(path, m.look))
    target.write_bytes(m.ltd() if target.suffix.lower() == ".ltd" else m.ltdmii(save.slot_record(a.slot)))
    print("Exported %s (slot %d%s) to %s" % (mii_name(save, a.slot), a.slot, ", with face paint" if m.paint else "", target))
    return 0


def read_mii_file(file):
    try:
        return miifile.Mii.read(file)
    except (ValueError, OSError) as e:
        raise SystemExit("%s" % e)


def cmd_mii_info(a):
    m = read_mii_file(a.file)
    row = {"name": m.name or Path(a.file).stem, "details": bool(m.details), "face_paint": bool(m.paint)}
    print(json.dumps(row, ensure_ascii=False) if a.json else "%(name)s  details: %(details)s  face paint: %(face_paint)s" % row)
    return 0


def with_free_parts(path, look, words):
    """The look with the extras of a Mii file (the words of free-mii-parts.txt), which go into this island's file."""
    extras = miilook.read_words(words)
    return miilook.with_ticket(look, miilook.add_line(mii_extras_file(path), extras))


def cmd_mii_replace(a):
    m = read_mii_file(a.file)
    island = IslandSave(a)
    if a.slot not in used_slots(island.mii):
        raise SystemExit("Slot %d holds no Mii to replace." % a.slot)
    before = mii_name(island.mii, a.slot)
    try:
        files = miifile.replace(island.mii, island.player, a.slot, m)
    except ValueError as e:
        raise SystemExit("%s Nothing was changed." % e)
    look = island.mii.get_slot(APPEARANCE, a.slot)
    island.mii.set_slot(APPEARANCE, a.slot, with_free_parts(island.path, look, m.free_parts))
    island.write("before-mii", files)
    print("%s is now %s (home, friends and level kept)." % (before, mii_name(island.mii, a.slot)))
    return 0


def show_values(rows, as_json):
    if as_json:
        print(json.dumps({"values": rows}, ensure_ascii=False))
        return
    for r in rows:
        limits = " / ".join(k for k, _ in r["choices"]) if r["kind"] == "enum" else "up to %d letters" % r["max"] if r["kind"] == "text" else "%d to %d" % (r["min"], r["max"])
        print("%-14s %-24s (%s: %s)" % (r["key"], r["value"], r["label"], limits))


def parse_changes(items):
    bad = [x for x in items if "=" not in x]
    if bad:
        raise SystemExit("Give KEY=VALUE, not %r." % bad[0])
    return dict(x.split("=", 1) for x in items)


def cmd_mii_details(a):
    _, save = open_mii_save(a)
    if a.slot not in used_slots(save):
        raise SystemExit("Slot %d holds no Mii." % a.slot)
    show_values(miifile.describe(save, miifile.MII_VALUES, a.slot), a.json)
    return 0


def cmd_save_show(a):
    show_values(miifile.describe(IslandSave(a).player, miifile.SAVE_VALUES), a.json)
    return 0


def edit_values(a, slot):
    island = IslandSave(a)
    if slot is not None and slot not in used_slots(island.mii):
        raise SystemExit("Slot %d holds no Mii." % slot)
    try:
        done = miifile.change(island.player if slot is None else island.mii, miifile.SAVE_VALUES if slot is None else miifile.MII_VALUES, parse_changes(a.change), slot)
    except ValueError as e:
        raise SystemExit("%s Nothing was changed." % e)
    if not done:
        print("Nothing to change: the save holds those values already.")
        return 0
    island.write("before-edit")
    for label, old, new in done:
        print("%s: %s -> %s" % (label, old, new))
    return 0


def cmd_mii_edit(a):
    return edit_values(a, a.slot)


def cmd_save_set(a):
    return edit_values(a, None)


def cmd_save_field(a):
    """Any field of the three saves, by its full name (Player.Money) or its hash (365fab1f): shows its value(s)."""
    island = IslandSave(a)
    h = int(a.name, 16) if re.fullmatch(r"[0-9a-fA-F]{8}", a.name) else gamedata.name_hash(a.name)
    saves = {"Mii.sav": island.mii, "Player.sav": island.player}
    mp = island.folder / "Map.sav"
    if mp.is_file():
        saves["Map.sav"] = gamedata.Save(mp.read_bytes(), island.mii.fields)
    for name, save in saves.items():
        if h not in save.table:
            continue
        t, v, e = save.table[h]
        enum = dict(zip(e.get("Values", []), e.get("RawValues", [])))
        say = lambda x: str(enum.get(x, x)) if enum else str(x)
        if t in gamedata.INLINE:
            print("%s %s %08x: %s" % (name, t, h, say(struct.unpack("<f", struct.pack("<I", v))[0] if t == "Float" else struct.unpack("<i", struct.pack("<I", v))[0] if t == "Int" else v)))
        elif t in ("WString32", "WString64"):
            print("%s %s %08x: %s" % (name, t, h, miifile.text_of(bytes(save.data[v:v + (64 if t == "WString32" else 128)]))))
        elif t == "BoolArray" or t in gamedata.WIDTH:
            n = struct.unpack_from("<I", save.data, v)[0]
            code = {"IntArray": "<i", "UIntArray": "<I", "EnumArray": "<I", "FloatArray": "<f", "Int64Array": "<q", "UInt64Array": "<Q"}.get(t)
            print("%s %s %08x, %d entries:" % (name, t, h, n))
            for i in range(min(n, a.limit)):
                x = save.get_slot(h, i)
                print("  [%d] %s" % (i, x if t == "BoolArray" else say(struct.unpack(code, x)[0]) if code else x.rstrip(b"\0").decode("utf-8", "replace") if t == "String64Array" else miifile.text_of(x)))
        else:
            print("%s %s %08x (not shown)" % (name, t, h))
        return 0
    raise SystemExit("No save field named %s." % a.name)


def put_mii(save, record, slot):
    appearance = bytearray(record[APPEARANCE])
    appearance[:16] = miifile.new_id()                        # a new id: a copy is a new Mii
    record = dict(record)
    record[APPEARANCE] = bytes(appearance)
    save.put_record(slot, record)

def free_slot(save, wanted=None):
    used = set(used_slots(save))
    if wanted is not None:
        if wanted in used:
            raise SystemExit("Slot %d already holds %s." % (wanted, mii_name(save, wanted)))
        return wanted
    for s in range(gamedata.SLOTS):
        if s not in used:
            return s
    raise SystemExit("The island is full (70 Miis).")


def cmd_mii_import(a):
    path, save = open_mii_save(a)
    data = json.loads(Path(a.file).read_text(encoding="utf-8"))
    if data.get("format") != "ltdsdk-mii":
        raise SystemExit("%s is not an LTDSDK Mii file." % a.file)
    record = {}
    for k, v in data["fields"].items():
        record[int(k, 16)] = v if isinstance(v, int) else bytes.fromhex(v)
    if APPEARANCE not in record:
        raise SystemExit("The file has no appearance record.")
    slot = free_slot(save, a.slot)
    if game_running():
        raise SystemExit("The game is running: close it first (it would overwrite the change).")
    record[APPEARANCE] = with_free_parts(path, record[APPEARANCE], data.get("free_parts", ""))
    put_mii(save, record, slot)
    write_mii_save(path, save)
    print("Imported %s into slot %d." % (data.get("name", "?"), slot))
    return 0


def cmd_mii_duplicate(a):
    path, save = open_mii_save(a)
    if a.slot not in used_slots(save):
        raise SystemExit("Slot %d holds no Mii." % a.slot)
    slot = free_slot(save, a.to)
    put_mii(save, save.slot_record(a.slot), slot)
    write_mii_save(path, save)
    print("Copied %s from slot %d to slot %d." % (mii_name(save, a.slot), a.slot, slot))
    return 0


# ---------------------------------------------------------------- fonts
# ---------------------------------------------------------------- places (buildings and objects: Pack/Actor + RSDB rows)
# An island object or building is an actor: Pack/Actor/<Key>.pack.zs (its component files) plus one row per component in
# the RSDB tables (RSDB/<Table>.Product.100.rstbl.byml.zs, rows sorted by __RowId). A component that belongs to one actor is
# named after it (Work/Component/Price/ObjDrinkingFountain.actor__PriceParam.gyml); shared ones are not. Cloning copies the
# actor's own components under the new key and leaves shared ones, effects, sounds and Mii behaviour pointing at the original.
PLACE_CATEGORIES = ("MapObject_Facility", "MapObject_Obje")
PLACE_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,47}\Z")


def rsdb_path(romfs, table):
    return Path(romfs) / "RSDB" / (table + ".Product.100.rstbl.byml.zs")


def load_rsdb(romfs, table):
    return byml.Document.parse(zs.read(rsdb_path(romfs, table)))


def work_to_romfs(path):
    """Work/Parameter/GfxIconCamera/X.gfx__IconCamera.gyml -> Parameter/GfxIconCamera/X.gfx__IconCamera.bgyml"""
    return path[len("Work/"):-len(".gyml")] + ".bgyml" if path.startswith("Work/") and path.endswith(".gyml") else None


def path_stem(path):
    return path.rsplit("/", 1)[-1].split(".", 1)[0]


def renamed(path, src, new):
    folder, name = path.rsplit("/", 1) if "/" in path else ("", path)
    return (folder + "/" if folder else "") + new + name[len(src):]


def rewrite_strings(v, refs):
    if isinstance(v, str):
        return refs.get(v, v)
    if isinstance(v, byml.HashDict):
        return byml.HashDict(((k, rewrite_strings(x, refs)) for k, x in v.items()), v.width)
    if isinstance(v, dict):
        return {k: rewrite_strings(x, refs) for k, x in v.items()}
    if isinstance(v, list):
        return [rewrite_strings(x, refs) for x in v]
    return v


def rewrite_keys(v, refs):
    """rewrite_strings for the behaviour tables, where a name can have its hash beside it (Goods and GoodsHash)."""
    if isinstance(v, list):
        return [rewrite_keys(x, refs) for x in v]
    if not isinstance(v, dict):
        return refs.get(v, v) if isinstance(v, str) else v
    new = {k: rewrite_keys(x, refs) for k, x in v.items()}
    for k, x in v.items():
        if isinstance(x, str) and new[k] != x and k + "Hash" in v:
            new[k + "Hash"] = type(v[k + "Hash"])(murmur3_32(path_stem(new[k]).encode()))
    return byml.HashDict(new.items(), v.width) if isinstance(v, byml.HashDict) else new


def rewrite_byml(data, refs):
    """data with every string that names a renamed file pointed at the copy; other bytes stay as they are."""
    try:
        doc = byml.Document.parse(data)
    except Exception:
        return data
    root = rewrite_strings(doc.root, refs)
    if root == doc.root:
        return data
    doc.root = root
    return doc.build()


def rename_bntx_texture(data, old, new):
    """The icon's texture renamed: in place in BNTX's string table ({u16 length, name, NUL}) when the new name is not longer (its
    one-entry name dictionary still finds it: a lookup ends by comparing the whole name), else with the name put behind the rest.
    The game keeps icons by this name: two files with one name in them show the same picture (seen in the build shop, Dec 2026)."""
    raw_old, raw_new = old.encode(), new.encode()
    i = data.find(struct.pack("<H", len(raw_old)) + raw_old + b"\0")
    if i < 0 or len(raw_new) > len(raw_old) or data.count(raw_old) != 1:
        b = bntx.Bntx.parse(data)
        if old not in [t.name for t in b.textures]:
            return data, False
        b.rename(old, new)
        return b.build(), True
    out = bytearray(data)
    out[i:i + 2 + len(raw_old) + 1] = struct.pack("<H", len(raw_new)) + raw_new.ljust(len(raw_old) + 1, b"\0")
    return bytes(out), True


def place_rows(romfs):
    actors = load_rsdb(romfs, "Actor").root
    by_id = {}
    for table in ("Price", "Name", "MapObjectListUI"):
        by_id[table] = {r["__RowId"]: r for r in load_rsdb(romfs, table).root}
    return actors, by_id


def cmd_place_list(a):
    romfs = find_romfs(a.romfs)
    actors, by_id = place_rows(romfs)
    shown = 0
    print("%-40s %-22s %9s  %-5s %s" % ("key", "category", "price", "shop", "name label"))
    for r in actors:
        cat, ck = r.get("Category", ""), r.get("ComponentsKey", {})
        if not cat.startswith(PLACE_CATEGORIES) or (r.get("ParentActorHash") and not a.all):
            continue
        if a.match and not fnmatch.fnmatch(r["Key"].lower(), a.match.lower()):
            continue
        price = by_id["Price"].get(ck.get("PriceRef"), {}).get("Price")
        label = by_id["Name"].get(ck.get("NameRef"), {}).get("MstxtLabel", "")
        shop = "yes" if ck.get("MapObjectListUIRef") in by_id["MapObjectListUI"] else ""
        print("%-40s %-22s %9s  %-5s %s" % (r["Key"], cat[len("MapObject_"):], "" if price is None else price, shop, label))
        shown += 1
    print("%d actor(s). Colour variants (Key_01, ...) are hidden; --all shows them." % shown)
    return 0


SUB_ACTORS = ("SubActorInfoHash", "SubActorSetHashReplaceItem")      # a place's smaller things: shelves, curtains, seats, gondolas


# What happens when the player taps a building: its pack holds the murmur3 of a name (ItemShop, PhotoStudio, ...), and the row of
# that name in RSDB/MapObjectSequence says whether it is a shop, and which kind. A name of its own makes the copy a shop that a
# code mod can tell from the original, or a building that does nothing by itself, for a code mod to fill with life.
SEQUENCE_TABLE = "RSDB/MapObjectSequence.Product.100.rstbl.byml.zs"
SEQUENCE_ROW = "Work/MapObjectSequenceDefine/%s.game__MapObjectSequenceDefine.gyml"
NO_SHOP = 3069107721


def own_sequence(pack, table, name, shop):
    """The copied pack and the table with a sequence of their own; -> a line about it. table: the parsed MapObjectSequence rows."""
    by_hash = {murmur3_32(path_stem(r["__RowId"]).encode()): r for r in table.root}
    code = murmur3_32(name.encode())
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,47}", name):
        raise SystemExit("The name after --shop or --code must be letters, digits and _ (start with a letter, at most 48).")
    if code in by_hash:
        raise SystemExit("There already is a building that does \"%s\": take another name." % name)
    for f in pack.files:
        if f[0].startswith("Component/MapObjectSequence/"):
            doc = byml.Document.parse(f[1])
            old = by_hash.get(int(doc.root.get("SequenceHash", 0)))
            if shop and not (old and old["IsShopSequence"]):
                raise SystemExit("--shop needs a copy of a shop (FacilitySupermarket, FacilityItemShop, FacilityClothShop, ...). For any other building: --code.")
            doc.root["SequenceHash"] = byml.U32(code)
            f[1] = doc.build()
            break
    else:
        raise SystemExit("Nothing happens when this one is tapped, so the copy cannot do anything either: copy a Facility... that can be entered.")
    table.root = sorted(table.root + [{"IsShopSequence": bool(shop), "ShopType": old["ShopType"] if shop else byml.U32(NO_SHOP), "__RowId": SEQUENCE_ROW % name}],
                        key=lambda r: r["__RowId"].encode())
    return "It is a shop of its own: \"%s\". What it sells: sdk-tools/examples/own-buildings." % name if shop else \
        "Entering it does nothing by itself: a code mod knows it as \"%s\" (sdk-tools/examples/own-buildings)." % name


def cmd_place_clone(a):
    romfs = Path(find_romfs(a.romfs))
    src, new = a.source, a.new_key
    if not PLACE_KEY.fullmatch(new):
        raise SystemExit("The new key must be letters, digits and _ (start with a letter, at most 48).")
    def current(rel):           # a table this mod already changed (an earlier clone) is built on, not replaced
        own = Path(a.mod) / "romfs" / rel
        return zs.read(own if own.is_file() else romfs / rel)
    actor_doc = byml.Document.parse(current("RSDB/Actor.Product.100.rstbl.byml.zs"))
    keys = {r["Key"]: r for r in actor_doc.root}
    if src not in keys:
        close = [k for k in keys if src.lower() in k.lower()][:8]
        raise SystemExit("No actor %s.%s" % (src, (" Did you mean: " + ", ".join(close)) if close else " ltdkit place list shows them."))
    if new in keys:
        raise SystemExit("An actor %s already exists (in the game, or cloned into this mod before)." % new)
    row = keys[src]
    pack_rel = "Pack/Actor/%s.pack.zs" % src
    if not (romfs / pack_rel).is_file():
        raise SystemExit("%s has no actor pack (%s)." % (src, pack_rel))
    pack = sarc.Sarc.parse(zs.read(romfs / pack_rel))

    # the actor's own files, by their Work path: its row, its components, and the pack files named after it
    refs = {row["__RowId"]: renamed(row["__RowId"], src, new)}
    for v in row["ComponentsKey"].values():
        if isinstance(v, str) and path_stem(v) == src:
            refs[v] = renamed(v, src, new)
    for f in pack.files:
        if path_stem(f[0]) == src and f[0].endswith(".bgyml"):
            work = "Work/" + f[0][:-len(".bgyml")] + ".gyml"
            refs[work] = renamed(work, src, new)

    bare = 0
    for f in pack.files if a.bare else []:
        if f[0].endswith(".bgyml") and any(k.encode() in f[1] for k in SUB_ACTORS):
            doc = byml.Document.parse(f[1])
            for k in SUB_ACTORS:
                if isinstance(doc.root, dict) and doc.root.get(k):
                    bare = max(bare, len(doc.root[k]))
                    doc.root[k] = []
            f[1] = doc.build()
    if a.bare:
        print("Left out %d smaller thing(s) that belong to %s." % (bare, src) if bare else "Note: %s has no smaller things of its own, so --bare changed nothing." % src)

    written = []
    for f in pack.files:
        work = "Work/" + f[0][:-len(".bgyml")] + ".gyml" if f[0].endswith(".bgyml") else None
        if work in refs:
            f[0] = work_to_romfs(refs[work])
        f[1] = rewrite_byml(f[1], refs)
    if a.shop or a.code:
        table = byml.Document.parse(current(SEQUENCE_TABLE))
        print(own_sequence(pack, table, a.shop or a.code, bool(a.shop)))
        write_mod_file(a.mod, SEQUENCE_TABLE, table.build())
        written.append(SEQUENCE_TABLE)
    pack.files.sort(key=lambda f: sarc.name_hash(f[0], pack.key))
    new_pack = "Pack/Actor/%s.pack.zs" % new
    write_mod_file(a.mod, new_pack, pack.build())
    written.append(new_pack)
    copies = {new_pack: pack_rel}

    # component files kept outside the pack (Parameter/GfxIconCamera/...), and the shop icons
    in_pack = {f[0] for f in pack.files}
    for old, copy in refs.items():
        rel = work_to_romfs(old)
        if rel and work_to_romfs(copy) not in in_pack and (romfs / rel).is_file():
            write_mod_file(a.mod, work_to_romfs(copy), rewrite_byml(zs.read(romfs / rel), refs))
            written.append(work_to_romfs(copy))
            copies[work_to_romfs(copy)] = rel
    for icon in sorted((romfs / "Icon").glob(src + "*.bntx.zs")):
        rest = icon.name[len(src):-len(".bntx.zs")]
        if rest == "" or re.fullmatch(r"_[A-Za-z]+", rest):        # Icon/<Key>.bntx.zs, Icon/<Key>_Large.bntx.zs; not colour variants
            rel = "Icon/%s%s.bntx.zs" % (new, rest)
            data, ok = rename_bntx_texture(zs.read(icon), src + rest, new + rest)
            if not ok:
                print("Note: the icon's texture keeps the name it has: there is none called %s%s in it." % (src, rest))
            write_mod_file(a.mod, rel, data)
            written.append(rel)
            copies[rel] = icon.relative_to(romfs).as_posix()

    # one copied row per table row that belongs to the actor
    copied = {}
    for table_file in sorted((romfs / "RSDB").glob("*.Product.100.rstbl.byml.zs")):
        raw = current(table_file.relative_to(romfs).as_posix())
        if src.encode() not in raw:
            continue
        doc = byml.Document.parse(raw)
        rows = doc.root
        add = [rewrite_strings(r, refs) for r in rows if isinstance(r, dict) and r.get("__RowId") in refs]
        if not add:
            continue
        table = table_file.name.split(".", 1)[0]
        for r in add:
            if table == "Actor":
                r["Key"] = new
            if table == "Price" and a.price is not None:
                r["Price"] = type(r["Price"])(a.price)
            if table == "Name" and a.label:
                r["MstxtLabel"] = a.label
        doc.root = sorted(rows + add, key=lambda r: r["__RowId"].encode())
        rel = table_file.relative_to(romfs).as_posix()
        write_mod_file(a.mod, rel, doc.build())
        written.append(rel)
        copied[table] = len(add)
    if a.price is not None and "Price" not in copied:
        print("Note: %s has no price row (it is not sold in a shop), so --price changed nothing." % src)
    if a.label and "Name" not in copied:
        print("Note: %s has no name row, so --label changed nothing." % src)
    print("%s -> %s: pack with %d file(s), rows in %d table(s): %s" % (src, new, len(pack.files), len(copied),
                                                                     ", ".join("%s %d" % kv for kv in sorted(copied.items()))))
    if row.get("ComponentsKey", {}).get("MapObjectListUIRef"):
        print("It has a shop listing, so it should be sold next to %s." % src)
    else:
        print("%s has no shop listing: the copy exists as an actor, but no menu sells it." % src)
    record_copies(a.mod, copies)
    finish_mod(a.mod, romfs, a, written, "the command you ran (ltdkit place clone %s --as %s)" % (src, new))
    if row.get("ComponentsKey", {}).get("MapObjectListUIRef"):
        manifest = Path(a.mod) / "mod.json"                # LTDLauncher 0.9+ puts it in the island's unlock list before a visit
        m = json.loads(manifest.read_text(encoding="utf-8"))
        unlocks = [u for u in m.get("unlocks", []) if u.get("key") != new] + [{"key": new, "like": src}]
        m["unlocks"] = unlocks
        manifest.write_text(json.dumps(m, indent=2) + "\n", encoding="utf-8")
        print("mod.json: unlocks %s like %s (LTDLauncher 0.9 unlocks it on the island before a visit with this mod)." % (new, src))
    return 0


# A cloned place's own look: its own copy of the model (Model/<name>.bfres.zs) and of every texture (Tex/<name>_*.bntx.zs,
# Tex/Lo/<name>.NN.bntx.zs), so that painting them leaves the original alone. Names are swapped IN PLACE in the files' string
# pools ({u16 length, text, NUL}): the new model name has the old one's length and keeps its ending, so no offset moves and
# the files' name dictionaries (which test bits counted from a name's end) still find every entry.
def look_name(old, key):
    keep = min(8, len(old) // 2)
    base = re.sub(r"^(Facility|Obj)", "", re.sub(r"[^A-Za-z0-9]", "", key)) or key
    head = (base + "Look" + "0" * len(old))[:len(old) - keep]
    new = head + old[-keep:]
    return new if new != old else ("X" + new[1:])


def swap_name(data, old, new):
    """data with every string-pool string that holds old (as a whole name or as its prefix before '_' or '.') renamed."""
    if len(old) != len(new):
        raise ValueError("the new name must have the old one's length")
    out = bytearray(data)
    raw_old, raw_new = old.encode(), new.encode()
    count, i = 0, out.find(raw_old)
    while i >= 0:
        # the string containing this occurrence must start here: u16 length before it, NUL after the whole string
        n = struct.unpack_from("<H", out, i - 2)[0] if i >= 2 else -1
        end = i + n
        if n < len(raw_old) or end >= len(out) or out[end] != 0 or b"\0" in out[i:end] or out[i + len(raw_old):i + len(raw_old) + 1] not in (b"_", b".", b"\0"):
            raise ValueError("an occurrence of %s at 0x%x is not a pool string; not renamed" % (old, i))
        out[i:i + len(raw_old)] = raw_new
        count += 1
        i = out.find(raw_old, i + len(raw_old))
    return bytes(out), count


def name_trees(data):
    """The name dictionaries of a model or texture file: [(offset of the first entry, [names], [(bit, left, right)])]. An entry is
    s32 bit, u16 left, u16 right, u64 name (a u16 length and the text); the first one is the root: bit -1 and an empty name."""
    out, i = [], data.find(b"\xff\xff\xff\xff")
    while i >= 0:
        n = struct.unpack_from("<i", data, i - 4)[0] if i >= 8 and i % 8 == 0 else 0
        if 0 < n < 5000 and i + 16 * (n + 1) <= len(data):
            entries = [struct.unpack_from("<iHHQ", data, i + 16 * k) for k in range(n + 1)]
            names = []
            for bit, left, right, at in entries:
                size = struct.unpack_from("<H", data, at)[0] if at + 2 <= len(data) else 0xFFFF
                text = data[at + 2:at + 2 + size]
                if left > n or right > n or at + 2 + size >= len(data) or data[at + 2 + size] or (not size) != (not names) or not all(32 < c < 127 for c in text):
                    break
                names.append(text.decode("ascii"))
            else:
                out.append((i, names[1:], [e[:3] for e in entries]))
        i = data.find(b"\xff\xff\xff\xff", i + 1)
    return out


def rename_look(data, old, new):
    """swap_name for a name that shares nothing with the old one: the dictionaries the name is in are built again (they compare
    names bit by bit, so an entry with another name is otherwise not found)."""
    before = {at: (names, tree) for at, names, tree in name_trees(data)}
    out, _ = swap_name(data, old, new)
    out = bytearray(out)
    for at, names, tree in name_trees(out):
        if at not in before or before[at][0] == names:
            continue
        if bntx.name_tree(before[at][0]) != before[at][1]:
            raise ValueError("a name list at 0x%x is not built the way the SDK knows" % at)
        for k, entry in enumerate(bntx.name_tree(names)):
            struct.pack_into("<iHH", out, at + 16 * k, *entry)
    return bytes(out)


def look_fix_refs(v, old, new):
    """Every model path of the original (Work/Model/.../<old>/output/<old>[_N|_E|_S...].fmdb: a model can hold one model per
    facing, e.g. FamilyRestaurant, _N, _E, _S) and its material animation name, pointed at the copy. (19 Dec 2026: only the
    main .fmdb re-pointed made placing the restaurant copy crash: the game asked the copy for FamilyRestaurant_N.)"""
    if isinstance(v, str):
        if v == old:
            return new
        if v.endswith(".fmdb") and "/" + old + "/" in v:
            return v.replace("/" + old + "/", "/" + new + "/").replace("/output/" + old, "/output/" + new)
        return v
    if isinstance(v, byml.HashDict):
        return byml.HashDict(((k, look_fix_refs(x, old, new)) for k, x in v.items()), v.width)
    if isinstance(v, dict):
        return {k: look_fix_refs(x, old, new) for k, x in v.items()}
    if isinstance(v, list):
        return [look_fix_refs(x, old, new) for x in v]
    return v


def look_fix_pack(pack, old, new):
    n = 0
    for f in pack.files:
        if f[0].endswith(".bgyml") and old.encode() in f[1]:
            try:
                d = byml.Document.parse(f[1])
            except Exception:
                continue
            root = look_fix_refs(d.root, old, new)
            if root != d.root:
                d.root = root
                f[1] = d.build()
                n += 1
    return n


def cmd_place_look_remove(a, romfs, cur):
    """Back to the original's model and textures: the clone's model paths pointed at the original again, the copies deleted."""
    actors = byml.Document.parse(cur("RSDB/Actor.Product.100.rstbl.byml.zs")).root
    row = next((r for r in actors if r["Key"] == a.key), None)
    if row is None:
        raise SystemExit("No actor %s in %s." % (a.key, a.mod))
    mi_rel = "RSDB/ModelInfo.Product.100.rstbl.byml.zs"
    mi_doc = byml.Document.parse(cur(mi_rel))
    mi_row = next(r for r in mi_doc.root if r["__RowId"] == row["ComponentsKey"].get("ModelInfoRef", ""))
    new = path_stem(mi_row["Fmdb"])
    if (romfs / "Model" / (new + ".bfres.zs")).is_file():
        raise SystemExit("%s uses the game's model %s already: it has no look of its own." % (a.key, new))
    old = a.original
    if not old or len(old) != len(new) or not (romfs / "Model" / (old + ".bfres.zs")).is_file():
        raise SystemExit("Give --original: the game model the look was copied from (as long as %s, e.g. FamilyRestaurant)." % new)
    mi_row["Fmdb"] = look_fix_refs(mi_row["Fmdb"], new, old)
    write_mod_file(a.mod, mi_rel, mi_doc.build())
    pack_rel = "Pack/Actor/%s.pack.zs" % a.key
    pack = sarc.Sarc.parse(cur(pack_rel))
    look_fix_pack(pack, new, old)
    write_mod_file(a.mod, pack_rel, pack.build())
    gone = 0
    for f in list((Path(a.mod) / "romfs").rglob("*")):
        if f.is_file() and (f.name.startswith(new + ".") or f.name.startswith(new + "_")) and f.parent.name in ("Model", "Tex", "Lo"):
            f.unlink()
            gone += 1
    print("%s uses %s's model and textures again; %d copied file(s) removed." % (a.key, old, gone))
    finish_mod(a.mod, romfs, a, [mi_rel, pack_rel], "the commands you ran")
    return 0


def cmd_place_look(a):
    romfs = Path(find_romfs(a.romfs))
    cur = lambda rel: table_current(romfs, a.mod, rel)
    if a.remove:
        return cmd_place_look_remove(a, romfs, cur)
    actors = byml.Document.parse(cur("RSDB/Actor.Product.100.rstbl.byml.zs")).root
    row = next((r for r in actors if r["Key"] == a.key), None)
    if row is None:
        raise SystemExit("No actor %s in the game or in %s (clone it first: ltdkit place clone)." % (a.key, a.mod))
    pack_rel = "Pack/Actor/%s.pack.zs" % a.key
    if not (Path(a.mod) / "romfs" / pack_rel).is_file():
        raise SystemExit("%s is not a clone of this mod: give a place a look of its own after ltdkit place clone (its pack is in the mod)." % a.key)
    mi_ref = row["ComponentsKey"].get("ModelInfoRef", "")
    mi_rel = "RSDB/ModelInfo.Product.100.rstbl.byml.zs"
    mi_doc = byml.Document.parse(cur(mi_rel))
    mi_row = next((r for r in mi_doc.root if r["__RowId"] == mi_ref), None)
    if mi_row is None:
        raise SystemExit("%s has no model row (%s)." % (a.key, mi_ref))
    fmdb = mi_row["Fmdb"]
    old = path_stem(fmdb)
    if not (romfs / "Model" / (old + ".bfres.zs")).is_file():
        raise SystemExit("%s's model %s is not a game model (Model/%s.bfres.zs): it has a look of its own already?" % (a.key, old, old))
    new = a.model or look_name(old, a.key)
    if len(new) != len(old) or not re.fullmatch(r"[A-Za-z0-9_]+", new) or (romfs / "Model" / (new + ".bfres.zs")).is_file():
        raise SystemExit("--model must be letters/digits, as long as %s (%d) and not a game model." % (old, len(old)))
    written = []
    model, n = swap_name(zs.read(romfs / "Model" / (old + ".bfres.zs")), old, new)
    write_mod_file(a.mod, "Model/%s.bfres.zs" % new, model)
    written.append("Model/%s.bfres.zs" % new)
    copies = {"Model/%s.bfres.zs" % new: "Model/%s.bfres.zs" % old}
    textures = 0
    for f in sorted((romfs / "Tex").rglob("*.bntx.zs")):
        name = f.name
        if not (name.startswith(old + "_") or name.startswith(old + ".")):
            continue
        rel = f.relative_to(romfs).as_posix()
        data, _ = swap_name(zs.read(f), old, new)
        nrel = rel[:len(rel) - len(name)] + new + name[len(old):]
        write_mod_file(a.mod, nrel, data)
        written.append(nrel)
        textures += 1
        copies[nrel] = rel
    # the clone's model row and its pack's ModelInfo / colour variation point at the copy
    new_fmdb = look_fix_refs(fmdb, old, new)
    mi_row["Fmdb"] = new_fmdb
    write_mod_file(a.mod, mi_rel, mi_doc.build())
    written.append(mi_rel)
    pack = sarc.Sarc.parse(cur(pack_rel))
    look_fix_pack(pack, old, new)
    write_mod_file(a.mod, pack_rel, pack.build())
    written.append(pack_rel)
    record_copies(a.mod, copies)
    print("%s has a look of its own: model %s (a copy of %s, %d name(s) swapped) and %d texture file(s)." % (a.key, new, old, n, textures))
    print("Paint it: ltdkit tex export \"Tex/%s_*\" --mod %s --out <folder>, edit the PNGs (same size), then ltdkit tex build <folder> --mod %s" % (new, a.mod, a.mod))
    finish_mod(a.mod, romfs, a, written, "the commands you ran")
    return 0


# An object plays an animation of its model because of a setting: "Auto" runs from the start (the game's pawn shop does it that way).
ANIMATION_SETTING = "Parameter/ActorGsysAnimationSetting/%s.actor__ActorGsysAnimationSetting.bgyml"


def cmd_place_play(a):
    romfs = Path(find_romfs(a.romfs))
    pack_rel, table = "Pack/Actor/%s.pack.zs" % a.key, "RSDB/Actor.Product.100.rstbl.byml.zs"
    if not (romfs / pack_rel).is_file() and not (Path(a.mod) / "romfs" / pack_rel).is_file():
        raise SystemExit("No place or object %s in the game or in %s." % (a.key, a.mod))
    doc = byml.Document.parse(table_current(romfs, a.mod, table))
    row = next((r for r in doc.root if r["Key"] == a.key), None)
    if row is None:
        raise SystemExit("No actor %s in the game or in %s." % (a.key, a.mod))
    models = byml.Document.parse(table_current(romfs, a.mod, "RSDB/ModelInfo.Product.100.rstbl.byml.zs")).root
    info = next((m for m in models if m["__RowId"] == row["ComponentsKey"].get("ModelInfoRef")), None)
    rel = "Model/%s.bfres.zs" % (info["Fmdb"].split("/")[-3] if info else "")
    if not info or not ((romfs / rel).is_file() or (Path(a.mod) / "romfs" / rel).is_file()):
        raise SystemExit("%s has no model of its own." % a.key)
    films = rig.Rig(model_data(romfs, a.mod, rel)).animations()
    if a.animation not in films:
        raise SystemExit("%s has no animation %s%s (ltdkit model export ... --rig, then model build)." % (rel, a.animation, "; it has " + ", ".join(films) if films else ""))
    pack = sarc.Sarc.parse(table_current(romfs, a.mod, pack_rel))
    ref = "ActorGsysAnimationSettingRef"

    def settings(work):                                       # a setting with everything it takes over from others
        got = byml.Document.parse(pack.get(work_to_romfs(work))).root
        up = settings(got["$parent"]) if got.get("$parent") else {}
        return {**up, **{k: v for k, v in got.items() if k != "$parent"}, "AnimInfo": {**up.get("AnimInfo", {}), **got.get("AnimInfo", {})}}

    example = sarc.Sarc.parse(zs.read(romfs / "Pack/Actor/FacilityPawnShop.pack.zs"))
    pawn = byml.Document.parse(example.get(ANIMATION_SETTING % "ActorAutoAndSwitchOnOffMaterial"))
    old = row["ComponentsKey"].get(ref)
    now = settings(old) if old else {"AnimInfo": {}}
    first = copy.deepcopy(pawn.root["AnimInfo"]["Auto"])
    first["Array"][0]["SkeletalAnim"] = a.animation
    kept = [x for x in now["AnimInfo"].get("Auto", {}).get("Array", []) if "SkeletalAnim" not in x]      # what else starts by itself
    now["AnimInfo"]["Auto"] = {"Array": first["Array"] + kept}
    now["InitAuto"] = [x for x in now.get("InitAuto", []) if x.get("InitCommand") != "Auto"] + pawn.root["InitAuto"]
    pawn.root = {"AnimInfo": dict(sorted(now["AnimInfo"].items())), **{k: v for k, v in now.items() if k != "AnimInfo"}}
    inner = ANIMATION_SETTING % a.key
    pack.set(inner, pawn.build())
    # The lamps of a building are switched with animations too, normally in slot 0, where they would push this one out (seen in the
    # game, 24 Dec 2026). The pawn shop, which moves all the time, switches them in slot 1.
    lamps = "Component/SwitchOnOffSetting/%s.actor__SwitchOnOffSetting.bgyml"
    for name in [x for x in pack.names() if x.startswith("Component/SwitchOnOffSetting/")]:
        switch = byml.Document.parse(pack.get(name))
        if not switch.root.get("ASSlot"):
            switch.root["ASSlot"] = byml.Document.parse(example.get(lamps % "FacilityPawnShop")).root["ASSlot"]
            pack.set(name, switch.build())
    work = "Work/" + inner[:-len(".bgyml")] + ".gyml"
    actor = "Actor/%s.actor__ActorParam.bgyml" % a.key
    param = byml.Document.parse(pack.get(actor))
    for field in ("Components", "ComponentsKey"):
        param.root[field][ref] = work
    pack.set(actor, param.build())
    row["ComponentsKey"][ref] = work
    write_mod_file(a.mod, pack_rel, pack.build())
    write_mod_file(a.mod, table, doc.build())
    print("%s plays %s (%d frames%s) all the time." % (a.key, a.animation, films[a.animation][1], "" if films[a.animation][2] else ", once: it does not loop"))
    if (romfs / pack_rel).is_file():
        print("Note: %s is the game's own. To leave it alone, copy it first (ltdkit place clone, then place look)." % a.key)
    finish_mod(a.mod, romfs, a, [pack_rel, table], "the commands you ran")
    return 0


# ---------------------------------------------------------------- walls, door and paths of a place
# A building's pack lists its shapes in Phive/ControllerSetParam: bodies (Body, RingCursor, Entrance, on some also Camera and
# FacilityWall) and the ShapeParam file of each. RingCursor is where the round cursor may not go, Entrance is where the player can go
# in. Where Miis walk is WalkingGrid/<name>.byml, named by the building's row in RSDB/PassableCost.
PASSABLE_TABLE = "RSDB/PassableCost.Product.100.rstbl.byml.zs"
GRID_PATH = "App/Content/NX64/WalkingGrid/%s.byml"


def place_shapes(pack, key):
    """{body: (its ShapeParam file, or None)} of a place's pack, after giving a copy's shapes names of its own."""
    rel = next((n for n in pack.names() if n.startswith("Phive/ControllerSetParam/")), None)
    if rel is None:
        raise SystemExit("%s has no walls (it is no building or object one can bump into)." % key)
    doc = byml.Document.parse(pack.get(rel))
    if path_stem(rel) == key:                                  # a copy: the game keeps shapes by their file's name, so one name = one shape
        for kind in ("ShapeNamePathAry", "RigidBodyEntityNamePathAry"):
            for e in doc.root.get(kind, []):
                stem = path_stem(e["FilePath"])
                old = work_to_romfs(e["FilePath"])
                if stem.startswith(key) or old not in pack.names():
                    continue
                e["FilePath"] = renamed(e["FilePath"], stem, key + "_" + stem)
                for f in pack.files:
                    if f[0] == old:
                        f[0] = work_to_romfs(e["FilePath"])
        pack.files.sort(key=lambda f: sarc.name_hash(f[0], pack.key))
        pack.set(rel, doc.build())
    shapes = {e["Name"]: work_to_romfs(e["FilePath"]) for e in doc.root.get("ShapeNamePathAry", [])}
    out = {}
    for e in doc.root.get("RigidBodyEntityNamePathAry", []):
        body = byml.Document.parse(pack.get(work_to_romfs(e["FilePath"]))).root
        out[e["Name"]] = shapes.get(body.get("ShapeName"))
    return out


def cmd_place_walls(a):
    romfs = Path(find_romfs(a.romfs))
    pack_rel, table = "Pack/Actor/%s.pack.zs" % a.key, "RSDB/Actor.Product.100.rstbl.byml.zs"
    if not (romfs / pack_rel).is_file() and not (a.mod and (Path(a.mod) / "romfs" / pack_rel).is_file()):
        raise SystemExit("No place or object %s in the game%s." % (a.key, " or in %s" % a.mod if a.mod else ""))
    pack = sarc.Sarc.parse(table_current(romfs, a.mod, pack_rel))
    bodies = place_shapes(pack, a.key)
    row = next(r for r in byml.Document.parse(table_current(romfs, a.mod, table)).root if r["Key"] == a.key)
    costs = byml.Document.parse(table_current(romfs, a.mod, PASSABLE_TABLE))
    cost = next((r for r in costs.root if r["__RowId"] == row["ComponentsKey"].get("PassableCostRef")), None)
    grid_name = path_stem(cost["WalkingGrid"]) if cost and cost.get("WalkingGrid") else None
    grid = byml.Document.parse(table_current(romfs, a.mod, "WalkingGrid/%s.byml" % grid_name)) if grid_name else None

    if a.show or not (a.fit or a.box or a.door):
        for name, rel in bodies.items():
            root = byml.Document.parse(pack.get(rel)).root if rel in pack.names() else {}
            print("%s%s" % (name, "" if root.get("Box") else ": a shape that is no box"))
            for b in walls.boxes_of(root):
                print("  x %6.2f to %6.2f   y %6.2f to %6.2f   z %6.2f to %6.2f" % (b[0], b[3], b[1], b[4], b[2], b[5]))
        if grid:
            g = grid.root
            print("Where Miis walk (# closed, . open, = the street, D the door; the front is below):")
            for z, line in enumerate(g["Grid"]):
                print("  " + "".join("D" if (x + g["XStart"], z + g["ZStart"]) == (g["XGoal"], g["ZGoal"]) else {walls.CLOSED: "#", walls.STREET: "="}.get(c["CostValueData"], ".") for x, c in enumerate(line)))
        return 0
    if not a.mod:
        raise SystemExit("--mod: the folder of your mod.")
    if (romfs / pack_rel).is_file():
        print("Note: %s is the game's own. To leave it alone, copy it first (ltdkit place clone)." % a.key)

    body = bodies.get("Body")
    if a.fit:
        models = byml.Document.parse(table_current(romfs, a.mod, "RSDB/ModelInfo.Product.100.rstbl.byml.zs")).root
        info = next((m for m in models if m["__RowId"] == row["ComponentsKey"].get("ModelInfoRef")), None)
        if not info:
            raise SystemExit("%s has no model to fit the walls to: give them with --box." % a.key)
        model = open_model(romfs, a.mod, "Model/%s.bfres.zs" % path_stem(info["Fmdb"]))
        every, low, ring = walls.fit([(lambda p: (p[0], p[3]))(s.placed()) for s in model.shapes()])
        if not low:
            raise SystemExit("%s's model has nothing a Mii could bump into: give the walls with --box." % a.key)
    elif a.box:
        every = [tuple(min(b[i], b[i + 3]) for i in range(3)) + tuple(max(b[i], b[i + 3]) for i in range(3)) for b in a.box]
        if any(b[i + 3] - b[i] < 0.02 for b in every for i in range(3)):
            raise SystemExit("--box X0 Y0 Z0 X1 Y1 Z1: two opposite corners, so every side is longer than 0.")
        low = [b for b in every if b[1] < walls.HEAD]
        ring = walls.inner(low)
        if not low:
            raise SystemExit("At least one box has to stand on the ground (Y0 below %g)." % walls.HEAD)
    else:
        every = walls.boxes_of(byml.Document.parse(pack.get(body)).root) if body in pack.names() else []
        low = [b for b in every if b[1] < walls.HEAD]
        if not low and not (a.door and len(a.door) == 2):
            raise SystemExit("%s's walls are no boxes: give the door as --door X Z, or the walls too (--fit)." % a.key)

    def put(name, boxes):
        rel = bodies.get(name)
        if rel in pack.names() and boxes:
            doc = byml.Document.parse(pack.get(rel))
            doc.root = walls.shape(boxes)
            pack.set(rel, doc.build())
            return True
        return False
    said = []
    if a.fit or a.box:
        for name in ("Body", "Camera", "FacilityWall"):
            put(name, every)
        put("RingCursor", ring)
        said.append("%d wall box(es)" % len(every))
    old = walls.boxes_of(byml.Document.parse(pack.get(bodies["Entrance"])).root) if bodies.get("Entrance") in pack.names() else []
    x = a.door[0] if a.door else (old[0][0] + old[0][3]) / 2 if old else 0.0
    if a.door and len(a.door) > 2:
        raise SystemExit("--door X, or --door X Z.")
    if a.door and not old:
        raise SystemExit("%s cannot be entered, so it has no door. Copy a building one can enter (ltdkit place clone FacilitySupermarket ...)." % a.key)
    z = a.door[1] if a.door and len(a.door) == 2 else walls.front(low, x)
    if old:
        half = a.door_width / 2
        put("Entrance", [(x - half, 0.0, z - 1.6, x + half, 0.4, z + 1.0)])
        said.append("the door at x %g, z %g" % (round(x, 2), round(z, 2)))
    written = [pack_rel]
    if grid and low:
        own = grid_name if grid_name == a.key or (romfs / pack_rel).is_file() else a.key
        opened = walls.paths(grid.root, low, x)
        rel = "WalkingGrid/%s.byml" % own
        write_mod_file(a.mod, rel, grid.build())
        written.append(rel)
        if own != grid_name:
            cost["WalkingGrid"] = GRID_PATH % own
            write_mod_file(a.mod, PASSABLE_TABLE, costs.build())
            written.append(PASSABLE_TABLE)
        said.append("paths for the Miis (%d open cell(s))" % opened)
        g = grid.root
        wide, deep = g["XEnd"] - g["XStart"] + 1, g["ZEnd"] - g["ZStart"]
        if any(b[0] < -wide - 0.2 or b[3] > wide + 0.2 or b[2] < -deep - 0.2 or b[5] > deep + 0.2 for b in low):
            print("Note: the walls are bigger than the ground the place takes on the island (x %d to %d, z %d to %d): neighbours can stand inside. Copy a bigger building, or make the model smaller." % (-wide, wide, -deep, deep))
    write_mod_file(a.mod, pack_rel, pack.build())
    print("%s: %s." % (a.key, ", ".join(said)))
    finish_mod(a.mod, romfs, a, written, "the commands you ran")
    return 0


# ---------------------------------------------------------------- Mii parts (RSDB MiiParts, Mii/PartsOrder)
# A part is a row of RSDB/MiiParts: its type (Category), its number in that type (PartsIndex, what a Mii's look holds: one byte
# for everything but hair), its picture or model and its icons. Mii/PartsOrder/<type> lists the numbers in the order of the
# game's Mii editor. Flat parts (eyes, eyebrows, mouths, ...) are textures of Tex/Pack/MiiParts; hair, heads, noses, glasses, ears
# and beards are Model/<name> with the pictures Tex/<name>_* and Tex/Lo/<name>. The icons are in Tex/Pack/MiiEditorIcon.
PARTS_PACK, ICONS_PACK = "Tex/Pack/MiiParts.bntx.zs", "Tex/Pack/MiiEditorIcon.bntx.zs"
PARTS_TABLE = "RSDB/MiiParts.Product.100.rstbl.byml.zs"
PARTS_ORDER = "Mii/PartsOrder/%s.mii__PartsOrder.bgyml"
PART_ROW = "Work/Mii/Parts/%s.mii__Parts.gyml"
FLAT_PARTS = ("BeardShort", "Eye", "Eyebrow", "EyelashLower", "EyelashUpper", "EyelidLower", "EyelidUpper", "Highlight", "MakeLower",
              "MakeUpper", "Mouth", "Mustache", "WrinkleLower", "WrinkleUpper")
SOLID_PARTS = ("Beard", "Ear", "Faceline", "Glass", "Hair", "HairFront", "Nose")     # a model of their own, with its pictures
PART_LAST, HAIR_LAST = 254, 999                     # the highest number a new part gets (a Mii's look has one byte for it, two for hair)


def part_order(romfs, mod, category):
    """The Mii editor's order of a type, as this mod has it: (its path, the document, the list) or None."""
    rel = PARTS_ORDER % category
    if not (Path(romfs) / rel).is_file():
        return None
    doc = byml.Document.parse(table_current(romfs, mod, rel))
    return (rel, doc, doc.root["Order"]) if isinstance(doc.root, dict) and doc.root.get("Order") else None


def cmd_part_list(a):
    romfs = find_romfs(a.romfs)
    rows = load_rsdb(romfs, "MiiParts").root
    kinds = {}
    for r in rows:
        kinds.setdefault(r["Category"], []).append(r)
    if not a.type and not a.match and not a.swings:
        print("%-14s %5s  %s" % ("type", "parts", "copy with part clone"))
        for k in sorted(kinds):
            print("%-14s %5d  %s" % (k, len(kinds[k]), "yes" if k in FLAT_PARTS + SOLID_PARTS else "not yet"))
        print("The parts of one type: ltdkit part list --type Eye")
        return 0
    shown = 0
    print("%-24s %-14s %6s  %s" % ("name", "type", "number", "icon"))
    for r in sorted(rows, key=lambda r: (r["Category"], r["PartsIndex"])):
        if (a.type and r["Category"].lower() != a.type.lower()) or (a.match and not fnmatch.fnmatch(r["FileName"].lower(), a.match.lower())) or (a.swings and not (isinstance(r.get("ModelUnit"), dict) and swinging(romfs, r["ModelUnit"]))):
            continue
        print("%-24s %-14s %6d  %s" % (r["FileName"], r["Category"], r["PartsIndex"], r["EditorIconName"] or r["EditorMaskIconName"]))
        shown += 1
        if a.swings:
            print("    swings: " + ", ".join(swinging(romfs, r["ModelUnit"])))
    print("%d part(s). Copy one under a new name: ltdkit part clone <name> --as <new name> --mod <folder>" % shown)
    return 0


def part_look(old, key):
    """The name of a copied part's model and pictures: as long as the original's, different for each key."""
    n, text = murmur3_32(key.encode()), ""
    while n:
        n, r = divmod(n, 36)
        text += "0123456789abcdefghijklmnopqrstuvwxyz"[r]
    return ("M" + text.ljust(7, "0") + re.sub(r"[^A-Za-z0-9]", "", key) + "0" * len(old))[:len(old)]


def cmd_part_clone(a):
    romfs = Path(find_romfs(a.romfs))
    new = a.new_key
    if not PLACE_KEY.fullmatch(new):
        raise SystemExit("The new name must be letters, digits and _ (start with a letter, at most 48).")
    stock = table_look(rsdb_path(romfs, "MiiParts")).root
    row = next((r for r in stock if r["FileName"].lower() == a.source.strip().lower()), None)
    if row is None:
        near = [r["FileName"] for r in stock if a.source.lower() in r["FileName"].lower()][:8]
        raise SystemExit("No Mii part %r.%s" % (a.source, (" Did you mean: " + ", ".join(near)) if near else " ltdkit part list shows them."))
    kind = row["Category"]
    if kind not in FLAT_PARTS + SOLID_PARTS or row["PartsIndex"] < 0:
        raise SystemExit("%s is a %s: this one can't be copied. These types can: %s." % (row["FileName"], kind, ", ".join(sorted(FLAT_PARTS + SOLID_PARTS))))
    if not (row["TextureName"] if kind in FLAT_PARTS else row["ModelUnit"]["Fmdb"]):
        raise SystemExit("%s is the empty %s, so there is nothing to copy." % (row["FileName"], kind))
    # the lists it goes in: hair is in one with all hair and in one of its kind (back hair with the number of its ribbon: none)
    lists = [("Hair", 1), ("HairBack", 65536) if row["FileName"].startswith("HairBack") else ("HairAll", 1)] if kind == "Hair" else [(kind, 1)]
    now = table_now(romfs, a.mod, PARTS_TABLE).root
    if any(r["__RowId"] == PART_ROW % new or r["FileName"].lower() == new.lower() for r in now):
        raise SystemExit("The Mii part %s already exists (in the game, or cloned into this mod before)." % new)

    # its number: the same one every time for the same name, so a Mii keeps its part when the mod is built again
    first = max(r["PartsIndex"] for r in stock if r["Category"] == kind) + 1
    last = HAIR_LAST if kind == "Hair" else PART_LAST
    used = {r["PartsIndex"]: r["FileName"] for r in now if r["Category"] == kind}
    if a.index is not None:
        index = a.index
        if not first <= index <= last or index in used:
            raise SystemExit("--index must be a free number, %d to %d%s." % (first, last, " (%d is %s's)" % (index, used[index]) if index in used else ""))
    else:
        room = last + 1 - first
        index = next((i for i in (first + (murmur3_32(new.encode()) + n) % room for n in range(room)) if i not in used), None)
        if index is None:
            raise SystemExit("All %d free numbers for %s are used by this mod." % (room, kind))

    # its pictures and icons: added to the shared files, painted later
    added = dict(row, __RowId=PART_ROW % new, FileName=new, PartsIndex=type(row["PartsIndex"])(index), IsVisibleInEditor=True)
    names = {PARTS_PACK: [("TextureName", "%s"), ("NoLipTextureName", "%s_NoLip")],
             ICONS_PACK: [("EditorIconName", "MiiEditor_Face_%s_Uit"), ("EditorMaskIconName", "MiiEditor_Face_%scolor_Uit")]}
    written, copies, pictures = [], {}, []
    if kind in SOLID_PARTS:
        del names[PARTS_PACK]
        old = row["ModelUnit"]["Fmdb"].split("/")[-3]           # Work/Model/Mii/MiiNose/MiiNose03/output/MiiNose03.fmdb
        look = part_look(old, new)
        if (romfs / "Model" / (look + ".bfres.zs")).is_file() or (Path(a.mod) / "romfs/Model" / (look + ".bfres.zs")).is_file():
            raise SystemExit("The name %s is taken: choose another one." % look)
        for f in [romfs / "Model" / (old + ".bfres.zs")] + sorted((romfs / "Tex").glob(old + "[_.]*")) + sorted((romfs / "Tex/Lo").glob(old + "[_.]*")):
            rel = f.relative_to(romfs).as_posix()
            nrel = rel[:-len(f.name)] + look + f.name[len(old):]
            write_mod_file(a.mod, nrel, rename_look(zs.read(f), old, look))
            written.append(nrel)
            copies[nrel] = rel
            if rel.startswith("Tex/"):
                pictures.append(nrel)
        for field in ("ModelUnit", "ModelUnitForHat", "FlippedModelUnit", "FlippedModelUnitForHat"):
            if isinstance(row.get(field), dict):                 # (a moving hairstyle keeps the original's cloth physics file)
                added[field] = look_fix_refs(row[field], old, look)
    for rel, fields in names.items():
        pack = bntx.Bntx.parse(table_current(romfs, a.mod, rel))
        have = {x.name for x in pack.textures}
        for field, shape in fields:
            if row[field] and row[field] in have:
                added[field] = shape % new
                if added[field] in have:
                    raise SystemExit("The name %s is taken in %s: choose another one." % (added[field], rel))
                pack.add(added[field], row[field])
                copies["%s#%s" % (rel, added[field])] = "%s#%s" % (rel, row[field])
        write_mod_file(a.mod, rel, pack.build())
        written.append(rel)
    written.append(add_rows(romfs, a.mod, "MiiParts", [added]))
    for name, unit in lists:
        order = part_order(romfs, a.mod, name)
        if order is not None:
            rel, doc, numbers = order
            numbers.append(type(numbers[0])(index * unit))
            write_mod_file(a.mod, rel, doc.build())
            written.append(rel)
    record_copies(a.mod, copies)
    print("%s -> %s: %s number %d, at the end of the Mii editor's list." % (row["FileName"], new, kind, index))
    if kind in FLAT_PARTS:
        print("Paint it:   ltdkit tex export %s --name \"%s*\" --mod %s --out <folder>" % (PARTS_PACK, new, a.mod))
    elif pictures:
        print("Paint it:   ltdkit tex export \"Tex/%s_*\" --mod %s --out <folder>   (Tex/Lo/%s is the small version seen from far away)" % (look, a.mod, look))
    else:
        print("It has no pictures: only its shape can be changed.")
    if kind in SOLID_PARTS:
        print("Reshape it: ltdkit model export %s --mod %s --out <folder>, change the OBJ in Blender, then ltdkit model build <folder> --mod %s" % (look, a.mod, a.mod))
    print("Its icon:   ltdkit tex export %s --name \"*_%s*\" --mod %s --out <folder>" % (ICONS_PACK, new, a.mod))
    print("Then edit the PNGs (same size), and: ltdkit tex build <folder> --mod %s" % a.mod)
    finish_mod(a.mod, romfs, a, written, "the commands you ran")
    manifest = Path(a.mod) / "mod.json"                    # the launchers check it against the other mods' parts
    m = json.loads(manifest.read_text(encoding="utf-8"))
    m["parts"] = [c for c in m.get("parts", []) if c.get("key") != new] + [{"key": new, "type": kind, "index": index}]
    manifest.write_text(json.dumps(m, indent=2) + "\n", encoding="utf-8")
    return 0


# ---------------------------------------------------------------- clothing (RSDB Cloth, ClothModelParam, ClothParam, Price)
# A piece of clothing is a row of RSDB/Cloth: its key, the key's murmur3, ClothIndex (its slot in the save) and the hashes of
# its rows in ClothModelParam (model, colours) and ClothParam (season, gender, ...). Its pictures are Tex/<look>_*.bntx.zs and
# Tex/Lo/<look>*.bntx.zs, where <look> is the model's name, or TextureProjectName when several clothes share one model (52
# shirts do); its icons are Icon/<key>_NN.bntx.zs and its name is the label <key> in ReplaceMsg/Cloth<Type>_Name.msbt.
# The save (Player.sav) has 1200 slots of 16 colours; the game's own clothes use slots 0 to 1077.
CLOTH_SLOTS, CLOTH_COLOURS = 1200, 16
CLOTH_STATE, CLOTH_COUNT, CLOTH_SEEN, CLOTH_GOT = 0xd273ad77, 0x90b00fdb, 0xf7636547, 0xf35d7ae9      # fields of Player.sav, one entry per slot and colour
CLOTH_ROWS = {"ModelHash": ("ClothModelParam", "Work/Data/ClothModelParam/%s.data__ClothModelParam.gyml"),
              "ParamHash": ("ClothParam", "Work/Data/ClothParam/%s.data__ClothParam.gyml")}
CLOTH_PRICE = "Work/Component/Price/%s.actor__PriceParam.gyml"


def cloth_names(romfs):
    """English names of the clothes: {key: name}."""
    s, out = load_archive(romfs, "USen"), {}
    tags = tag_names(s)
    for n in s.names():
        if re.fullmatch(r"ReplaceMsg/Cloth[A-Za-z]+_Name\.msbt", n):
            m = msbt.Msbt.parse(s.get(n), tags)
            out.update((m.label_of(i), re.sub(r"\{\{[^}]*\}\}", "", x).strip()) for i, x in enumerate(m.texts))
    return out


def swinging(romfs, unit):
    """The bones of a model that the game's physics move: its .phcl file names them. [] for one that does not swing."""
    f = Path(romfs) / "Phive/Cloth" / (path_stem(unit.get("PhivePhcl") or "-") + ".Nin_NX_NVN.bphcl")
    model = Path(romfs) / "Model" / (path_stem(unit.get("Fmdb") or "-") + ".bfres.zs")
    if not f.is_file() or not model.is_file():
        return []
    data, r = f.read_bytes(), rig.Rig(zs.read(model))
    bones = [b[0] for b in r.bones(r.models()[0])]
    known = [b for b in bones if b.encode() + b"\0" in data and not re.match(r"Skl_|Spine|Neck|Hip|Waist$|Root|Head$|Head_|Z_|Headwear_Root", b)]
    return known


def cmd_cloth_list(a):
    romfs = find_romfs(a.romfs)
    names = cloth_names(romfs)
    models = {r["__RowId"]: r for r in load_rsdb(romfs, "ClothModelParam").root}
    prices = {r["__RowId"]: r.get("Price") for r in load_rsdb(romfs, "Price").root}
    shown = 0
    print("%-44s %-10s %7s %7s  %-6s %s" % ("key", "type", "colours", "price", "model", "name"))
    for r in load_rsdb(romfs, "Cloth").root:
        key, en = r["__RowId"], names.get(r["__RowId"], "")
        if r["Usage"] != "Cloth" or (a.match and not any(fnmatch.fnmatch(x.lower(), a.match.lower()) for x in (key, en))):
            continue
        m = models[r["ModelHash"]]
        price = prices.get(CLOTH_PRICE % r["PriceKey"])
        if a.swings:
            bones = swinging(romfs, m["ModelUnit"])
            if not bones:
                continue
            en += "   swings: " + ", ".join(bones)
        print("%-44s %-10s %7d %7s  %-6s %s" % (key, r["Type"], len(m["ColorVariation"]), "" if price is None else price,
                                               "own" if m["ModelUnit"]["ModelResName"] == key else "shared", en))
        shown += 1
    print("%d piece(s) of clothing. Copy one under a new key: ltdkit cloth clone <key> --as <new key> --mod <folder>" % shown)
    return 0


def cloth_look(old, key):
    """The copy's picture (and model) name: as long as the original's and with its ending, see look_name; different for each key."""
    keep = min(8, len(old) // 2)
    room = len(old) - keep
    return ("Mod%08x" % murmur3_32(key.encode()) + re.sub(r"[^A-Za-z0-9]", "", key) + "0" * room)[:room] + old[-keep:]


def cloth_file_colour(name, look):
    """The colour a picture file belongs to (<look>_Body_Alb.03.bntx.zs, <look>.03.bntx.zs: 3), None for all colours."""
    m = re.fullmatch(re.escape(look) + r"(?:_[A-Za-z0-9_]+)?\.(\d\d)\.bntx\.zs", name)
    return int(m.group(1)) if m else None


PARSED = {}                                       # tables read before, as they were on disk: only to look at, never to change


def table_look(path):
    """A table to look at: the same one is not read twice."""
    path = Path(path)
    now = (path.stat().st_mtime_ns, path.stat().st_size)
    if PARSED.get(path, (None,))[0] != now:
        PARSED[path] = (now, byml.Document.parse(zs.read(path)))
    return PARSED[path][1]


def table_now(romfs, mod, rel):
    own = Path(mod) / "romfs" / rel if mod else None
    return table_look(own if own is not None and own.is_file() else Path(romfs) / rel)


def add_rows(romfs, mod, table, rows):
    """Rows added to a table of the mod (as an earlier step left it, else the game's), in the table's order."""
    rel = "RSDB/%s.Product.100.rstbl.byml.zs" % table
    old = table_now(romfs, mod, rel)
    doc = byml.Document(sorted(old.root + rows, key=row_order), old.version, old.big_endian, old.share)
    doc.source = getattr(old, "source", None)
    path = write_mod_file(mod, rel, doc.build())
    PARSED[path] = ((path.stat().st_mtime_ns, path.stat().st_size), doc)
    return rel


def row_order(r):
    k = r["__RowId"]
    return (0, k, b"") if isinstance(k, int) else (1, 0, k.encode())


# Under its clothes a Mii's body (Model/BodyBaseDefault) has 12 parts, and every piece of clothing hides some of them, so that the
# body does not poke through: ClothModelParam's BodyBaseCutline names one of the lists in the Miis' system file. The game's code
# knows these 18 lists and ignores any other, so a new list would do nothing. Our names for them, by the game's number:
CUTOUTS_FILE = "Parameter/MiiSystem/System.mii__SystemParam.bgyml"
BODY_PARTS = ("shoulder", "chest", "arm", "elbow", "hand", "waist", "hip", "thigh", "knee", "leg", "foot", "sole")
CUTOUT_NAMES = {2895499086: "none", 7773049: "puff-sleeves", 3312601720: "sleeves", 3671851183: "vest", 889516920: "jacket", 3296514992: "shorts",
                213267116: "wide-trousers", 1044857014: "long-skirt", 4028861998: "dress", 877064112: "puff-dress", 4005144861: "sleeved-dress",
                710665026: "long-dress", 381437363: "sleeved-long-dress", 3342633258: "kimono", 1032020994: "shoes", 1655958036: "boots",
                753424487: "all-but-hands", 1517876668: "everything"}


def cutouts(romfs):
    """{name: (the game's number, the parts of the body it hides)}, as the game's own file says."""
    parts = {murmur3_32(("Body" + p.capitalize()).encode()): p for p in BODY_PARTS}
    game = byml.Document.parse((Path(romfs) / CUTOUTS_FILE).read_bytes()).root["BodyBaseCutline"]
    return {CUTOUT_NAMES.get(h, "0x%08x" % h): (h, tuple(sorted((parts[m] for m in row["Mesh"]), key=BODY_PARTS.index))) for h, row in
            sorted(game.items(), key=lambda x: (len(x[1]["Mesh"]), x[0]))}


def cloth_row(romfs, mod, wanted):
    """A piece of clothing of the mod or the game by its key or English name; None if there is none."""
    rows = {r["__RowId"]: r for r in table_now(romfs, mod, "RSDB/Cloth.Product.100.rstbl.byml.zs").root}
    return rows.get(wanted) or next((rows[k] for k, n in cloth_names(romfs).items() if k in rows and n.lower() == wanted.strip().lower()), None)


def cloth_model(romfs, mod, row):
    return next(r for r in table_now(romfs, mod, "RSDB/ClothModelParam.Product.100.rstbl.byml.zs").root if r["__RowId"] == row["ModelHash"])


def cutout_of(romfs, mod, wanted):
    """(the game's number, name, hidden parts) for a cutout's name, a list of parts (chest,arm), or a piece of clothing that has the right one."""
    known = cutouts(romfs)
    said = lambda parts: ", ".join(parts) or "nothing"
    word = wanted.strip().lower()
    if word in known:
        return known[word][0], word, known[word][1]
    parts = [p.strip() for p in word.split(",") if p.strip()]
    parts = [p if p in BODY_PARTS else {"feet": "foot", "calves": "leg", "calf": "leg", "hips": "hip"}.get(p, p[:-1]) for p in parts]
    if parts and all(p in BODY_PARTS for p in parts):
        want = set(parts)
        for name, (h, has) in known.items():
            if set(has) == want:
                return h, name, has
        less = max((x for x in known.items() if set(x[1][1]) < want), key=lambda x: len(x[1][1]))
        more = min((x for x in known.items() if set(x[1][1]) > want), key=lambda x: len(x[1][1]))
        raise SystemExit("The game has no cutout that hides exactly %s. The closest ones:\n  --hide %s   hides %s\n  --hide %s   hides %s\nltdkit cloth cutouts shows all of them."
                         % (said(sorted(want, key=BODY_PARTS.index)), less[0], said(less[1][1]), more[0], said(more[1][1])))
    row = cloth_row(romfs, mod, wanted)
    if row is None:
        raise SystemExit("--hide %s: that is no cutout (ltdkit cloth cutouts), no list of parts (%s) and no clothing (ltdkit cloth list)." % (wanted, ",".join(BODY_PARTS)))
    h = cloth_model(romfs, mod, row)["BodyBaseCutline"]
    return next((int(h), name, has) for name, (x, has) in known.items() if x == h)


def cmd_cloth_cutouts(a):
    romfs = find_romfs(a.romfs)
    names = cloth_names(romfs)
    models = {r["__RowId"]: r["BodyBaseCutline"] for r in load_rsdb(romfs, "ClothModelParam").root}
    users = {}
    for r in load_rsdb(romfs, "Cloth").root:
        if r["Usage"] == "Cloth" and names.get(r["__RowId"]):
            users.setdefault(models[r["ModelHash"]], []).append(names[r["__RowId"]])
    print("%-19s %7s  %-62s %s" % ("cutout", "clothes", "hides", "for example"))
    for name, (h, parts) in cutouts(romfs).items():
        own = users.get(h, [])
        print("%-19s %7d  %-62s %s" % (name, len(own), ", ".join(parts) or "nothing", ", ".join(own[:2])))
    print("Use one: ltdkit cloth clone ... --hide <cutout>, or for a piece you have: ltdkit cloth cutout <key> --hide <cutout> --mod <folder>")
    print("--hide also takes the parts (chest,arm) or a piece of clothing that has the right one.")
    return 0


def cmd_cloth_cutout(a):
    romfs = find_romfs(a.romfs)
    row = cloth_row(romfs, a.mod, a.key)
    if row is None:
        raise SystemExit("No clothing %r in the game or in %s. ltdkit cloth list shows the game's." % (a.key, a.mod))
    h, name, parts = cutout_of(romfs, a.mod, a.hide)
    rel = "RSDB/ClothModelParam.Product.100.rstbl.byml.zs"
    old = table_now(romfs, a.mod, rel)
    model = cloth_model(romfs, a.mod, row)
    if model["BodyBaseCutline"] == h:
        print("%s has the cutout %s already: it hides %s." % (row["__RowId"], name, ", ".join(parts) or "nothing"))
        return 0
    doc = byml.Document([dict(r, BodyBaseCutline=type(r["BodyBaseCutline"])(h)) if r is model else r for r in old.root], old.version, old.big_endian, old.share)
    doc.source = getattr(old, "source", None)
    path = write_mod_file(a.mod, rel, doc.build())
    PARSED[path] = ((path.stat().st_mtime_ns, path.stat().st_size), doc)
    finish_mod(a.mod, romfs, a, [rel], "the commands you ran")
    print("%s: cutout %s, hides %s." % (row["__RowId"], name, ", ".join(parts) or "nothing"))
    return 0


def pack_cutouts(romfs, mod, steps):
    """The recipe with its cutouts as changes of table rows, which every LTDSDK since 0.2.0 can build; and the files with them."""
    out, files = [], {}
    for s in steps:
        if s["do"] not in ("cloth clone", "cloth cutout") or not s.get("hide"):
            out.append(s)
            continue
        if s["do"] == "cloth clone":
            out.append({k: v for k, v in s.items() if k != "hide"})
            key, model = s["as"], murmur3_32((CLOTH_ROWS["ModelHash"][1] % s["as"]).encode())
        else:
            row = cloth_row(romfs, mod, s["key"])
            own = next((x for x in steps if x["do"] in ("cloth clone", "cloth sign") and x.get("as") == s["key"]), None)
            if row is None and own is None:
                raise SystemExit("cloth cutout: no clothing %r in the game or in this mod." % s["key"])
            key, model = s["key"] if own else row["__RowId"], murmur3_32((CLOTH_ROWS["ModelHash"][1] % s["key"]).encode()) if own else int(row["ModelHash"])
        folder = "cutouts/" + key
        files[folder + "/ClothModelParam" + ROWS_SUFFIX] = (bymljson.dumps({"table": "RSDB/ClothModelParam.Product.100.rstbl.byml.zs",
            "change": byml.HashDict({model: {"BodyBaseCutline": byml.U32(cutout_of(romfs, mod, s["hide"])[0])}}, 32)}) + "\n").encode("utf-8")
        step = {"do": "data build", "dir": folder}
        if step not in out:
            out.append(step)
    return out, files


def cmd_cloth_clone(a):
    romfs = Path(find_romfs(a.romfs))
    new = a.new_key
    if not PLACE_KEY.fullmatch(new):
        raise SystemExit("The new key must be letters, digits and _ (start with a letter, at most 48).")
    clothes = table_now(romfs, a.mod, "RSDB/Cloth.Product.100.rstbl.byml.zs").root
    names = cloth_names(romfs)
    stock = {r["__RowId"]: r for r in table_look(rsdb_path(romfs, "Cloth")).root}
    src = a.source if a.source in stock else next((k for k, n in names.items() if k in stock and n.lower() == a.source.strip().lower()), None)
    if src is None:
        near = [k for k in stock if a.source.lower() in k.lower() or a.source.lower() in names.get(k, "").lower()][:8]
        raise SystemExit("No clothing %r.%s" % (a.source, (" Did you mean: " + ", ".join(near)) if near else " ltdkit cloth list shows it."))
    row = stock[src]
    if row["Usage"] != "Cloth":
        raise SystemExit("%s is not a normal piece of clothing (%s), so it can't be copied." % (src, row["Usage"]))
    if any(r["__RowId"] == new or r["KeyHash"] == murmur3_32(new.encode()) for r in clothes):
        raise SystemExit("Clothing %s already exists (in the game, or cloned into this mod before)." % new)

    # its slot in the save: the same one every time for the same key, so a wardrobe stays right when the mod is built again
    first = max(r["ClothIndex"] for r in stock.values()) + 1
    used = {r["ClothIndex"]: r["__RowId"] for r in clothes}
    if a.index is not None:
        index = a.index
        if not first <= index < CLOTH_SLOTS or index in used:
            raise SystemExit("--index must be a free slot, %d to %d%s." % (first, CLOTH_SLOTS - 1, " (%d is %s's)" % (index, used[index]) if index in used else ""))
    else:
        free = [first + (murmur3_32(new.encode()) + i) % (CLOTH_SLOTS - first) for i in range(CLOTH_SLOTS - first)]
        index = next((i for i in free if i not in used), None)
        if index is None:
            raise SystemExit("All %d free clothing slots are used by this mod." % (CLOTH_SLOTS - first))

    model = next(r for r in table_look(rsdb_path(romfs, "ClothModelParam")).root if r["__RowId"] == row["ModelHash"])
    hide = cutout_of(romfs, a.mod, a.hide) if a.hide else None
    colours = len(model["ColorVariation"])
    if a.colors is not None:
        if not 1 <= a.colors <= colours:
            raise SystemExit("--colors: %s has %d colour(s), so 1 to %d." % (src, colours, colours))
        colours = a.colors
    written, copies = [], {}

    def put(rel, data, source):
        write_mod_file(a.mod, rel, data)
        written.append(rel)
        copies[rel] = source

    # its own pictures, and its own model when no other piece uses the original's
    unit = dict(model["ModelUnit"])
    shared = bool(unit["TextureProjectName"])
    old = unit["TextureProjectName"] or unit["ModelResName"]
    look = cloth_look(old, new)
    if list((romfs / "Tex").glob(look + "*")) or (romfs / "Model" / (look + ".bfres.zs")).is_file():
        raise SystemExit("The name %s is taken in the game: choose another key." % look)
    if shared:
        unit["TextureProjectName"] = look
    else:
        data, _ = swap_name(zs.read(romfs / "Model" / (old + ".bfres.zs")), old, look)
        put("Model/%s.bfres.zs" % look, data, "Model/%s.bfres.zs" % old)
        unit = {k: v.replace("/" + old + "/", "/" + look + "/").replace("/output/" + old, "/output/" + look) if k.startswith("Fmdb")
                else look + v[len(old):] if k.startswith("Model") and v.startswith(old) else v for k, v in unit.items()}
    pictures = 0
    for f in sorted((romfs / "Tex").glob(old + "*.bntx.zs")) + sorted((romfs / "Tex" / "Lo").glob(old + "*.bntx.zs")):
        if f.name[len(old)] not in "_." or (cloth_file_colour(f.name, old) or 0) >= colours:
            continue
        rel = f.relative_to(romfs).as_posix()
        data, _ = swap_name(zs.read(f), old, look)
        put(rel[:-len(f.name)] + look + f.name[len(old):], data, rel)
        pictures += 1
    renamed_icons = True
    for i in range(colours):
        rel = "Icon/%s_%02d.bntx.zs" % (src, i)
        if (romfs / rel).is_file():
            data, ok = rename_bntx_texture(zs.read(romfs / rel), "%s_%02d" % (src, i), "%s_%02d" % (new, i))
            renamed_icons = renamed_icons and ok
            put("Icon/%s_%02d.bntx.zs" % (new, i), data, rel)

    # its rows
    added = dict(row, __RowId=new, KeyHash=type(row["KeyHash"])(murmur3_32(new.encode())), PriceKey=new)
    added["ClothIndex"], added["OldClothIndex"] = type(row["ClothIndex"])(index), type(row["OldClothIndex"])(-1)
    for field, (name, path) in CLOTH_ROWS.items():
        base = next(r for r in table_look(rsdb_path(romfs, name)).root if r["__RowId"] == row[field])
        added[field] = type(row[field])(murmur3_32((path % new).encode()))
        copy = dict(base, __RowId=type(base["__RowId"])(added[field]))
        if name == "ClothModelParam":
            copy["ModelUnit"], copy["ColorVariation"] = unit, base["ColorVariation"][:colours]
            if hide:
                copy["BodyBaseCutline"] = type(base["BodyBaseCutline"])(hide[0])
        written.append(add_rows(romfs, a.mod, name, [copy]))
    written.append(add_rows(romfs, a.mod, "Cloth", [added]))
    price = next((r for r in table_look(rsdb_path(romfs, "Price")).root if r["__RowId"] == CLOTH_PRICE % row["PriceKey"]), None)
    if price is not None:
        copy = dict(price, __RowId=CLOTH_PRICE % new)
        if a.price is not None:
            copy["Price"] = type(price["Price"])(a.price)
        written.append(add_rows(romfs, a.mod, "Price", [copy]))
    elif a.price is not None:
        print("Note: %s has no price in the game, so --price changed nothing." % src)

    # its name, in every language the game has (word information such as "a / an" is taken over from the original)
    file = "ReplaceMsg/Cloth%s_Name.msbt" % row["Type"]
    for lang in [a.lang] if a.lang else LANGS:
        try:
            rel = "Mals/" + mals_path(romfs, lang).name
        except SystemExit:
            continue                               # (a dump without this language)
        s = sarc.Sarc.parse(table_current(romfs, a.mod, rel))
        if file not in s.names():
            continue
        m = msbt.Msbt.parse(s.get(file), tag_names(s))
        try:
            text = m.texts[m.index_of(src)]
        except KeyError:
            continue
        if a.title:
            text = re.match(r"(?:\{\{[^}]*\}\})*", text).group(0) + a.title
        m.add(new, text)
        s.set(file, m.build())
        write_mod_file(a.mod, rel, s.build())
        written.append(rel)

    print("%s -> %s: slot %d, %d colour(s), %s, %d picture file(s)." % (src, new, index, colours, "the shared model %s" % unit["ModelResName"] if shared and unit["ModelResName"]
          else "no model (it is painted on the body)" if shared else "a model of its own (%s)" % look, pictures))
    if hide:
        print("Cutout %s: under it the Mii's body hides %s." % (hide[1], ", ".join(hide[2]) or "nothing"))
    if not renamed_icons:
        print("Note: the icons' textures keep their names: they are not called %s_NN." % src)
    print("Paint it:   ltdkit tex export \"Tex/%s_*\" --mod %s --out <folder>, edit the PNGs (same size), then ltdkit tex build <folder> --mod %s" % (look, a.mod, a.mod))
    print("Its icons:  ltdkit tex export \"Icon/%s_*\" --mod %s --out <folder>   (Tex/Lo/%s* is the small version seen from far away)" % (new, a.mod, look))
    record_copies(a.mod, copies)
    finish_mod(a.mod, romfs, a, written, "the commands you ran")
    manifest = Path(a.mod) / "mod.json"                    # the launcher puts it in the island's wardrobe before a visit
    m = json.loads(manifest.read_text(encoding="utf-8"))
    m["clothes"] = [c for c in m.get("clothes", []) if c.get("key") != new] + [{"key": new, "index": index, "colors": colours, "give": a.give}]
    manifest.write_text(json.dumps(m, indent=2) + "\n", encoding="utf-8")
    print("mod.json: LTDLauncher puts %s in the island's wardrobe before the first visit with this mod." % ("%d of each colour" % a.give if a.give else "it"))
    return 0


def cloth_entries(mods):
    """[(key, slot, colours, how many to give)] of mods' mod.json files; refuses two pieces in one slot."""
    out, slots = [], {}
    for mod in mods:
        m = read_manifest(mod)
        if m is None:
            raise SystemExit("%s has no mod.json." % mod)
        for c in m.get("clothes") or []:
            key, index, colours, give = (c.get("key"), c.get("index"), c.get("colors"), c.get("give", 1)) if isinstance(c, dict) else (None,) * 4
            if not isinstance(key, str) or not PLACE_KEY.fullmatch(key) or any(type(x) is not int for x in (index, colours, give)) \
                    or not 0 <= index < CLOTH_SLOTS or not 1 <= colours <= CLOTH_COLOURS or not 0 <= give <= 999:
                raise SystemExit("%s: mod.json \"clothes\" is not valid (ltdkit cloth clone writes it)." % (m.get("name") or mod))
            other = slots.setdefault(index, (key, m.get("name") or str(mod)))
            if other[0] != key:
                raise SystemExit("%s (%s) and %s (%s) use the same clothing slot, %d. Untick one of the mods, or build one again with ltdkit cloth clone --index <another slot>."
                                 % (other[0], other[1], key, m.get("name") or mod, index))
            if (key, index, colours, give) not in out:
                out.append((key, index, colours, give))
    return out


SIGN = "ClothHeadwearOrnamentTopFlower"            # sits on top of the head, and its picture has a cut-out mask


def sign_pictures(im):
    """{ending: picture} of a sign: its colours (carried on under the see-through part, so no dark edge shows), its outline, a smooth surface."""
    from PIL import Image
    im = im.convert("RGBA")
    a, soft, colours = im.getchannel("A"), im.convert("RGBa"), Image.new("RGB", im.size, (255, 255, 255))
    clear = lambda x: x.getchannel("A").point(lambda v: 255 if v > 8 else 0)
    for n in (4, 8, 16, 32, 64, 128):
        small = soft.resize((n, n), Image.BOX).convert("RGBA")
        colours.paste(small.convert("RGB").resize(im.size, Image.NEAREST), mask=clear(small).resize(im.size, Image.NEAREST))
    colours.paste(im.convert("RGB"), mask=clear(im))
    return {"Alb.00": colours.convert("RGBA"), "Msk": Image.merge("RGBA", (a, a, a, a)), "Nrm": Image.new("RGBA", im.size, (128, 128, 0, 255)), "Mic": Image.new("RGBA", im.size, (255, 0, 255, 255))}


def cmd_cloth_sign(a):
    """A flat sheet with any picture above the head, cut out where the picture is see-through: a new piece of headwear."""
    import contextlib
    import io
    from PIL import Image
    pictures = sorted(p for p in Path(a.dir).glob("*.png"))
    if len(pictures) != 1:
        raise SystemExit("%s: put one .png there, your sign (%d found)." % (a.dir, len(pictures)))
    im = Image.open(pictures[0]).convert("RGBA")
    if not im.getchannel("A").getbbox():
        raise SystemExit("%s is see-through everywhere." % pictures[0])
    if not (0.05 <= a.width <= 3 and -1 <= a.up <= 2):
        raise SystemExit("--width: 0.05 to 3, --up: -1 to 2 (a Mii is about 1.2 high).")
    height = a.width * im.height / im.width
    size = next(n for n in (16, 32, 64, 128, 256, 512, 1024) if n >= min(1024, max(im.size)))      # the game's pictures are 16, 32, 64 ... wide
    square = im.resize((size, size), Image.LANCZOS)             # the sheet has the picture's shape, so the picture itself may be square
    romfs, ran = str(find_romfs(a.romfs)), io.StringIO()
    look = cloth_look(SIGN, a.new_key)
    x, y = a.width / 2, a.up
    w = gltf.Writer("LTDSDK")
    sheet = [(-x, y, .004), (x, y, .004), (x, y + height, .004), (-x, y + height, .004), (x, y, -.004), (-x, y, -.004), (-x, y + height, -.004), (x, y + height, -.004)]
    attributes = {"POSITION": w.add(sheet, "VEC3", target=34962, box=True), "NORMAL": w.add([(0, 0, 1)] * 4 + [(0, 0, -1)] * 4, "VEC3", target=34962),
                  "TEXCOORD_0": w.add([(0, 1), (1, 1), (1, 0), (0, 0)] * 2, "VEC2", target=34962)}      # readable from both sides
    name = look + "__mt_Body"
    w.doc.update(nodes=[{"name": name, "mesh": 0}], scenes=[{"nodes": [0]}], scene=0,
                 meshes=[{"name": name, "primitives": [{"attributes": attributes, "indices": w.add([0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7], "SCALAR", "H", 34963)}]}])
    named = [x for k, v in (("--id", a.id), ("--name", a.name)) if v for x in (k, v)] + ["--game-version", a.game_version]
    with tempfile.TemporaryDirectory(prefix="ltdsign-") as tmp:
        tmp = Path(tmp)
        try:
            with contextlib.redirect_stdout(ran):
                main(["--romfs", romfs, "cloth", "clone", SIGN, "--as", a.new_key, "--mod", a.mod, "--colors", "1", "--give", str(a.give)] + (["--title", a.title] if a.title else [])
                     + (["--price", str(a.price)] if a.price is not None else []) + (["--index", str(a.index)] if a.index is not None else []) + named)
                model = tmp / "shape" / "Model" / (look + ".bfres.zs") / (look + ".glb")
                model.parent.mkdir(parents=True)
                model.write_bytes(w.build())
                for end, picture in sign_pictures(square).items():
                    p = tmp / "tex" / "Tex" / ("%s_Body_%s.bntx.zs" % (look, end)) / ("%s_Body_%s.png" % (look, end))
                    p.parent.mkdir(parents=True)
                    picture.save(p)
                icon = "%s_00" % a.new_key
                n = bntx.Bntx.parse(zs.read(Path(a.mod) / "romfs" / "Icon" / (icon + ".bntx.zs"))).textures[0].width
                small = im.crop(im.getchannel("A").getbbox())
                small.thumbnail((n * 7 // 8, n * 7 // 8), Image.LANCZOS)
                whole = Image.new("RGBA", (n, n), (0, 0, 0, 0))
                whole.paste(small, ((n - small.width) // 2, (n - small.height) // 2))
                p = tmp / "tex" / "Icon" / (icon + ".bntx.zs") / (icon + ".png")
                p.parent.mkdir(parents=True)
                whole.save(p)
                main(["--romfs", romfs, "model", "build", str(tmp / "shape"), "--mod", a.mod] + named)
                main(["--romfs", romfs, "tex", "build", str(tmp / "tex"), "--mod", a.mod, "--resize"] + named)
        except SystemExit as e:
            if e.code:
                raise
    print("%s: a flat sign from %s, %.2f wide and %.2f high, %.2f above the head's middle. It is a new piece of headwear, see-through where the picture is." % (a.new_key, pictures[0].name, a.width, height, a.up))
    return 0


def cmd_cloth_unlock(a):
    """Puts mods' clothes in an island's wardrobe, once: a colour the island has met already keeps its state and count."""
    import time
    romfs = Path(find_romfs(a.romfs))
    entries = cloth_entries(a.mod)
    if not entries:
        print("No clothes in %s." % ", ".join(a.mod))
        return 0
    stock = {r["ClothIndex"]: r["__RowId"] for r in load_rsdb(romfs, "Cloth").root}
    path, save = player_save(a.profile, romfs)
    lock, got = murmur3_32(b"Lock"), murmur3_32(b"Obtained")
    at = {}
    for field in (CLOTH_STATE, CLOTH_COUNT, CLOTH_SEEN, CLOTH_GOT):
        if field not in save.table or struct.unpack_from("<I", save.data, save.table[field][1])[0] != CLOTH_SLOTS * CLOTH_COLOURS:
            raise SystemExit("This save has no clothing list the SDK knows (field %08x)." % field)
        at[field] = save.table[field][1] + 4
    done, now = 0, int(time.time())
    for key, index, colours, give in entries:
        if index in stock:
            raise SystemExit("%s: slot %d belongs to the game's own %s." % (key, index, stock[index]))
        fresh = 0
        for i in range(index * CLOTH_COLOURS, index * CLOTH_COLOURS + colours):
            if struct.unpack_from("<I", save.data, at[CLOTH_STATE] + 4 * i)[0] != lock:
                continue
            struct.pack_into("<I", save.data, at[CLOTH_STATE] + 4 * i, got)
            struct.pack_into("<i", save.data, at[CLOTH_COUNT] + 4 * i, give)
            struct.pack_into("<Q", save.data, at[CLOTH_SEEN] + 8 * i, now)
            struct.pack_into("<Q", save.data, at[CLOTH_GOT] + 8 * i, now)
            fresh += 1
        done += fresh
        print("%s: %s" % (key, "%d colour(s) put in the wardrobe, %d of each." % (fresh, give) if fresh else "on this island already, nothing to do."))
    if done:
        write_player_save(path, save)
    return 0


# The island's unlock list (Player.sav): field 26a4a909, 512 slots of actor-name hashes (murmur3), with per-slot companion
# fields of the same size beside it (two Lock/New/Arrived/Opened/Obtained states, flags, counters, 64-bit values). The build
# menu offers only what is in this list (19 Dec 2026: a cloned place's data loaded, but it was not offered).
UNLOCK_LIST = 0x26a4a909
_ELEM = {"BoolArray": 0, "IntArray": 4, "UIntArray": 4, "EnumArray": 4, "FloatArray": 4, "Int64Array": 8, "UInt64Array": 8}


murmur3_32 = gamedata.murmur3_32


def unlock_slots(save):
    """The unlock list's fields (the list itself first) as (hash, type, offset of the count)."""
    t, v, e = save.table[UNLOCK_LIST]
    size = e.get("TotalSize")
    return [(h, tt, vv) for h, (tt, vv, ee) in save.table.items() if tt in _ELEM and ee.get("TotalSize") == size and ee.get("SaveFileIndex") == e.get("SaveFileIndex")]


def copy_slot(data, t, v, src, dst):
    if t == "BoolArray":
        sw, dw = v + 4 + (src // 32) * 4, v + 4 + (dst // 32) * 4
        bit = (struct.unpack_from("<I", data, sw)[0] >> (src % 32)) & 1
        w = struct.unpack_from("<I", data, dw)[0] & ~(1 << (dst % 32)) | (bit << (dst % 32))
        struct.pack_into("<I", data, dw, w)
    else:
        n = _ELEM[t]
        data[v + 4 + dst * n:v + 4 + (dst + 1) * n] = data[v + 4 + src * n:v + 4 + (src + 1) * n]


# ---------------------------------------------------------------- foods and the supermarket's daily specials
# Foods are the rows of RSDB/FoodParam (465 in 1.0.0): Name (also the text label in ReplaceMsg/Food_Name.msbt), Price (in
# cents), Type (murmur3 of Food / Dessert / Drinks), Quantity (Low / Middle / High), Temperature (Normal / Hot / Cool), the
# regions that sell it and seasonal dates. The supermarket's DAILY SPECIALS of today are Player.sav field d3c03d76: four
# murmur3 hashes of food Names (found 19 Dec 2026 by searching memory for today's four foods; the save holds the same list).
DAILY_SPECIALS = 0xd3c03d76


def food_rows(romfs):
    rows = byml.Document.parse(zs.read(rsdb_path(romfs, "FoodParam"))).root
    s = load_archive(romfs, "USen")
    m = msbt.Msbt.parse(s.get("ReplaceMsg/Food_Name.msbt"), tag_names(s))
    english = {m.label_of(i): re.sub(r"\{\{[^}]*\}\}", "", t).strip() for i, t in enumerate(m.texts)}
    return [(r, english.get(r["Name"], "")) for r in rows]


def food_key(foods, text):
    """A food by its key (Name, e.g. MaboTofu) or its English name (e.g. "mapo tofu"), case ignored."""
    t = text.strip().lower()
    for r, en in foods:
        if r["Name"].lower() == t or en.lower() == t:
            return r["Name"]
    near = [en or r["Name"] for r, en in foods if t in (en or "").lower() or t in r["Name"].lower()][:8]
    raise SystemExit("No food %r.%s" % (text, (" Did you mean: " + ", ".join(near)) if near else " (ltdkit food list shows them)"))


def cmd_food_list(a):
    foods = food_rows(find_romfs(a.romfs))
    shown = 0
    print("%-22s %-26s %9s" % ("key", "name", "price"))
    for r, en in sorted(foods, key=lambda x: x[0]["Name"]):
        if a.match and not (fnmatch.fnmatch(r["Name"].lower(), a.match.lower()) or fnmatch.fnmatch(en.lower(), a.match.lower())):
            continue
        print("%-22s %-26s %9s" % (r["Name"], en[:26], "$%d.%02d" % divmod(int(r["Price"]), 100)))
        shown += 1
    print("%d food(s)." % shown)
    return 0


TASTES = ("Sweet", "Salty", "Sour", "Spicy", "Oily", "Awful")
FOOD_KINDS = ("Bread", "Confectionery", "Drink", "Egg", "Fish", "Fruit", "Meat", "Noodle", "Rice", "Vegetable")
FOOD_TABLE = "RSDB/FoodParam.Product.100.rstbl.byml.zs"
FOOD_ROOM = 512                                    # the save keeps so many foods; their pictures are Icon/Food<number>.bntx.zs, 000 to 489 in the game


def number_foods(rows, first):
    """New foods get the numbers behind the game's: the game wants them without a gap. Several mods with foods are numbered through."""
    new = sorted((r for r in rows if int(r["TemporaryId"]) >= first), key=lambda r: (int(r["TemporaryId"]), r["Name"]))
    if first + len(new) > FOOD_ROOM:
        raise SystemExit("Too many new foods: a save holds %d, and %d of them are the game's." % (FOOD_ROOM, first))
    for i, r in enumerate(new):
        r["TemporaryId"] = type(r["TemporaryId"])(first + i)


def put_text(m, label, text):
    """A new message, or the one this mod made before."""
    try:
        m.texts[m.index_of(label)] = text
    except KeyError:
        m.add(label, text)


def food_picture(row):
    return "Icon/Food%03d.bntx.zs" % int(row["TextureId"])


WISHES, WISH_PLACES = "FountainWishListData", 340    # the save remembers this many fountain wishes (the game itself has 268)
GOODS_USED = 850738900                             # GoodsParam's Type of what Miis use (the level-up gifts); the others are treasures
AI_TEXTS = "ProgramMsg/Ai/Ain.msbt"                # what Miis say to themselves


def rsdb_rel(table):
    return "RSDB/%s.Product.100.rstbl.byml.zs" % table


SAVE_LAYOUT = "GameData/GameDataList.Product.100.byml.zs"


def remember(romfs, mod, source, new, offered=True):
    """The save gets a place for a new good or quirk (islands from before the mod, too). offered: it is among the level-up
    gifts from the start, like the game's own once the gift menu is open; a treasure stays locked until somebody finds it."""
    doc = byml.Document.parse(table_current(romfs, mod, SAVE_LAYOUT))
    gamedata.add_member(doc.root, source, new, {murmur3_32(b"Lock"): murmur3_32(b"Opened")} if offered else None)
    write_mod_file(mod, SAVE_LAYOUT, doc.build())
    return SAVE_LAYOUT


def goods_rows(romfs):
    s = load_archive(romfs, "USen")
    m = msbt.Msbt.parse(s.get("ReplaceMsg/Goods_Name.msbt"), tag_names(s))
    english = {m.label_of(i): re.sub(r"\{\{[^}]*\}\}", "", x).strip() for i, x in enumerate(m.texts)}
    return [(r, english.get(r["Name"], "")) for r in load_rsdb(romfs, "GoodsParam").root]


def goods_behaviours(goods_row, conditions, defines):
    """What Miis do with a good: the AIDefine rows whose condition asks for it."""
    ask = {r["__RowId"] for r in conditions if isinstance(r.get("NessessaryGoods"), dict) and r["NessessaryGoods"].get("KeyForGoods") == goods_row["__RowId"]}
    return [r for r in defines if r["ComponentsKey"].get("ExecutionCondition") in ask]


def actors_named(v):
    """The HoldStyle and PutStyle rows a behaviour's row names."""
    if isinstance(v, dict):
        v = v.values()
    if isinstance(v, str):
        return {v} if re.search(r"/(HoldStyle|PutStyle)/", v) else set()
    return set().union(*(actors_named(x) for x in v)) if not isinstance(v, (int, float, bool, type(None))) else set()


GROUPS, GROUP_ACTIONS, DIRECTORS = "GroupActionAndWeightList", "AIParamGroupAction", "MasterModule"     # what several Miis do together: weighted lists -> scenes -> how each one goes


def group_scenes(good, lists, actions, directors, short_films):
    """What several Miis do together with a good: (its directors, its scenes, the lists with nothing else in them, the mixed lists)."""
    own = {r["__RowId"] for r in directors if r["GoodsCondition"]["Goods"]["KeyForGoods"] == good and (short_films or not path_stem(r["__RowId"]).startswith("Demo"))}
    acts = {r["__RowId"] for r in actions if r["MasterModule"] in own}
    own &= {r["MasterModule"] for r in actions}
    rows, only = {r["__RowId"]: r for r in lists}, {}

    def share(key, above=()):
        if key not in only and key in rows:
            every = [(x["Weight"], x["GroupAction"] in acts) for x in rows[key]["List"]]
            every += [(x["Weight"], share(x[GROUPS], above + (key,)) > 0.99) for x in rows[key]["GroupList"] if x[GROUPS] not in above]
            total = sum(w for w, _ in every)
            if above and any(x[GROUPS] in above for x in rows[key]["GroupList"]):
                return sum(w for w, y in every if y) / total if total else 0
            only[key] = sum(w for w, y in every if y) / total if total else 0
        return only.get(key, 0)

    for key in rows:
        share(key)
    return own, acts, {k for k, v in only.items() if v > 0.99}, {k for k, v in only.items() if 0 < v <= 0.99}


def cmd_goods_list(a):
    romfs = find_romfs(a.romfs)
    conditions, defines = load_rsdb(romfs, "ExecutionCondition").root, load_rsdb(romfs, "AIDefine").root
    phases = {r["__RowId"]: r for r in load_rsdb(romfs, "PhaseSetting").root}
    styles = {r["__RowId"]: r for x in ("HoldStyle", "PutStyle") for r in load_rsdb(romfs, x).root}
    shown = 0
    print("%-22s %-26s %s" % ("key", "name", "what Miis do with it"))
    for r, en in sorted(goods_rows(romfs), key=lambda x: (int(x[0]["Type"]) != GOODS_USED, x[0]["Name"])):
        used = int(r["Type"]) == GOODS_USED
        if not (used or a.all) or a.match and not (fnmatch.fnmatch(r["Name"].lower(), a.match.lower()) or fnmatch.fnmatch(en.lower(), a.match.lower())):
            continue
        does = goods_behaviours(r, conditions, defines) if used else []
        things = sorted({path_stem(styles[x]["ActorKey"]) for d in does for x in actors_named(phases.get(d["ComponentsKey"].get("PhaseSetting"), {})) if x in styles and styles[x].get("ActorKey")})
        print("%-22s %-26s %s" % (r["Name"], en[:26], "%d things, with %s" % (len(does), ", ".join(things)) if does else "a treasure"))
        shown += 1
    print("%d good(s)." % shown)
    return 0


def cmd_goods_clone(a):
    """A new good. Miis get everything they do with the one it is copied from: rows of their own, asking for the new good."""
    romfs = Path(find_romfs(a.romfs))
    source, new = food_key(goods_rows(romfs), a.source), a.new_key
    if not PLACE_KEY.fullmatch(new):
        raise SystemExit("The new key must be letters, digits and _ (start with a letter, at most 48).")
    docs = {}

    def table(name):
        if name not in docs:
            docs[name] = byml.Document.parse(table_current(romfs, a.mod, rsdb_rel(name)))
        return docs[name].root

    stock = table_look(romfs / rsdb_rel("GoodsParam")).root
    if any(r["Name"].lower() == new.lower() for r in stock):
        raise SystemExit("The game has a good %s: take another key." % new)
    swap = {}
    for pair in a.item or []:
        old, eq, own = pair.partition("=")
        actors = {r["Key"]: r["__RowId"] for r in table("Actor")}
        if not eq or old not in actors or own not in actors:
            raise SystemExit("--item %s: write OLD=NEW with two items that exist (make yours first: ltdkit place clone %s --as ... --mod %s)." % (pair, old or "ItemEasel", a.mod))
        swap[actors[old]] = actors[own]
    for r in table(GROUPS):                        # built again: the same good, not one more
        for x, y in (("GroupList", GROUPS), ("List", "GroupAction")):
            r[x][:] = [e for e in r[x] if not path_stem(e[y]).startswith(new + "_")]
    for name in ("GoodsParam", "AIDefine", "ExecutionCondition", "PhaseSetting", "AinParam", "HoldStyle", "PutStyle", GROUPS, GROUP_ACTIONS, DIRECTORS):
        rows = table(name)
        rows[:] = [r for r in rows if r.get("Name") != new] if name == "GoodsParam" else [r for r in rows if not path_stem(r["__RowId"]).startswith(new + "_")]
    old = next(r for r in stock if r["Name"] == source)
    number = lambda like: type(like)(murmur3_32(new.encode()))
    row = copy.deepcopy(old)
    row.update(Name=new, AIGoodsType=number(old["AIGoodsType"]), IsUnlocked=old["IsUnlocked"] or int(old["Type"]) == GOODS_USED, __RowId=renamed(old["__RowId"], source, new))
    written, copies = [], {}
    picture = "Icon/%s.bntx.zs" % old["IconName"]
    if old["IconName"] and (romfs / picture).is_file():
        own = "Item" + new
        data, ok = rename_bntx_texture(zs.read(romfs / picture), old["IconName"], own)
        if not ok:
            raise SystemExit("%s: its picture could not be copied." % source)
        row["IconName"], rel = own, "Icon/%s.bntx.zs" % own
        write_mod_file(a.mod, rel, data)
        copies[rel] = picture
        written.append(rel)
    table("GoodsParam").append(row)

    does = goods_behaviours(old, table("ExecutionCondition"), table("AIDefine")) if int(old["Type"]) == GOODS_USED else []
    scenes = [d for d in does if d["Key"].startswith("Demo")]
    if not a.scenes:
        does = [d for d in does if d not in scenes]
    by_id = {x: {r["__RowId"]: r for r in table(x)} for x in ("ExecutionCondition", "PhaseSetting", "AinParam", "HoldStyle", "PutStyle", GROUPS, GROUP_ACTIONS, DIRECTORS)}
    refs, made, labels = {old["__RowId"]: row["__RowId"]}, [], set()

    def also(kind, key):
        """This row gets a copy for the new good, too."""
        if key in by_id[kind] and key not in refs:
            refs[key] = renamed(key, "", new + "_")
            made.append((kind, by_id[kind][key]))
            return by_id[kind][key]

    def held(row):
        for x in sorted(actors_named(row)):
            for kind in ("HoldStyle", "PutStyle"):
                if x in by_id[kind] and by_id[kind][x].get("ActorKey") in swap:
                    also(kind, x)

    directors, acts, only, mixed = group_scenes(old["__RowId"], table(GROUPS), table(GROUP_ACTIONS), table(DIRECTORS), a.scenes) if does else ((), (), (), ())
    for x in sorted(directors):
        held(also(DIRECTORS, x))
    for kind, keys in ((GROUP_ACTIONS, acts), (GROUPS, only)):
        for x in sorted(keys):
            also(kind, x)
    for d in does:
        also("ExecutionCondition", d["ComponentsKey"]["ExecutionCondition"])
        phase = also("PhaseSetting", d["ComponentsKey"].get("PhaseSetting"))
        if phase is None:
            continue
        param = also("AinParam", phase.get("AinParam"))
        if param:
            labels.add((param["AinParamDic"].get("MessageLabel") or {}).get("StringValue") or "")
        held(phase)
    labels.discard("")
    s = load_archive(romfs, "USen")
    spoken = set(msbt.Msbt.parse(s.get(AI_TEXTS), tag_names(s)).labels.values())
    anims, played = dict(x.split("=", 1) for x in (a.anim or []) if "=" in x), set()
    if len(anims) != len(a.anim or []):
        raise SystemExit("--anim: write OLD=NEW (ltdkit ai show <behaviour> lists the animations).")
    pack = sarc.Sarc.parse(table_current(romfs, a.mod, AI_PACK))
    for n in [n for n in pack.names() if n.startswith("AI/%s_" % new)]:
        pack.files[:] = [f for f in pack.files if f[0] != n]
    trees = 0
    for ain in sorted({r["Ain"] for kind, r in made if kind == "PhaseSetting" and r.get("Ain")}):        # the behaviours themselves, where words or movements change
        if ain_to_pack(ain) not in pack.names():
            continue
        tree, own = ainb.Ainb(pack.get(ain_to_pack(ain))), 0
        words = {v for _, n, v in tree.string_params() if n == "MessageLabel" and v in spoken} if a.say else set()
        for v in words:
            own += tree.set_param_values("MessageLabel", v, new + "Wait")
        for before, after in anims.items():
            hits = tree.set_param_values("ASName", before, after)
            own += hits
            played |= {before} if hits else set()
        if own:
            labels |= words
            refs[ain] = renamed(ain, "", new + "_")
            tree.rename(path_stem(refs[ain]) + ".root")
            pack.set(ain_to_pack(refs[ain]), tree.build())
            trees += 1
    if set(anims) - played:
        raise SystemExit("%s: Miis do not play %s with it (ltdkit ai show %s lists the animations)." % (source, ", ".join(sorted(set(anims) - played)), does[0]["Key"] if does else source))
    if trees or (Path(a.mod) / "romfs" / AI_PACK).is_file():
        write_mod_file(a.mod, AI_PACK, pack.build())
        written.append(AI_PACK)
    for r in table(GROUPS):                        # lists with more in them: the new good's scenes stand beside the old one's
        if r["__RowId"] in mixed:
            for x, y in (("GroupList", GROUPS), ("List", "GroupAction")):
                r[x] += [rewrite_keys(copy.deepcopy(e), refs) for e in r[x] if e[y] in refs]
    for kind, r in made:
        r = rewrite_keys(copy.deepcopy(r), refs)
        if kind == "ExecutionCondition" and int(r["GoodsType"]) == int(old["AIGoodsType"]):
            r["GoodsType"] = number(r["GoodsType"])
        if kind in ("HoldStyle", "PutStyle"):
            r["ActorKey"] = swap[r["ActorKey"]]
        if kind == "AinParam" and a.say and (r["AinParamDic"].get("MessageLabel") or {}).get("StringValue"):
            r["AinParamDic"]["MessageLabel"]["StringValue"] = new + "Wait"
        table(kind).append(r)
    for d in does:
        d = rewrite_strings(copy.deepcopy(d), refs)
        d.update(Key="%s_%s" % (new, d["Key"]), __RowId=renamed(d["__RowId"], "", new + "_"))
        table("AIDefine").append(d)
    wish = next((r for r in table(WISHES) if r["WishGoodsKey"] == source), None)
    if wish:                                       # the gift list shows the goods whose fountain wish came true
        rows = table(WISHES)
        rows[:] = [r for r in rows if r["WishGoodsKey"] != new]
        if len(rows) >= WISH_PLACES:
            raise SystemExit("The save has no place for one more fountain wish (%d at most)." % WISH_PLACES)
        own = copy.deepcopy(wish)
        own.update(WishGoodsKey=new, Label=new, IsAutoComeTrue=not a.wish, FountainLevel=type(wish["FountainLevel"])(a.wish or 0),
                   SortIndex=type(wish["SortIndex"])(1 + max(int(r["SortIndex"]) for r in rows if r["WishGoodsKey"])),
                   __RowId="%s/Goods_%s.%s" % (wish["__RowId"].rpartition("/")[0], new, wish["__RowId"].rpartition("/")[2].partition(".")[2]))
        rows.append(own)
    for name, doc in docs.items():
        if name != "Actor":
            doc.root.sort(key=lambda r: r["__RowId"].encode())
            write_mod_file(a.mod, rsdb_rel(name), doc.build())
            written.append(rsdb_rel(name))
    written.append(remember(romfs, a.mod, source, new, wish and not a.wish))
    if a.say and not labels:
        print("Note: Miis say nothing of their own while they use %s, so --say changed nothing." % source)
    for lang in LANGS:
        try:
            rel = "Mals/" + mals_path(romfs, lang).name
        except SystemExit:
            continue                               # (a dump without this language)
        s = sarc.Sarc.parse(table_current(romfs, a.mod, rel))
        marks = re.compile(r"(?:\{\{[^}]*\}\})*")
        for file, before, after, words in (("Name", source, new, a.title), ("NamePlural", source + "_Plural", new + "_Plural", a.plural or a.title), ("Caption", "Caption_" + source, "Caption_" + new, a.about)):
            file = "ReplaceMsg/Goods_%s.msbt" % file
            if file not in s.names():
                continue
            m = msbt.Msbt.parse(s.get(file), tag_names(s))
            try:
                text = m.texts[m.index_of(before)]
            except KeyError:
                continue
            put_text(m, after, marks.match(text).group(0) + words if words else text)
            s.set(file, m.build())
        if a.say and labels and AI_TEXTS in s.names():
            m = msbt.Msbt.parse(s.get(AI_TEXTS), tag_names(s))
            text = m.texts[m.index_of(sorted(labels)[0])]
            for i, line in enumerate(a.say):
                put_text(m, new + "Wait" + ("_V%03d" % (i - 1) if i else ""), marks.match(text).group(0) + line)
            s.set(AI_TEXTS, m.build())
        write_mod_file(a.mod, rel, s.build())
        written.append(rel)
    record_copies(a.mod, copies)
    print("%s -> %s: a good of its own; Miis can do %d thing(s) with it, as with %s%s." % (source, new, len(does), source, ", and %d with each other" % len(acts) if acts else ""))
    if scenes and not a.scenes:
        print("Left out: %d scene(s) that show %s itself (--scenes takes them along)." % (len(scenes), source))
    if row["IconName"] != old["IconName"]:
        print("Its picture: ltdkit tex export Icon/%s.bntx.zs --mod %s --out <folder>, paint the PNG, then ltdkit tex build <folder> --mod %s" % (row["IconName"], a.mod, a.mod))
    finish_mod(a.mod, romfs, a, written, "the commands you ran")
    return 0


# A little quirk is a row that says what a Mii does its own way: how it walks, stands, eats, greets, gets angry, looks, sounds.
QUIRK_PARTS = {"walk": ("GrpWlkWalkType",), "stand": ("GrpStdStandType",), "eat": ("GrpEatEatType",), "greet": ("GrpGrtGreetingType",), "angry": ("GrpAgyGetAngryType",),
               "face": ("GrpExpExpressionType", "GrpExpUseExpression", "GrpExpXLink", "GrpExpTagNegative", "GrpExpTagPositive", "GrpExpBlinkPause"),
               "stomach": ("GrpStmStomachType",), "voice": ("GrpVocVoiceType",), "other": ("GrpOtrOtherType",)}
NOTHING = 3069107721                               # "None" in these tables


def quirk_rows(romfs):
    s = load_archive(romfs, "USen")
    m = msbt.Msbt.parse(s.get("ReplaceMsg/Habit_Name.msbt"), tag_names(s))
    english = {m.label_of(i): re.sub(r"\{\{[^}]*\}\}", "", x).strip() for i, x in enumerate(m.texts)}
    return [(r, english.get(r["Name"], "")) for r in load_rsdb(romfs, "HabitParam").root]


def quirk_part(row):
    """What a quirk is about: its own field is the one that names it."""
    return next((p for p, fields in QUIRK_PARTS.items() if int(row[fields[0]]) != NOTHING), "face" if row["GrpExpXLink"] else "other")


def cmd_quirk_list(a):
    shown = 0
    print("%-24s %-9s %s" % ("key", "about", "name"))
    for r, en in sorted(quirk_rows(find_romfs(a.romfs)), key=lambda x: (quirk_part(x[0]), x[0]["Name"])):
        if a.match and not (fnmatch.fnmatch(r["Name"].lower(), a.match.lower()) or fnmatch.fnmatch(en.lower(), a.match.lower())):
            continue
        print("%-24s %-9s %s" % (r["Name"], quirk_part(r), en))
        shown += 1
    print("%d little quirk(s)." % shown)
    return 0


MII_WORDS = {"catchphrase": "0000", "happy": "0001", "sad": "0002", "angry": "0003", "greeting": "0004", "shout": "0006"}    # a Mii's own expressions


def spoken_line(line):
    """What a Mii says: {catchphrase}, {happy} ... stand for its own expression."""
    def own(m):
        if m[1].lower() not in MII_WORDS:
            raise SystemExit("--say: {%s} is not one of %s" % (m[1], ", ".join("{%s}" % w for w in MII_WORDS)))
        return ("{{Cap}}" if m[1][0].isupper() else "") + "{{WordLong:%s}}" % MII_WORDS[m[1].lower()]
    return re.sub(r"(?<!\{)\{(\w+)\}(?!\})", own, line)


def quirk_talk(romfs, mod, quirk, says, every):
    """Miis with this quirk say these lines while they walk (none: no longer). The AI pack's name when it changed."""
    stock = sarc.Sarc.parse(zs.read(Path(romfs) / AI_PACK))
    pack = sarc.Sarc.parse(table_current(romfs, mod, AI_PACK))
    tree, own = lambda name: stock.get("AI/%s.ainb" % name), talktree.module_name(quirk)
    if not says and "AI/%s.ainb" % own not in pack.names():
        return None
    pack.files[:] = [f for f in pack.files if f[0] != "AI/%s.ainb" % own]
    for walk in talktree.WALKS:
        member = "AI/%s.ainb" % walk
        have = talktree.talkers(pack.get(member))
        if says:
            pack.set(member, talktree.hang(tree, pack.get(member), [own]))
        elif own in have:
            pack.set(member, talktree.hang(tree, tree(walk), [x for x in have if x != own]))
    if says:
        pack.set("AI/%s.ainb" % own, talktree.say_module(tree, quirk, AI_TEXTS[:-5], quirk + "Walk", every))
    write_mod_file(mod, AI_PACK, pack.build())
    return AI_PACK


# The countries whose voices the game has (ltdvoice.h). Each reads any text by the rules of its own language: that is the accent.
ACCENTS = {"american": "LTD_AMERICAN", "british": "LTD_BRITISH", "french": "LTD_FRENCH", "canadian-french": "LTD_CANADIAN_FRENCH", "german": "LTD_GERMAN", "italian": "LTD_ITALIAN",
           "spanish": "LTD_SPANISH", "latin-american": "LTD_LATIN_AMERICAN", "dutch": "LTD_DUTCH", "japanese": "LTD_JAPANESE", "korean": "LTD_KOREAN",
           "chinese": "LTD_CHINESE", "taiwanese": "LTD_TAIWANESE"}
ACCENT_LINE = '    if (ltd_has_quirk(mii, "%s")) return %s;\n'
ACCENTS_C = '''/* Which little quirk gives a Mii which accent. Written by ltdkit quirk clone --accent, which writes it anew each time. */
#include "ltdvoice.h"

static int accent(uint64_t mii) {
%s    return LTD_OWN_VOICE;
}
void ltd_accents_init(const LtdApi *api) { ltd_voice_init(api, accent); }
'''
ACCENTS_START_C = '''#include "ltdmod.h"

void ltd_accents_init(const LtdApi *api);          /* accents.c */

LTD_EXPORT int tomo_mod_init(const LtdApi *api) {
    ltd_accents_init(api);
    return 1;
}
'''


def quirk_accent(mod, quirk, accent):
    """Miis with this quirk speak with this accent (None: no longer). Builds the mod's code; False when there was nothing to do."""
    src = Path(mod) / "code" / "src"
    f = src / "accents.c"
    have = dict(re.findall(r'ltd_has_quirk\(mii, "(\w+)"\)\) return (LTD_\w+);', f.read_text(encoding="utf-8"))) if f.is_file() else {}
    if not accent and quirk not in have:
        return False
    have.pop(quirk, None)
    if accent:
        have[quirk] = ACCENTS[accent]
    src.mkdir(parents=True, exist_ok=True)
    f.write_text(ACCENTS_C % "".join(ACCENT_LINE % x for x in have.items()), encoding="utf-8", newline="\n")
    starts = [c for c in sorted(src.glob("*.c*")) if "tomo_mod_init" in c.read_text(encoding="utf-8", errors="replace")]
    if not starts:
        (src / "plugin.c").write_text(ACCENTS_START_C, encoding="utf-8", newline="\n")
    elif not any("ltd_accents_init" in c.read_text(encoding="utf-8", errors="replace") for c in starts):
        print("%s: add these two lines, then ltdkit code build %s\n    void ltd_accents_init(const LtdApi *api);      above tomo_mod_init\n    ltd_accents_init(api);                         in it" % (starts[0], mod))
        return True
    cmd_code_build(argparse.Namespace(mod=str(mod)))
    return True


def cmd_quirk_clone(a):
    """A new little quirk: like the one it is copied from, with what it takes from others on top."""
    romfs = Path(find_romfs(a.romfs))
    quirks, new = quirk_rows(romfs), a.new_key
    source = food_key(quirks, a.source)
    if not PLACE_KEY.fullmatch(new):
        raise SystemExit("The new key must be letters, digits and _ (start with a letter, at most 48).")
    if any(r["Name"].lower() == new.lower() for r, _ in quirks):
        raise SystemExit("The game has a little quirk %s: take another key." % new)
    by_key = {r["Name"]: r for r, _ in quirks}
    rel = rsdb_rel("HabitParam")
    doc = byml.Document.parse(table_current(romfs, a.mod, rel))
    doc.root[:] = [r for r in doc.root if r["Name"] != new]
    row = copy.deepcopy(by_key[source])
    row.update(Name=new, __RowId=renamed(row["__RowId"], source, new), SortKey=type(row["SortKey"])(int(row["SortKey"]) + 1))
    for part, fields in QUIRK_PARTS.items():
        if getattr(a, part):
            other = by_key[food_key(quirks, getattr(a, part))]
            if quirk_part(other) != part:
                raise SystemExit("--%s: %s is about %s (ltdkit quirk list)." % (part, other["Name"], quirk_part(other)))
            row.update({f: copy.deepcopy(other[f]) for f in fields})
    if a.accent and not a.voice:                   # (an accent alone: not also loud or creepy, like the quirk it is copied from)
        row.update({f: type(row[f])(NOTHING) for f in QUIRK_PARTS["voice"]})
    says, every = [spoken_line(x) for x in a.say or []], a.every or [6.0, 15.0]
    if not 0.5 <= every[0] <= every[-1] <= 600:
        raise SystemExit("--every: the least and the most seconds between two lines, e.g. --every 6 15")
    doc.root.append(row)
    doc.root.sort(key=lambda r: r["__RowId"].encode())
    write_mod_file(a.mod, rel, doc.build())
    written = [rel, remember(romfs, a.mod, source, new)] + list(filter(None, [quirk_talk(romfs, a.mod, new, says, (every[0], every[-1]))]))
    for lang in LANGS:
        try:
            rel = "Mals/" + mals_path(romfs, lang).name
        except SystemExit:
            continue                               # (a dump without this language)
        s = sarc.Sarc.parse(table_current(romfs, a.mod, rel))
        for file, before, after, words in (("Name", source, new, a.title), ("Caption", "Caption_" + source, "Caption_" + new, a.about)):
            file = "ReplaceMsg/Habit_%s.msbt" % file
            if file not in s.names():
                continue
            m = msbt.Msbt.parse(s.get(file), tag_names(s))
            try:
                text = m.texts[m.index_of(before)]
            except KeyError:
                continue
            put_text(m, after, re.match(r"(?:\{\{[^}]*\}\})*", text).group(0) + words if words else text)
            s.set(file, m.build())
        if says and AI_TEXTS in s.names():
            m = msbt.Msbt.parse(s.get(AI_TEXTS), tag_names(s))
            for i, line in enumerate(says):
                put_text(m, new + "Walk" + ("_V%03d" % (i - 1) if i else ""), line)
            s.set(AI_TEXTS, m.build())
        write_mod_file(a.mod, rel, s.build())
        written.append(rel)
    does = ["%s like %s" % (p, next((r["Name"] for r, _ in quirks if quirk_part(r) == p and all(r[f] == row[f] for f in fields)), "?")) for p, fields in QUIRK_PARTS.items() if int(row[fields[0]]) != NOTHING]
    does += ["speaks %s" % a.accent] * bool(a.accent) + ["talks while walking"] * bool(says)
    print("%s -> %s: a little quirk of its own (%s)." % (source, new, ", ".join(does)))
    finish_mod(a.mod, romfs, a, written, "the commands you ran")
    quirk_accent(a.mod, new, a.accent)
    return 0


def cmd_food_clone(a):
    romfs = Path(find_romfs(a.romfs))
    source = food_key(food_rows(romfs), a.source)
    new = a.new_key
    if not PLACE_KEY.fullmatch(new):
        raise SystemExit("The new key must be letters, digits and _ (start with a letter, at most 48).")
    doc = byml.Document.parse(table_current(romfs, a.mod, FOOD_TABLE))
    stock = table_look(romfs / FOOD_TABLE).root
    if any(r["Name"].lower() == new.lower() for r in stock):
        raise SystemExit("The game has a food %s: take another key." % new)
    old = next(r for r in stock if r["Name"] == source)
    doc.root[:] = [r for r in doc.root if r["Name"] != new]        # built again: the same food, not one more
    first = max(int(r["TemporaryId"]) for r in stock) + 1
    used = {int(r["TextureId"]) for r in doc.root}
    picture_number = next(n for n in (500 + (murmur3_32(new.encode()) + i) % 500 for i in range(500)) if n not in used)
    row = copy.deepcopy(old)
    row.update(Name=new, TemporaryId=type(old["TemporaryId"])(FOOD_ROOM + len(doc.root)), TextureId=type(old["TextureId"])(picture_number), __RowId=old["__RowId"].replace(source, new))
    if a.price is not None:
        row["Price"] = type(old["Price"])(a.price)
    for given, all_of, before in ((a.taste, TASTES, "Taste"), (a.kind, FOOD_KINDS, "Food")):
        if given:
            for x in all_of:
                row[before + x] = x in given
    doc.root.append(row)
    number_foods(doc.root, first)
    write_mod_file(a.mod, FOOD_TABLE, doc.build())

    before, picture = food_picture(old), food_picture(row)
    data, ok = rename_bntx_texture(zs.read(romfs / before), before[5:-8], picture[5:-8])
    if not ok:
        raise SystemExit("%s: its picture could not be copied." % source)
    write_mod_file(a.mod, picture, data)
    record_copies(a.mod, {picture: before})
    written = [FOOD_TABLE, picture]
    for lang in LANGS:
        try:
            rel = "Mals/" + mals_path(romfs, lang).name
        except SystemExit:
            continue                               # (a dump without this language)
        s = sarc.Sarc.parse(table_current(romfs, a.mod, rel))
        for file, words in (("Food_Name", a.title), ("Food_NamePlural", a.plural or a.title), ("Food_Caption", a.about)):
            file = "ReplaceMsg/%s.msbt" % file
            if file not in s.names():
                continue
            m = msbt.Msbt.parse(s.get(file), tag_names(s))
            try:
                text = m.texts[m.index_of(source)]
            except KeyError:
                continue
            put_text(m, new, re.match(r"(?:\{\{[^}]*\}\})*", text).group(0) + words if words else text)     # (a or an, one or many: the game's marks in front stay)
            s.set(file, m.build())
        write_mod_file(a.mod, rel, s.build())
        written.append(rel)
    print("%s -> %s: a food of its own, number %d, $%d.%02d." % (source, new, row["TemporaryId"], *divmod(int(row["Price"]), 100)))
    print("Its picture: ltdkit tex export %s --mod %s --out <folder>, paint the PNG, then ltdkit tex build <folder> --mod %s" % (picture, a.mod, a.mod))
    print("Sell it: put %s in the list of a shop of your own (examples/own-buildings)." % new)
    finish_mod(a.mod, romfs, a, written, "the commands you ran")
    return 0


def player_save(profile, romfs):
    p = Path(profile)
    path = next((c for c in (p / "save" / "Player.sav", p / "Player.sav") if c.is_file()), None)
    if path is None:
        raise SystemExit("No Player.sav in %s (give the profile folder that holds save\\Player.sav)." % p)
    return path, gamedata.Save(path.read_bytes(), load_fields(romfs))


def write_player_save(path, save):
    import datetime
    if game_running():
        raise SystemExit("The game is running: close it first (it would overwrite the change).")
    backups = path.parent.parent / "save-backups"
    backups.mkdir(exist_ok=True)
    backup = backups / ("Player.sav." + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(path, backup)
    tmp = path.with_name("Player.sav.tmp")
    tmp.write_bytes(save.build())
    os.replace(tmp, path)
    print("Saved %s (backup: %s)" % (path, backup))


def cmd_shop_specials(a):
    romfs = Path(find_romfs(a.romfs))
    foods = food_rows(romfs)
    by_hash = {murmur3_32(r["Name"].encode()): (r, en) for r, en in foods}
    path, save = player_save(a.profile, romfs)
    if DAILY_SPECIALS not in save.table:
        raise SystemExit("This save has no daily-specials field (%08x)." % DAILY_SPECIALS)
    t, v, _ = save.table[DAILY_SPECIALS]
    count = struct.unpack_from("<I", save.data, v)[0]
    now = [struct.unpack_from("<I", save.get_slot(DAILY_SPECIALS, i))[0] for i in range(count)]
    print("Today's specials in %s:" % path)
    for i, h in enumerate(now):
        r, en = by_hash.get(h, ({"Name": "?%08x" % h, "Price": 0}, ""))
        print("  %d. %-20s %-24s $%d.%02d" % (i + 1, r["Name"], en, *divmod(int(r["Price"]), 100)))
    if not a.set:
        return 0
    if len(a.set) != count:
        raise SystemExit("Give %d foods with --set (the save has %d specials)." % (count, count))
    keys = [food_key(foods, f) for f in a.set]
    for i, k in enumerate(keys):
        save.set_slot(DAILY_SPECIALS, i, struct.pack("<I", murmur3_32(k.encode())))
    write_player_save(path, save)
    print("Today's specials are now: %s. (The game picks new ones on the next day.)" % ", ".join(keys))
    return 0


UNLOCK_STATE = 0x3af3c005          # per slot: murmur3 of "Lock" (not in the shop yet), "Opened", or 0xbc5fef7c


def still_locked(save, slot):
    t, v, e = save.table[UNLOCK_STATE]
    return struct.unpack_from("<I", save.data, v + 4 + slot * 4)[0] == murmur3_32(b"Lock")


def cmd_place_unlock(a):
    import datetime
    romfs = Path(find_romfs(a.romfs))
    p = Path(a.profile)
    path = next((c for c in (p / "save" / "Player.sav", p / "Player.sav") if c.is_file()), None)
    if path is None:
        raise SystemExit("No Player.sav in %s (give the profile folder that holds save\\Player.sav)." % p)
    save = gamedata.Save(path.read_bytes(), load_fields(romfs))
    t, v, e = save.table[UNLOCK_LIST]
    count = struct.unpack_from("<I", save.data, v)[0]
    keys = list(struct.unpack_from("<%dI" % count, save.data, v + 4))
    pairs = ([(a.key, a.like)] if a.key else []) + [tuple(p.split("=", 1)) for p in (a.pair or [])]
    if not pairs or any(not k or not l or not PLACE_KEY.fullmatch(k) or not PLACE_KEY.fullmatch(l) for k, l in pairs):
        raise SystemExit("Give KEY --like ORIGINAL, or --pair KEY=ORIGINAL (repeatable); keys are letters, digits and _.")
    fields = unlock_slots(save)
    done, problems = 0, 0
    for key, like_key in pairs:
        like, new = murmur3_32(like_key.encode()), murmur3_32(key.encode())
        if new in keys and like in keys and still_locked(save, keys.index(new)) and not still_locked(save, keys.index(like)):
            t2, v2, e2 = save.table[UNLOCK_STATE]                # it was copied before the island had the original
            copy_slot(save.data, t2, v2, keys.index(like), keys.index(new))
            done += 1
            print("%s was locked in slot %d; %s is open now, so it is too." % (key, keys.index(new), like_key))
            continue
        if new in keys:
            print("%s is in the unlock list already (slot %d): nothing to do." % (key, keys.index(new)))
            continue
        if like not in keys:
            print("PROBLEM: %s is not unlocked on this island, so %s cannot copy its state. Unlock %s in the game first." % (like_key, key, like_key))
            problems += 1
            continue
        if 0 not in keys:
            print("PROBLEM: the unlock list is full (%d slots): %s not unlocked." % (count, key))
            problems += 1
            continue
        src, dst = keys.index(like), keys.index(0)
        for h, ft, fv in fields:
            copy_slot(save.data, ft, fv, src, dst)
        struct.pack_into("<I", save.data, v + 4 + dst * 4, new)
        keys[dst] = new
        done += 1
        print("%s unlocked in slot %d, in the same state as %s (slot %d; %d fields copied)." % (key, dst, like_key, src, len(fields)))
        if still_locked(save, src):
            print("Note: %s is still locked on this island, so the shop does not show %s yet. It opens on a visit after %s does." % (like_key, key, like_key))
    if not done:
        return 2 if problems else 0
    if game_running():
        raise SystemExit("The game is running: close it first (it would overwrite the change).")
    backups = path.parent.parent / "save-backups"
    backups.mkdir(exist_ok=True)
    backup = backups / ("Player.sav." + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(path, backup)
    tmp = path.with_name("Player.sav.tmp")
    tmp.write_bytes(save.build())
    os.replace(tmp, path)
    print("Saved %s (backup: %s)" % (path, backup))
    return 2 if problems else 0


# ---------------------------------------------------------------- Mii behaviours (AIDefine rows + AINB trees in Pack/AI)
# A behaviour is an AIDefine row (Key "DrinkFountain"; often a night variant "<Key>_N") with rows of its own in other tables
# (ExecutionCondition: which objects it is for, by affordance key; PhaseSetting: the AI tree, Work/AI/Root/<Key>.root.ain =
# AI/<Key>.root.ainb in Pack/AI.Product.100.pack.zs; AinParam). An object takes part through its MapObjectAITargetParam
# (AIAffordanceKey and murmur3 AIAffordanceHash lists, in its pack and in RSDB). Research and checks: README, 19 Dec 2026.
AI_PACK = "Pack/AI.Product.100.pack.zs"
MOVES_MODEL = "Model/AnimationProduct.bfres.zs"
AIN_MSBT = "ProgramMsg/Ai/Ain.msbt"


def table_current(romfs, mod, rel):
    """A file as this mod has it already (an earlier clone into the same mod), else the game's."""
    own = Path(mod) / "romfs" / rel if mod else None
    return zs.read(own if own is not None and own.is_file() else Path(romfs) / rel)


def ai_keys(aidefine_rows, src):
    """src and its night variant (src_N), the keys a behaviour clone copies."""
    keys = {r["Key"] for r in aidefine_rows}
    return [k for k in (src, src + "_N") if k in keys]


def ai_tree_of(phase_rows, ids):
    """The AI trees (Work/AI/Root/X.root.ain) named by these PhaseSetting rows."""
    return sorted({r["Ain"] for r in phase_rows if r["__RowId"] in ids and r.get("Ain", "").startswith("Work/AI/Root/")})


def ain_to_pack(path):
    return "AI/" + path[len("Work/AI/Root/"):-len(".ain")] + ".ainb"


_AIN_FIELDS = ("F32Value", "S32Value", "BoolValue", "StringValue")


def ain_param_value(entry):
    """(field, value) of an AinParam entry: the field that differs from its default, else F32Value."""
    for f in _AIN_FIELDS:
        if entry.get(f) not in (None, "", 0, 0.0, False):
            return f, entry[f]
    return "F32Value", entry.get("F32Value")


def set_ain_param(entry, text):
    field, old = ain_param_value(entry)
    try:
        if field == "BoolValue":
            entry[field] = text.strip().lower() in ("1", "true", "yes", "on")
        elif field == "S32Value":
            entry[field] = type(old)(int(text)) if old is not None else int(text)
        elif field == "StringValue":
            entry[field] = text
        else:
            entry[field] = type(old)(float(text)) if old is not None else float(text)
    except ValueError:
        raise SystemExit("%s needs a %s value, not %r." % (field, field[:-5].lower(), text))


def cmd_ai_show(a):
    romfs = Path(find_romfs(a.romfs))
    aidef = load_rsdb(romfs, "AIDefine").root
    keys = ai_keys(aidef, a.behaviour)
    if not keys:
        close = sorted(r["Key"] for r in aidef if a.behaviour.lower() in r["Key"].lower())[:12]
        raise SystemExit("No behaviour %s.%s" % (a.behaviour, (" Similar: " + ", ".join(close)) if close else ""))
    rows = {r["Key"]: r for r in aidef}
    ec = {r["__RowId"]: r for r in load_rsdb(romfs, "ExecutionCondition").root}
    phase = load_rsdb(romfs, "PhaseSetting").root
    trees = set()
    for k in keys:
        ck = rows[k]["ComponentsKey"]
        cond = ec.get(ck.get("ExecutionCondition", ""), {})
        objs = cond.get("AffordanceLink", {}).get("KeyForMapObjectList", [])
        print("%s (%s): for objects %s" % (k, rows[k].get("Category", ""), ", ".join(objs) if objs else "(none: not tied to an object)"))
        trees.update(ai_tree_of(phase, {ck.get("PhaseSetting", "")}))
    pack = sarc.Sarc.parse(zs.read(romfs / AI_PACK))
    s = load_archive(str(romfs), "USen")
    lines = msbt.Msbt.parse(s.get(AIN_MSBT), tag_names(s))
    labels = {lines.label_of(i): i for i in range(len(lines.texts))}
    params = {r["__RowId"]: r for r in load_rsdb(romfs, "AinParam").root}
    for r in phase:
        if r["__RowId"] in {rows[k]["ComponentsKey"].get("PhaseSetting", "") for k in keys} and r.get("AinParam") in params:
            dic = params.pop(r["AinParam"])["AinParamDic"]
            print("parameters (--param NAME=VALUE): %s" % ", ".join("%s=%s" % (k, ain_param_value(v)[1]) for k, v in dic.items()))
    for t in trees:
        tree = ainb.Ainb(pack.get(ain_to_pack(t)))
        anims = sorted({v for _, n, v in tree.string_params() if n == "ASName" and v})
        says = sorted({v for _, n, v in tree.string_params() if n == "MessageLabel" and v})
        print("AI tree %s" % ain_to_pack(t))
        print("  animations (--anim OLD=NEW): %s" % ", ".join(anims))
        print("  lines (--say OLD=NEW):")
        for lb in says:
            var = sorted(l for l in labels if l == lb or re.fullmatch(re.escape(lb) + r"_V\d+", l))
            sample = lines.texts[labels[var[0]]].replace("\n", " ")[:70] if var else "(no text in %s)" % AIN_MSBT
            print("    %-28s %2d variant(s), e.g. %s" % (lb, len(var), sample))
    return 0


def cmd_ai_clone(a):
    romfs = Path(find_romfs(a.romfs))
    src, new, obj = a.behaviour, a.new_key, a.for_key
    if not PLACE_KEY.fullmatch(new):
        raise SystemExit("The new behaviour key must be letters, digits and _ (start with a letter, at most 48).")
    cur = lambda rel: table_current(romfs, a.mod, rel)
    aidef = byml.Document.parse(cur("RSDB/AIDefine.Product.100.rstbl.byml.zs")).root
    keys = ai_keys(aidef, src)
    if not keys:
        raise SystemExit("No behaviour %s (ltdkit ai show NAME; behaviours are AIDefine keys)." % src)
    if any(r["Key"] in (new, new + "_N") for r in aidef):
        raise SystemExit("A behaviour %s exists already (in the game, or cloned into this mod before)." % new)
    stems = {k: new + k[len(src):] for k in keys}                   # DrinkFountain -> New, DrinkFountain_N -> New_N
    actors = byml.Document.parse(cur("RSDB/Actor.Product.100.rstbl.byml.zs")).root
    target = next((r for r in actors if r["Key"] == obj), None)
    if target is None:
        raise SystemExit("No object %s (in the game or this mod): clone one first with ltdkit place clone." % obj)
    says = dict(x.split("=", 1) for x in (a.say or []))
    anims = dict(x.split("=", 1) for x in (a.anim or []))

    # 1. the behaviour's own rows, renamed (rows whose id is named after one of its keys)
    refs, row_tables = {}, {}
    for table_file in sorted((romfs / "RSDB").glob("*.Product.100.rstbl.byml.zs")):
        rel = table_file.relative_to(romfs).as_posix()
        raw = cur(rel)
        if src.encode() not in raw:
            continue
        rows = byml.Document.parse(raw).root
        mine = [r for r in rows if isinstance(r, dict) and path_stem(r.get("__RowId", "")) in stems]
        if mine:
            row_tables[rel] = mine
            for r in mine:
                refs[r["__RowId"]] = renamed(r["__RowId"], path_stem(r["__RowId"]), stems[path_stem(r["__RowId"])])
    phase_ids = {r["__RowId"] for r in row_tables.get("RSDB/PhaseSetting.Product.100.rstbl.byml.zs", [])}
    phase_rows = row_tables.get("RSDB/PhaseSetting.Product.100.rstbl.byml.zs", [])
    trees = ai_tree_of(phase_rows, phase_ids)
    for t in trees:                                                 # its AI tree(s): Work/AI/Root/X.root.ain
        stem = path_stem(t)
        refs[t] = renamed(t, stem, new + stem[len(src):] if stem.startswith(src) else new + "_" + stem)

    # 2. the AI trees, copied with the new lines and animations
    pack = sarc.Sarc.parse(table_current(romfs, a.mod, AI_PACK))
    all_anims = set()
    changed = []
    for t in trees:
        tree = ainb.Ainb(pack.get(ain_to_pack(t)))
        all_anims.update(v for _, n, v in tree.string_params() if n == "ASName")
        for old, nw in says.items():
            n = tree.set_param_values("MessageLabel", old, nw)
            changed.append("line %s -> %s (%d place(s))" % (old, nw, n)) if n else print("Note: %s says no %s (ltdkit ai show %s)." % (t, old, src))
        for old, nw in anims.items():
            n = tree.set_param_values("ASName", old, nw)
            changed.append("animation %s -> %s (%d place(s))" % (old, nw, n)) if n else print("Note: %s plays no %s (ltdkit ai show %s)." % (t, old, src))
        tree.rename(path_stem(refs[t]) + ".root")
        pack.set(ain_to_pack(refs[t]), tree.build())
    if anims:
        known = set()
        for n in pack.names():
            if n.endswith(".ainb"):
                try:
                    known.update(v for _, k, v in ainb.Ainb(pack.get(n)).string_params() if k == "ASName")
                except ValueError:
                    pass
        for nw in anims.values():
            if nw not in known:
                print("Note: no AI tree of the game plays an animation named %s; check the spelling." % nw)
    written = []
    write_mod_file(a.mod, AI_PACK, pack.build())
    written.append(AI_PACK)

    # 3. the object: its own affordance key (its actor key) instead of the template's, or added to it ("acts like")
    ec_rel = "RSDB/ExecutionCondition.Product.100.rstbl.byml.zs"
    template_keys = set()
    for r in row_tables.get(ec_rel, []):
        template_keys.update(r.get("AffordanceLink", {}).get("KeyForMapObjectList", []))
    tp_ref = target["ComponentsKey"].get("MapObjectAITargetParamRef", "")
    pack_rel = "Pack/Actor/%s.pack.zs" % obj
    obj_pack = sarc.Sarc.parse(table_current(romfs, a.mod, pack_rel))
    tp_file = work_to_romfs(tp_ref) if tp_ref else None
    if not tp_file or tp_file not in obj_pack.names():
        raise SystemExit("%s has no MapObjectAITargetParam: Miis do not use it, so a behaviour cannot be tied to it." % obj)
    tp = byml.Document.parse(obj_pack.get(tp_file))
    akeys, ahash = list(tp.root.get("AIAffordanceKey", [])), list(tp.root.get("AIAffordanceHash", []))
    replaced = [k for k in akeys if k in template_keys]
    for k in replaced:
        i = akeys.index(k)
        akeys[i] = obj
        if i < len(ahash):
            ahash[i] = type(ahash[i])(murmur3_32(obj.encode()))
    if obj not in akeys:
        akeys.append(obj); ahash.append(type(ahash[0])(murmur3_32(obj.encode())) if ahash else murmur3_32(obj.encode()))
    tp.root["AIAffordanceKey"], tp.root["AIAffordanceHash"] = akeys, ahash
    obj_pack.set(tp_file, tp.build())
    write_mod_file(a.mod, pack_rel, obj_pack.build())
    written.append(pack_rel)

    # 4. every table: the behaviour's rows copied (tied to obj only); the object's target row; generic behaviours that
    #    named a replaced template key also name obj (it keeps looking, touching, ... as before)
    for table_file in sorted((romfs / "RSDB").glob("*.Product.100.rstbl.byml.zs")):
        rel = table_file.relative_to(romfs).as_posix()
        raw = cur(rel)
        doc, touched = None, False
        if rel in row_tables:
            doc = byml.Document.parse(raw)
            add = []
            for r in row_tables[rel]:
                c = rewrite_strings(r, refs)
                if rel.startswith("RSDB/AIDefine."):
                    c["Key"] = stems[r["Key"]]
                if rel == ec_rel:
                    c["AffordanceLink"]["KeyForMapObjectList"] = [obj]
                if rel.startswith("RSDB/AinParam.") and a.param:
                    for spec in a.param:
                        k, _, v = spec.partition("=")
                        entry = c.get("AinParamDic", {}).get(k)
                        if entry is None:
                            raise SystemExit("%s has no parameter %s (ltdkit ai show %s lists them)." % (src, k, src))
                        set_ain_param(entry, v)
                        changed.append("parameter %s = %s" % (k, v))
                add.append(c)
            doc.root = doc.root + add
            touched = True
        if rel == ec_rel and replaced:
            doc = doc or byml.Document.parse(raw)
            for r in doc.root:
                lst = r.get("AffordanceLink", {}).get("KeyForMapObjectList")
                if lst and r["__RowId"] not in refs.values() and any(k in lst for k in replaced) and obj not in lst and path_stem(r["__RowId"]) not in stems:
                    lst.append(obj); touched = True
        if rel == "RSDB/ActorAIAffordance.Product.100.rstbl.byml.zs":
            # every affordance key an object answers to has a row here (all 93 of the game's); a key without one froze the
            # game while it loaded (owner's session 19 Dec 2026 08:27, main thread spinning at frame 638): copy the template's
            doc = doc or byml.Document.parse(raw)
            have = {path_stem(r["__RowId"]) for r in doc.root}
            if obj not in have:
                tmpl = next((r for r in doc.root if path_stem(r["__RowId"]) in (replaced or sorted(template_keys))), None)
                if tmpl is None:
                    tmpl = next(r for r in doc.root if path_stem(r["__RowId"]) == "LookMapObject") if "LookMapObject" in have else doc.root[0]
                c = rewrite_strings(tmpl, {})
                c["__RowId"] = renamed(tmpl["__RowId"], path_stem(tmpl["__RowId"]), obj)
                doc.root = doc.root + [c]
                touched = True
        if rel == "RSDB/MapObjectAITargetParam.Product.100.rstbl.byml.zs":
            doc = doc or byml.Document.parse(raw)
            for r in doc.root:
                if r["__RowId"] == tp_ref:
                    r["AIAffordanceHash"] = [type(ahash[0])(x) for x in ahash] if ahash else []
                    touched = True
        if touched:
            doc.root = sorted(doc.root, key=lambda r: r["__RowId"].encode())
            write_mod_file(a.mod, rel, doc.build())
            written.append(rel)
    print("%s -> %s for %s: behaviour(s) %s; AI tree(s) %s" % (src, new, obj, ", ".join("%s->%s" % kv for kv in stems.items()),
                                                            ", ".join(ain_to_pack(refs[t]) for t in trees)))
    for c in changed:
        print("  " + c)
    if replaced:
        print("  %s now answers to %s instead of %s: the original's own behaviours leave it; generic ones (looking, touching) still include it."
              % (obj, obj, ", ".join(replaced)))
    else:
        print("  %s also answers to %s now (it acts like the behaviour's objects too)." % (obj, obj))
    if says:
        print("Give each new line text in %s: a base label and variants (NEW, NEW_V000, NEW_V001, ...), with ltdkit text build." % AIN_MSBT)
    finish_mod(a.mod, romfs, a, written, "the command you ran")
    return 0


def cmd_ai_tree(a):
    """A tree's nodes, numbered as ai build's files name them."""
    pack = sarc.Sarc.parse(table_current(find_romfs(a.romfs), a.mod, AI_PACK))
    name = "AI/%s.ainb" % treeedit.full_name(a.tree)
    if name not in pack.names():
        close = sorted(n[3:-5].removesuffix(".root") for n in pack.names() if n.endswith(".ainb") and a.tree.lower().removesuffix(".module") in n.lower())[:12]
        raise SystemExit("No tree %s.%s" % (a.tree, (" Similar: " + ", ".join(close)) if close else ""))
    print(ainbtree.AinbTree(pack.get(name)).describe())
    return 0


def tree_specs(folder):
    """[(path, spec)] of the tree files in a folder, checked."""
    out = []
    for p in sorted(Path(folder).rglob("*.json")):
        try:
            spec = json.loads(p.read_text(encoding="utf-8"))
            treeedit.check(spec)
        except ValueError as e:
            raise SystemExit("%s: %s" % (p, e))
        out.append((p, spec))
    if not out:
        raise SystemExit("No .json files in %s." % folder)
    return out


def cmd_ai_build(a):
    romfs = find_romfs(a.romfs)
    pack = sarc.Sarc.parse(table_current(romfs, a.mod, AI_PACK))

    def read_tree(name):
        full = "AI/%s.ainb" % treeedit.full_name(name)
        if full not in pack.names():
            raise ValueError("the game has no tree %s" % name)
        return pack.get(full)
    for p, spec in tree_specs(a.dir):
        full = "AI/%s.ainb" % treeedit.full_name(spec["tree"])
        if spec["tree"] != spec["from"] and full in pack.names():
            raise SystemExit("%s: there is a tree %s already (in the game, or built into this mod before)." % (p, spec["tree"]))
        try:
            data = treeedit.build(spec, read_tree)
        except ValueError as e:
            raise SystemExit("%s: %s" % (p, e))
        pack.set(full, data)
        print("AI tree %s from %s: %d edit(s), %d KB" % (spec["tree"], spec["from"], len(spec.get("edit", [])), (len(data) + 1023) // 1024))
    write_mod_file(a.mod, AI_PACK, pack.build())
    finish_mod(a.mod, romfs, a, [AI_PACK], "your .json files")
    return 0


def move_specs(folder):
    """{name for the AI trees: animation}, {file of the game: animations to take from it} of the files in a folder, checked."""
    out, take = {}, {}
    for p in sorted(Path(folder).rglob("*.json")):
        try:
            found, some = moves.check(json.loads(p.read_text(encoding="utf-8")))
        except ValueError as e:
            raise SystemExit("%s: %s" % (p, e))
        twice = set(found) & set(out)
        if twice:
            raise SystemExit("%s: %s is in another file, too." % (p, ", ".join(sorted(twice))))
        out.update(found)
        for file, names in some.items():
            take[file] = take.get(file, []) + names
    if not out and not take:
        raise SystemExit("No .json files in %s." % folder)
    return out, take


def take_films(romfs, film, take):
    """Puts animations of other files of the game into film (AnimationProduct, a Rig); their names."""
    done, have = [], set(film.animations())
    for file, some in take.items():
        source = Path(romfs) / "Model" / (file + ".bfres.zs")
        if not source.is_file():
            raise SystemExit("The game has no file %s." % file)
        data = rig.Rig(zs.read(source))
        names = data.animations()
        for pattern in some:
            found = [n for n in names if fnmatch.fnmatchcase(n, pattern)]
            if not found:
                raise SystemExit("%s has no animation %s." % (file, pattern))
            for name in found:
                if name in done:
                    continue
                if name in have:
                    raise SystemExit("There is an animation %s already." % name)
                film.set_animation(name, *names[name][1:], data.tracks(name))
                done.append(name)
                print("Took %s from %s" % (name, file))
    return done


def cmd_move_build(a):
    romfs = Path(find_romfs(a.romfs))
    wanted, take = move_specs(a.dir)
    film, written = rig.Rig(table_current(romfs, a.mod, MOVES_MODEL)), []
    if take_films(romfs, film, take):
        written.append(MOVES_MODEL)
    have = set(film.animations())
    missing = sorted(set(wanted.values()) - have)
    if missing:
        raise SystemExit("There is no animation %s. Put your own in first (ltdkit model build)." % ", ".join(missing))
    if written:
        write_mod_file(a.mod, MOVES_MODEL, film.build())
    if not wanted:
        finish_mod(a.mod, romfs, a, written, "your .json files")
        return 0
    own = Path(a.mod) / "romfs" / moves.LIST
    owner = (read_manifest(Path(a.mod)) or {}).get("id") or a.id or Path(a.mod).resolve().name
    try:
        data = moves.add((own if own.is_file() else romfs / moves.LIST).read_bytes(), wanted, owner)
    except ValueError as e:
        raise SystemExit(str(e))
    own.parent.mkdir(parents=True, exist_ok=True)
    own.write_bytes(data)
    for name, plays in sorted(wanted.items()):
        print("Move %s plays %s" % (name, plays))
    finish_mod(a.mod, romfs, a, written + [moves.LIST], "your .json files")
    return 0


# ---------------------------------------------------------------- dreams
# RSDB/DreamParam lists what a sleeping Mii can dream (with the prize), and each row names a RSDB/DemoParam row: the place, light, music,
# number of Miis and the script (an AI tree) of its scenes. A place of its own is a RSDB/MapFileParam row with two files in MapFile.
DREAM_ROW, DEMO_ROW, MAP_ROW = "Work/Dream/%s.game__DreamParam.gyml", "Work/DemoParam/%s.game__DemoParam.gyml", "Work/MapFileParam/%s.map__MapFileParam.gyml"
DREAM_TEXTS = "ProgramMsg/Demo/DemoDM.msbt"
NO_RULE, PRIZE_NONE, PRIZE_GOODS, PRIZE_CLOTH, PRIZE_FOOD, PRIZE_OUTFIT = 3069107721, 3069107721, 3620393536, 3030449660, 3056215344, 1796325783      # None, None, GoodsFixed, ClothFixed, FoodFixed, CoordinateFixed


def dream_rows(romfs):
    """{a dream's name: (its row, the row of its scenes)} of the game."""
    demos = {r["__RowId"]: r for r in table_look(rsdb_path(romfs, "DemoParam")).root}
    return {path_stem(r["__RowId"]).split(".")[0]: (r, demos[r["DemoParam"]]) for r in table_look(rsdb_path(romfs, "DreamParam")).root}


def tree_words(pack, name, seen=None):
    """{what: names} that a script and its pieces use: poses, outfits, effects."""
    seen = set() if seen is None else seen
    out = {"ASName": set(), "AutoChangeClothKey": set(), "XLinkKey": set()}
    if name in seen or "AI/%s.ainb" % name not in pack.names():
        return out
    seen.add(name)
    raw = pack.get("AI/%s.ainb" % name)
    text = ainbtree.AinbTree(raw).describe()
    for k in out:
        out[k].update(v for v in re.findall(r"%s = '([^']+)'" % k, text))
    for k, v in re.findall(r"in  string (\w*(?:Anime?Name|WearID)) = '([^']+)'", text):
        out["ASName" if "Anim" in k else "AutoChangeClothKey"].add(v)
    for sub in re.findall(r"^\[\d+\] (_LocalModule_\w+\.module)", text, re.M):
        for k, v in tree_words(pack, sub, seen).items():
            out[k] |= v
    return out


SOFT_GROUND = {0xff4ae68a, 0xa27341ed, 0xb6d76a62, 0x47f627bd, 0x9999d173}      # the kinds the game's own maps have plants on


def map_ground(romfs, place):
    """The squares of a small map: ~ water, . grass or sand, = paved."""
    grid = byml.Document.parse((romfs / "MapFile" / place["MapGridFileName"]).read_bytes()).root["root"]["Grid"]
    water = murmur3_32(b"Water")
    return ["".join("~" if c == water else "." if c in SOFT_GROUND else "=" for c in row) for row in grid]


MIDDLES = {"NoDir1Grid_Sprinkler": "ObjSprinkler", "Facility_Restaurant": "FacilityFamilyRestaurant", "Dir1Grid_TrafficLight": "ObjTrafficLight_01", "Dir2Grid_Bench": "ObjBenchPark_02"}


def map_middle(romfs, place, stage):
    """(object, x, y) the places of a dream are measured from, if its stage is built around one (category OriginalMap_MapObject).
    Without that object on its map a dream stays white and ends (1 Jan 2027)."""
    if stage["DemoStageCategory"] != murmur3_32(b"OriginalMap_MapObject"):
        return None
    kind = next((o for t, o in MIDDLES.items() if murmur3_32(t.encode()) == stage["DemoStageMapObjectType"]), None)
    for o in byml.Document.parse((romfs / "MapFile" / place["MapObjectFileName"]).read_bytes()).root["root"].values():
        if kind and o["Hash"] == murmur3_32(kind.encode()):
            return kind, int(o["Location"]["GridPos"]["GridPosX"]), int(o["Location"]["GridPos"]["GridPosY"])
    return None


def cmd_dream_list(a):
    romfs = Path(find_romfs(a.romfs))
    pack = sarc.Sarc.parse(zs.read(romfs / AI_PACK))
    rows = dream_rows(romfs)
    if a.dream and a.dream not in rows:
        raise SystemExit("No dream %s. The game has: %s" % (a.dream, ", ".join(rows)))
    for name, (row, demo) in rows.items():
        if a.dream and name != a.dream:
            continue
        own_place = demo["DemoStageParam"]["DemoStageMapFileParamId"]
        print("%-16s %d Mii(s)  %-9s %s" % (name, demo["ParticipantsNumMax"], demo["StartBgmName"], "a small map of its own" if own_place else "a room"))
        if a.dream:
            words = tree_words(pack, demo["DemoParamName"] + ".root")
            for k, what in (("ASName", "poses"), ("AutoChangeClothKey", "outfits (wear)")):
                print("  %s: %s" % (what, ", ".join(sorted(words[k])) or "none"))
            place = next((r for r in table_look(rsdb_path(romfs, "MapFileParam")).root if own_place and murmur3_32(r["Name"].encode()) == own_place), None)
            if place is not None:
                things = byml.Document.parse((romfs / "MapFile" / place["MapObjectFileName"]).read_bytes()).root["root"].values()
                called = {murmur3_32(r["Key"].encode()): r["Key"] for r in table_look(rsdb_path(romfs, "Actor")).root}
                at = {(o["Location"]["GridPos"]["GridPosX"], o["Location"]["GridPos"]["GridPosY"]): called.get(o["Hash"], "?") for o in things}
                ground = map_ground(romfs, place)
                print("  its map (~ water, . grass or sand, = paved, o has an object), x goes right, y goes down:")
                print("     " + "".join(str(x % 10) for x in range(len(ground[0]))))
                for y, row in enumerate(ground):
                    print("  %2d " % y + "".join("o" if (x, y) in at else c for x, c in enumerate(row)))
                middle = map_middle(romfs, place, demo["DemoStageParam"])
                if middle:
                    print("  places are measured from its %s at x %d, y %d (it stays when you give objects of your own)" % middle)
                print("  its objects: %s" % (", ".join("%s (%d, %d)" % (v, x, y) for (x, y), v in sorted(at.items())) or "none"))
    if not a.dream:
        print("Effects on Miis, in every dream: %s" % ", ".join(sorted(dreams.EFFECTS, key=str.lower)))
        print("ltdkit dream list NAME shows its poses, outfits and map.")
    return 0


def dream_specs(folder):
    """[(path, dream)] of the dream files in a folder, checked."""
    folder, out = Path(folder), []
    for p in [folder] if folder.is_file() else sorted(folder.rglob("*.json")):
        try:
            spec = json.loads(p.read_text(encoding="utf-8"))
            dreams.check(spec)
        except ValueError as e:
            raise SystemExit("%s: %s" % (p, e))
        odd = sorted({d["effect"] for s in spec["scenes"] for d in s.get("do", []) if "effect" in d} - set(dreams.EFFECTS))
        if odd:
            print("%s: the game plays no effect %s on Miis, so maybe you will not see it (ltdkit dream list)." % (p.name, ", ".join(odd)))
        out.append((p, spec))
    if not out:
        raise SystemExit("No .json files in %s." % folder)
    return out


def put_rows(romfs, mod, table, rows):
    """Rows for a table of the mod; one that is there already (built before) is replaced."""
    rel = "RSDB/%s.Product.100.rstbl.byml.zs" % table
    doc = byml.Document.parse(table_current(romfs, mod, rel))
    ids = {r["__RowId"] for r in rows}
    doc.root[:] = sorted([r for r in doc.root if r["__RowId"] not in ids] + rows, key=row_order)
    write_mod_file(mod, rel, doc.build())
    return rel


def hashed(like, text):
    """A name as the tables hold it: its hash, as the same kind of number as the one before."""
    return type(like)(murmur3_32(text.encode()) if text else 0)


def dream_prize(romfs, mod, row, prize):
    """What the dreamer brings back: a good, a food, a piece of clothing (yours or the game's), a whole outfit of the game, or nothing."""
    for k in list(row):
        if k.startswith("Treasure"):
            row[k] = type(row[k])() if isinstance(row[k], dict) else type(row[k])(NO_RULE if k.endswith("Rule") else 0)
    row["TreasureType"] = type(row["TreasureType"])(PRIZE_NONE)
    if not prize:
        return "no prize"
    if any(r["__RowId"] == prize for r in table_now(romfs, mod, "RSDB/Cloth.Product.100.rstbl.byml.zs").root):
        row["TreasureType"], row["TreasureClothKey"] = type(row["TreasureType"])(PRIZE_CLOTH), hashed(row["TreasureClothKey"], prize)
        return "prize: the clothing " + prize
    if any(r["Name"] == prize for r in table_now(romfs, mod, "RSDB/GoodsParam.Product.100.rstbl.byml.zs").root):
        row["TreasureType"], row["TreasureGoodsKey"] = type(row["TreasureType"])(PRIZE_GOODS), hashed(row["TreasureGoodsKey"], prize)
        return "prize: " + prize
    if any(r["Name"] == prize for r in table_now(romfs, mod, "RSDB/FoodParam.Product.100.rstbl.byml.zs").root):
        row["TreasureType"], row["TreasureFoodKey"] = type(row["TreasureType"])(PRIZE_FOOD), hashed(row["TreasureFoodKey"], prize)
        return "prize: the food " + prize
    if any(r["__RowId"].split("/")[-1].split(".")[0] == prize for r in table_now(romfs, mod, "RSDB/Coordinate.Product.100.rstbl.byml.zs").root):
        row["TreasureType"], row["TreasureCoordinateKey"] = type(row["TreasureType"])(PRIZE_OUTFIT), hashed(row["TreasureCoordinateKey"], prize)
        return "prize: the outfit " + prize
    raise SystemExit("The prize %s is no good, food, piece of clothing or outfit (ltdkit goods list, food list, cloth list; for one of your own, do its clone first)." % prize)


def cmd_dream_build(a):
    romfs = Path(find_romfs(a.romfs))
    stock, specs = dream_rows(romfs), dream_specs(a.dir)
    pack = sarc.Sarc.parse(table_current(romfs, a.mod, AI_PACK))
    read_tree = lambda n: pack.get("AI/%s.ainb" % n)
    actors = {r["Key"] for r in table_now(romfs, a.mod, "RSDB/Actor.Product.100.rstbl.byml.zs").root}
    demo_rows, rows, maps, written = [], [], [], [AI_PACK]
    for p, spec in specs:
        name, like = spec["dream"], spec.get("like", "Watering")
        if name in stock:
            raise SystemExit("%s: the game has a dream %s: take another name." % (p, name))
        if like not in stock:
            raise SystemExit("%s: the game has no dream %s. It has: %s" % (p, like, ", ".join(stock)))
        full, tree = "Dream" + name, "Dream%s.root" % name
        row, demo = copy.deepcopy(stock[like][0]), copy.deepcopy(stock[like][1])
        try:
            pack.set("AI/%s.ainb" % tree, dreams.build(spec, read_tree, tree))
        except ValueError as e:
            raise SystemExit("%s: %s" % (p, e))
        # its scenes: the place, light and music of the one it is like
        extra = sorted({m.group(1) for m in (re.match(r"(?:Mii)?(Demo[A-Z]{2}\d{6})", x) for x in dreams.poses(spec)) if m} - {demo["DemoParamName"]})
        if len(extra) > 1:
            raise SystemExit("%s: its poses come from %d other dreams (%s). A dream can take poses from the one it is like and from one more." % (p, len(extra), ", ".join(extra)))
        demo.update(__RowId=DEMO_ROW % full, DemoParamName=full, AinName="Work/AI/Root/Demo/DemoSB/%s.ain" % tree, AinParamName="", ParticipantsNumMin=type(demo["ParticipantsNumMin"])(spec.get("miis", 1)),
                    ParticipantsNumMax=type(demo["ParticipantsNumMax"])(spec.get("miis", 1)), ParticipantsNumOverwrite=[], DemoForkStrMainAry=[], DemoForkStrSub1Ary=[], DemoForkStrSub2Ary=[],
                    DemoFaderTypeOverwrite=[], StartBgmNameOverwrite=[], DemoGadgetListParamAry=[])
        if extra:
            demo["CustomAnimationArchiveName"] = "Animation" + extra[0]
        if spec.get("music"):
            demo["StartBgmName"] = spec["music"]
        if spec.get("objects"):
            stage = demo["DemoStageParam"]
            place = next((r for r in table_look(rsdb_path(romfs, "MapFileParam")).root if murmur3_32(r["Name"].encode()) == stage["DemoStageMapFileParamId"]), None)
            if place is None:
                raise SystemExit("%s: %s is in a room, so it has no ground for \"objects\". Take one with a small map (ltdkit dream list)." % (p, like))
            unknown = sorted({o["object"] for o in spec["objects"]} - actors)
            if unknown:
                raise SystemExit("%s: no object %s (ltdkit place list)." % (p, ", ".join(unknown)))
            ground = map_ground(romfs, place)
            for o in spec["objects"]:
                if not (0 <= o["y"] < len(ground) and 0 <= o["x"] < len(ground[0])):
                    raise SystemExit("%s: %s at x %d, y %d is outside the map (ltdkit dream list %s shows it)." % (p, o["object"], o["x"], o["y"], like))
            objects = byml.Document.parse((romfs / "MapFile/DemoPR000046_MapObject.byml").read_bytes())
            one = objects.root["root"]["Object_0"]
            middle = map_middle(romfs, place, stage)
            if middle and not any(o["object"] == middle[0] for o in spec["objects"]):
                spec = dict(spec, objects=spec["objects"] + [{"object": middle[0], "x": middle[1], "y": middle[2]}])
                print("%s: %s stays at x %d, y %d: this dream's places are measured from it." % (name, *middle))
            objects.root["root"] = {}
            for i, o in enumerate(spec["objects"]):
                x = copy.deepcopy(one)
                x["Hash"], x["MapObjectMisc"]["RotY"] = hashed(x["Hash"], o["object"]), float(o.get("turn", 0))
                x["Location"]["GridPos"].update(GridPosX=type(one["Location"]["GridPos"]["GridPosX"])(o["x"]), GridPosY=type(one["Location"]["GridPos"]["GridPosY"])(o["y"]))
                objects.root["root"]["Object_%d" % i] = x
            objects.root["root"] = dict(sorted(objects.root["root"].items()))
            grid, things = "MapFile/%s_MapGrid.byml" % full, "MapFile/%s_MapObject.byml" % full
            write_mod_file(a.mod, grid, (romfs / "MapFile" / place["MapGridFileName"]).read_bytes())
            write_mod_file(a.mod, things, objects.build())
            written += [grid, things]
            place = dict(copy.deepcopy(place), __RowId=MAP_ROW % full, Name=full, MapGridFileName=grid[8:], MapObjectFileName=things[8:])
            maps.append(place)
            stage["DemoStageMapFileParamId"] = hashed(stage["DemoStageMapFileParamId"], full)
        demo_rows.append(demo)
        # the dream itself
        row.update(__RowId=DREAM_ROW % name, DemoParam=demo["__RowId"], Probability=type(row["Probability"])(spec.get("chance", 1.0)))
        row["AdditionalCondition"] = type(row["AdditionalCondition"])(NO_RULE)
        row["DemoForkSelectType"] = copy.copy(stock["Sheep"][0]["DemoForkSelectType"])
        won = dream_prize(romfs, a.mod, row, spec.get("prize"))
        rows.append(row)
        print("Dream %s: %d scene(s), %d Mii(s), %d line(s), %s; like %s." % (name, len(spec["scenes"]), spec.get("miis", 1), len(dreams.lines(spec)), won, like))
    write_mod_file(a.mod, AI_PACK, pack.build())
    written += [put_rows(romfs, a.mod, "DemoParam", demo_rows), put_rows(romfs, a.mod, "DreamParam", rows)]
    if maps:
        written.append(put_rows(romfs, a.mod, "MapFileParam", maps))
    said = [x for _, spec in specs for x in dreams.lines(spec)]
    for lang in LANGS if said else ():
        try:
            rel = "Mals/" + mals_path(romfs, lang).name
        except SystemExit:
            continue                               # (a dump without this language)
        s = sarc.Sarc.parse(table_current(romfs, a.mod, rel))
        m = msbt.Msbt.parse(s.get(DREAM_TEXTS), tag_names(s))
        for label, text in said:
            put_text(m, label, text if isinstance(text, str) else text.get(lang) or text.get(lang[2:]) or text["en"])
        s.set(DREAM_TEXTS, m.build())
        write_mod_file(a.mod, rel, s.build())
        written.append(rel)
    finish_mod(a.mod, romfs, a, written, "your .json files")
    return 0


# ---------------------------------------------------------------- a Mii's look (field 0x881CA27A, 152 bytes: ltdformats/miilook.py)
def mii_look_get(rec):
    return miilook.get(rec)


def mii_extras_file(path):
    """free-mii-parts.txt of the island whose Mii.sav is at path (see miilook.py and examples/free-mii-parts)."""
    return path.parent.parent / miilook.EXTRAS_FILE


def mii_extras(path, look):
    number = miilook.ticket(look)
    return miilook.read_lines(mii_extras_file(path)).get(number, {}) if number else {}


def mii_parts_index(romfs):
    rows = load_rsdb(romfs, "MiiParts").root
    out = {}
    for r in rows:
        out.setdefault(r["Category"], set()).add(r["PartsIndex"])
    out["HairAll"] = out.get("Hair", set())
    return out


def cmd_mii_look(a):
    path, save = open_mii_save(a)
    if a.slot not in used_slots(save):
        raise SystemExit("Slot %d is empty." % a.slot)
    rec = save.get_slot(APPEARANCE, a.slot)
    look, more = mii_look_get(rec), miilook.show_extras(mii_extras(path, rec))
    if a.json:
        print(json.dumps({"slot": a.slot, "name": mii_name(save, a.slot), "look": look, "free_parts": more}))
        return 0
    print("%s (slot %d)" % (mii_name(save, a.slot), a.slot))
    for k, v in look.items():
        f = miilook.FIELDS.get(k)
        print("  %-22s %4d%s" % (k, v, "" if f is None or f["kind"] == "type" else "   (%d to %d%s)" % (f["min"], f["max"], ", %s" % ("#%06X" % miilook.COMMON[v]) if f["kind"] == "colour" and v < 100 else "")))
    if more:
        print("Beyond the game's limits (shown with the mod Free Mii Parts):")
        for k, v in more.items():
            print("  %-22s %s" % (k, v))
    return 0


def cmd_mii_set(a):
    romfs = Path(find_romfs(a.romfs))
    path, save = open_mii_save(a)
    if a.slot not in used_slots(save):
        raise SystemExit("Slot %d is empty." % a.slot)
    old = save.get_slot(APPEARANCE, a.slot)
    extras = mii_extras(path, old)
    try:
        new, more = miilook.change(old, extras, parse_changes(a.change), mii_parts_index(romfs))
    except ValueError as e:
        raise SystemExit("%s" % e)
    if new == old and more == extras:
        print("Nothing changes.")
        return 0
    if game_running():
        raise SystemExit("The game is running: close it first (it would overwrite the change).")
    before = mii_look_get(old)
    for k, v in mii_look_get(new).items():
        if before[k] != v:
            print("  %-22s %4d -> %d" % (k, before[k], v))
    if more != extras:
        for k, v in miilook.show_extras(more).items():
            print("  %-22s %s   (with the mod Free Mii Parts)" % (k, v))
        new = miilook.with_ticket(new, miilook.add_line(mii_extras_file(path), more))
    save.set_slot(APPEARANCE, a.slot, new)
    write_mii_save(path, save)
    return 0


# The launcher's Mii editor: tabs in the order of the game's editor; each part list in Mii/PartsOrder order with its icon
# (RSDB/MiiParts EditorIconName, a texture of Tex/Pack/MiiEditorIcon.bntx.zs). Slider ranges: the classic Mii ranges, the
# eyes' confirmed by edits (size reached 7 at the top).
MII_EDITOR_TABS = [
    ("Face", [("face", "Faceline"), ("skin_colour", None)]),
    ("Hair", [("hair", "HairAll"), ("hair_colour", None)]),
    ("Eyebrows", [("eyebrows", "Eyebrow"), ("eyebrow_colour", None), ("eyebrow_size", None), ("eyebrow_stretch", None),
                  ("eyebrow_rotation", None), ("eyebrow_spacing", None), ("eyebrow_height", None)]),
    ("Eyes", [("eyes", "Eye"), ("eye_colour", None), ("eye_size", None), ("eye_stretch", None), ("eye_rotation", None),
              ("eye_spacing", None), ("eye_height", None), ("eyelashes", "EyelashUpper")]),
    ("Nose", [("nose", "Nose"), ("nose_size", None), ("nose_height", None)]),
    ("Mouth", [("mouth", "Mouth"), ("mouth_colour", None), ("mouth_size", None), ("mouth_stretch", None), ("mouth_height", None)]),
    ("Ears", [("ears", "Ear")]),
    ("Glasses", [("glasses", "Glass"), ("glasses_colour", None), ("glasses_size", None), ("glasses_height", None)]),
    ("Extras", [("beard", "Beard"), ("beard_colour", None), ("moustache", "Mustache"), ("moustache_colour", None),
                ("moustache_size", None), ("moustache_height", None), ("mole", None)]),
]


def cmd_mii_editor_data(a):
    romfs = Path(find_romfs(a.romfs))
    out = Path(a.out)
    icons = out / "icons"
    icons.mkdir(parents=True, exist_ok=True)
    parts = load_rsdb(romfs, "MiiParts").root
    by_cat = {}
    for r in parts:
        by_cat.setdefault(r["Category"], {})[r["PartsIndex"]] = r
    by_cat["HairAll"] = by_cat.get("Hair", {})
    want = set()
    cats = {}
    for cat in sorted({c for _, fields in MII_EDITOR_TABS for _, c in fields if c}):
        f = romfs / "Mii/PartsOrder" / (cat + ".mii__PartsOrder.bgyml")
        order = []
        if f.is_file():
            root = byml.Document.parse(f.read_bytes()).root
            order = [int(x) for x in (root.get("Order", []) if isinstance(root, dict) else root)]
        if not order:
            order = sorted(i for i, r in by_cat.get(cat, {}).items() if r.get("IsVisibleInEditor", True))
        entries = []
        for i in order:
            r = by_cat.get(cat, {}).get(i)
            if r is None:
                continue
            icon = r.get("EditorIconName", "") or ""
            entries.append({"index": i, "icon": icon, "name": r.get("FileName", "")})
            if icon:
                want.add(icon)
        cats[cat] = entries
    tex = bntx.Bntx.parse(zs.read(romfs / "Tex/Pack/MiiEditorIcon.bntx.zs"))
    have = {t.name: t for t in tex.textures}
    made = 0
    for name in sorted(want):
        t = have.get(name)
        target = icons / (name + ".png")
        if t is None or (target.is_file() and not a.force):
            continue
        t.image().save(target)
        made += 1
    for entries in cats.values():                  # (some mouths and old hairstyles name no icon: try their file names)
        for e in entries:
            if e["icon"] in have:
                continue
            guesses = ["MiiEditor_Face_%s_Uit" % e["name"], "MiiEditor_Face_%s_Uit" % e["name"].replace("Legacy", ""),
                       "MiiEditor_Face_%scolor_Uit" % e["name"], "MiiEditor_Face_%s%03d_Uit" % (re.sub(r"\d+$|Nothing$", "", e["name"]), e["index"])]
            e["icon"] = next((g for g in guesses if g in have), "")
            if e["icon"] and not (icons / (e["icon"] + ".png")).is_file():
                have[e["icon"]].image().save(icons / (e["icon"] + ".png"))
                made += 1
    fields = {k: {"offset": f["offset"], "size": f["size"], "kind": f["category"] or f["kind"], "sure": True, **({} if f["kind"] == "type" else {"min": f["min"], "max": f["max"]})}
              for k, f in miilook.FIELDS.items()}
    data = {"tabs": [{"name": n, "fields": [{"field": f, "category": c} for f, c in fl]} for n, fl in MII_EDITOR_TABS],
            "categories": cats, "fields": fields}
    (out / "mii-editor.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    print("Wrote %s: %d categories, %d icon(s) exported (%d wanted, %d in the game's icon file)." % (out / "mii-editor.json", len(cats), made, len(want), len(have)))
    print("These are made from the game's files: keep them on this PC.")
    return 0


def cmd_font_export(a):
    romfs = find_romfs(a.romfs)
    s = sarc.Sarc.parse(zs.read(Path(romfs) / "Font" / "Font.Nin_NX_NVN.bfarc.zs"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for name in s.names():
        if not name.endswith((".bfotf", ".bfttf")) or (a.match and not fnmatch.fnmatch(name.rsplit("/", 1)[-1], a.match)):
            continue
        plain = bfont.decode(s.get(name))
        target = out / (name.rsplit("/", 1)[-1].rsplit(".", 1)[0] + bfont.extension(plain))
        target.write_bytes(plain)
        print("%s  %d KB" % (target, len(plain) // 1024))
        n += 1
    print("%d font(s). They are the game's own: for your own use on this PC only." % n)
    return 0


# What the game writes with which font: its font lists (fcpx) and the font in them that has the letters.
FONT_USES = {"talk": ("Nomal_00", "NomalL_00"), "menus": ("System_00", "SystemS_00", "SystemL_00"), "serif": ("Mincho_00",), "small": ("Ruby_00",)}
FONT_ARCHIVES = {"all": "Font.", "CNzh": "Font_CNzh.", "KRko": "Font_KRko.", "TWzh": "Font_TWzh."}


def cmd_font_build(a):
    romfs = find_romfs(a.romfs)
    files = sorted(p for p in Path(a.dir).rglob("*") if p.suffix.lower() in (".ttf", ".otf"))
    if not files:
        raise SystemExit("No .ttf or .otf font in %s." % a.dir)
    uses = a.where or ["talk", "menus"]
    done, written = [], []
    for lang in a.lang or ["all"]:
        rel = next("Font/" + f.name for f in sorted((Path(romfs) / "Font").iterdir()) if f.name.startswith(FONT_ARCHIVES[lang]))
        s = sarc.Sarc.parse(table_current(romfs, a.mod, rel))
        for path in files:
            plain = path.read_bytes()
            try:
                data, have = bfont.encode(plain), bfont.letters(plain)
            except (ValueError, struct.error, IndexError) as e:
                raise SystemExit("%s: %s" % (path, e))
            name = "Mod" + (re.sub(r"[^A-Za-z0-9]", "", path.stem) or "Font")[:28] + "%04x" % (zlib.crc32(plain) & 0xFFFF) + (".bfotf" if plain[:4] == b"OTTO" else ".bfttf")
            s.set("scft/" + name, data)
            for use in uses:
                for chain in FONT_USES[use]:
                    inner = "fcpx/%s.bfcpx" % chain
                    if inner not in s.names():
                        continue
                    c = bfont.Chain(s.get(inner))
                    if name in [x[0] for x in c.fonts]:
                        continue
                    stock = [x[0] for x in c.fonts if not x[0].startswith("Mod")]
                    c.add(name, stock[-1], a.size)
                    s.set(inner, c.build())
            if lang == (a.lang or ["all"])[0]:
                missing = [ch for ch in map(chr, [*range(0x21, 0x7F), *(ord(x) for x in "\u00e9\u00e8\u00fc\u00f1\u00df\u00e7")]) if ord(ch) not in have]
                done.append("%s: %d letter(s)%s" % (path.name, len(have), ", but not %s (those stay in the game's own font)" % " ".join(missing[:12]) if missing else ""))
        write_mod_file(a.mod, rel, s.build())
        written.append(rel)
    print("\n".join(done))
    print("The game writes with it: %s." % ", ".join({"talk": "what Miis and windows say", "menus": "menus and names", "serif": "the serif letters", "small": "the small letters over others"}[u] for u in uses))
    finish_mod(a.mod, romfs, a, written, "your font files: share only fonts whose licence allows it")
    return 0


def diff(old, new, path="$"):
    """Readable list of what changed between two BYML values."""
    if type(old) is not type(new) and not (isinstance(old, dict) and isinstance(new, dict)):
        return ["%s: %s -> %s" % (path, short(old), short(new))]
    if isinstance(old, dict):
        out = []
        for k in old.keys() | new.keys():
            p = "%s.%s" % (path, k)
            if k not in new:
                out.append("%s: removed" % p)
            elif k not in old:
                out.append("%s: added %s" % (p, short(new[k])))
            else:
                out += diff(old[k], new[k], p)
        return sorted(out)
    if isinstance(old, list):
        out = []
        for i in range(max(len(old), len(new))):
            p = "%s[%d]" % (path, i)
            if i >= len(new):
                out.append("%s: removed" % p)
            elif i >= len(old):
                out.append("%s: added %s" % (p, short(new[i])))
            else:
                out += diff(old[i], new[i], p)
        return out
    return [] if old == new else ["%s: %s -> %s" % (path, short(old), short(new))]


def short(v):
    s = bymljson.dumps(v) if v is None or isinstance(v, (dict, list, bool, int, float, str, byml.Binary)) else repr(v)
    s = " ".join(s.split())
    return s if len(s) <= 60 else s[:57] + "..."


# ---------------------------------------------------------------- code mods (a DLL that hooks the game's code)
CODEMOD = HERE / "codemod"
CODE_TEMPLATE = r'''/* %(name)s: a LTDSDK code mod (plugin.dll). sdk-tools\codemod\include\ltdmod.h explains the api.
 * Build:  native-test\upstream\deps\python\python.exe sdk-tools\ltdkit.py code build <this mod folder> */
#include "ltdmod.h"

static const LtdApi *api;

LTD_EXPORT int tomo_mod_init(const LtdApi *a) {
    api = a;
    if (api->version < 2) return 0;                  /* needs LTDLauncher 0.11 or later */
    api->log("[%(name)s] loaded (game %%s)", api->game_version);
    /* Install hooks here, e.g.:
     *   static LtdOrig orig;
     *   static void mine(LtdCtx *c, void *user) { orig(c); }
     *   if (!api->hook(0x7100000000 + OFFSET, mine, 0, &orig)) api->log("[%(name)s] hook refused"); */
    return 1;
}
'''


def linux_clang():
    clang = os.environ.get("RECOMP_CLANG") or shutil.which("clang")
    if not clang:
        raise SystemExit("clang is missing: " + ("run  xcode-select --install  in the Terminal." if sys.platform == "darwin" else "install it with your package manager (LTDLauncher's linux/install.sh does)."))
    return clang


def build_plugin_linux(mod, srcs):
    """plugin.so from the same sources: the port loads it on Linux and macOS as it loads plugin.dll on Windows."""
    clang = linux_clang()
    obj_dir = mod / "code" / "obj"
    obj_dir.mkdir(parents=True, exist_ok=True)
    objs = []
    flags = ["-O2", "-fPIC", "-fvisibility=hidden", "-fms-extensions", "-fdeclspec", "-I", str(CODEMOD / "include"), "-Wall", "-Wno-unused-function", "-Wno-format", "-c"]
    for s in srcs:
        o = obj_dir / (s.name + ".o")
        lang = ["-xc++", "-std=c++17", "-fno-exceptions", "-fno-rtti"] if s.suffix == ".cpp" else ["-std=gnu11"]
        r = subprocess.run([clang] + flags + lang + [str(s), "-o", str(o)], capture_output=True, text=True)
        out = (r.stdout + r.stderr).strip()
        if out:
            print(out)
        if r.returncode:
            raise SystemExit("%s did not compile." % s.name)
        objs.append(o)
    so = mod / PLUGIN
    whole = [] if sys.platform == "darwin" else ["-Wl,-z,defs"]     # a missing function is an error (on macOS it always is)
    r = subprocess.run([clang, "-shared"] + whole + ["-o", str(so)] + [str(o) for o in objs] + ["-lm", "-lc"], capture_output=True, text=True)
    out = (r.stdout + r.stderr).strip()
    if out:
        print(out)
    if r.returncode or not so.exists():
        raise SystemExit("plugin.so did not link.")
    return so


def find_llvm():
    for base in (HERE.parent / "native-test" / "upstream" / "deps" / "llvm" / "bin", Path(os.environ["LTD_LLVM"]) if os.environ.get("LTD_LLVM") else None):
        if base and (base / "clang.exe").exists() and (base / "lld-link.exe").exists():
            return base / "clang.exe", base / "lld-link.exe"
    raise SystemExit("LLVM (clang.exe + lld-link.exe) not found: it comes with the port's build (native-test\\upstream\\deps\\llvm), "
                     "or set LTD_LLVM to a folder holding both.")


def read_manifest(mod):
    manifest = Path(mod) / "mod.json"
    return json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else None


def write_manifest(mod, data):
    (Path(mod) / "mod.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def code_manifest(mod, m):
    """LTDLauncher's kinds: native = plugin.dll only, mixed = plugin.dll + romfs; both have entryPoint plugin.dll."""
    m["kind"] = "mixed" if (Path(mod) / "romfs").is_dir() else "native"
    m["entryPoint"] = "plugin.dll"
    m.pop("code", None)
    write_manifest(mod, m)


def cmd_code_new(a):
    mod = Path(a.mod)
    m = read_manifest(mod)
    if m is None:
        mod_id = a.id or re.sub(r"[^A-Za-z0-9_.-]", "", mod.name) or "MyCodeMod"
        if not MOD_ID.fullmatch(mod_id):
            raise SystemExit("Choose a mod id with --id (letters, digits, _ . -).")
        m = {"id": mod_id, "name": a.name or mod_id, "version": "0.1.0", "gameVersion": a.game_version}
    src = mod / "code" / "src"
    src.mkdir(parents=True, exist_ok=True)
    name = a.file or re.sub(r"[^A-Za-z0-9_.-]", "", m["id"]) or "mod"
    f = src / (name + ".c")
    if f.exists():
        raise SystemExit("%s already exists." % f)
    f.write_text(CODE_TEMPLATE % {"name": name}, encoding="utf-8")
    code_manifest(mod, m)
    print("Wrote %s" % f)
    print("mod.json: kind %s, entry point plugin.dll. Next: edit the .c file, then: ltdkit code build %s" % (m["kind"], mod))


def code_import_libs(lld):
    out = CODEMOD / "lib" / "build"
    out.mkdir(parents=True, exist_ok=True)
    libs = []
    for d in sorted((CODEMOD / "lib").glob("*.def")):
        lib = out / (d.stem + ".lib")
        if not lib.exists() or lib.stat().st_mtime < d.stat().st_mtime:
            # lld-link with a .def and no objects writes the import library alone (as the port's build.py does)
            r = subprocess.run([str(lld), "/machine:x64", "/def:" + str(d), "/out:" + str(lib)], capture_output=True, text=True)
            if r.returncode or not lib.exists():
                raise SystemExit("could not make %s:\n%s" % (lib.name, (r.stdout + r.stderr)[-1500:]))
        libs.append(lib)
    return libs


def cmd_code_build(a):
    mod = Path(a.mod)
    m = read_manifest(mod)
    if m is None:
        raise SystemExit("%s has no mod.json (ltdkit code new --mod %s makes one)." % (mod, mod))
    srcs = sorted((mod / "code" / "src").glob("*.c")) + sorted((mod / "code" / "src").glob("*.cpp"))
    if not srcs:
        raise SystemExit("No sources in %s (ltdkit code new --mod %s makes one)." % (mod / "code" / "src", mod))
    mod_settings(mod)                                          # (a mistake in settings.json is told here)
    if not WINDOWS:
        so = build_plugin_linux(mod, srcs)
        if b"tomo_mod_init" not in so.read_bytes():
            raise SystemExit("plugin.so has no tomo_mod_init: write LTD_EXPORT int tomo_mod_init(const LtdApi *api) { ... }")
        code_manifest(mod, m)
        print("Built %s (%d KB); mod.json kind %s." % (so, (so.stat().st_size + 1023) // 1024, m["kind"]))
        return
    clang, lld = find_llvm()
    obj_dir = mod / "code" / "obj"
    obj_dir.mkdir(parents=True, exist_ok=True)
    objs = []
    flags = ["--target=x86_64-pc-windows-msvc", "-O2", "-ffreestanding", "-fno-stack-protector", "-fms-extensions",
             "-I", str(CODEMOD / "include"), "-Wall", "-Wno-unused-function", "-c"]
    for s in srcs + [CODEMOD / "lib" / "support.c"]:
        o = obj_dir / ((s.stem if s in srcs else "_support") + ".obj")
        lang = ["-xc++", "-std=c++17", "-fno-exceptions", "-fno-rtti"] if s.suffix == ".cpp" else ["-std=c11"]
        r = subprocess.run([str(clang)] + flags + lang + [str(s), "-o", str(o)], capture_output=True, text=True)
        out = (r.stdout + r.stderr).strip()
        if out:
            print(out)
        if r.returncode:
            raise SystemExit("%s did not compile." % s.name)
        objs.append(o)
    dll = mod / "plugin.dll"
    r = subprocess.run([str(lld), "/dll", "/noentry", "/nodefaultlib", "/machine:x64", "/include:ltd_uses_windows", "/out:" + str(dll)] + [str(o) for o in objs]
                       + [str(l) for l in code_import_libs(lld)], capture_output=True, text=True)
    out = (r.stdout + r.stderr).strip()
    if out:
        print(out)
    if r.returncode or not dll.exists():
        raise SystemExit("plugin.dll did not link.")
    for leftover in (mod / "plugin.lib", mod / "plugin.exp"):
        if leftover.exists():
            leftover.unlink()
    if b"tomo_mod_init" not in dll.read_bytes():
        raise SystemExit("plugin.dll has no tomo_mod_init: write LTD_EXPORT int tomo_mod_init(const LtdApi *api) { ... }")
    code_manifest(mod, m)
    print("Built %s (%d KB); mod.json kind %s." % (dll, (dll.stat().st_size + 1023) // 1024, m["kind"]))
    print("Tick the mod in LTDLauncher > Mods; the launcher asks before every visit that runs a code mod.")

# ---------------------------------------------------------------- .ltdlmod: one file per mod, a recipe compiled on the player's PC
# A .ltdlmod is a zip holding the mod's SOURCE: mod.json, recipe.json and the inputs of its steps (changed text lines, data
# patches and row patches, PNGs, WAVs, C code). It never holds the game's files. LTDLauncher (ltdkit compile) builds it
# into a mod folder against the player's own game dump. ltdkit pack makes one from a mod's source folder and keeps only
# what the modder changed (text lines, data keys, table rows, textures that differ from the game's).
LTDLMOD_FORMAT = 1                                # (LTDLauncher 0.2.0 takes no other)
# What LTDSDK 0.2.0 does not know. Such a mod says so in its description: the launcher shows that before it installs one.
NEWER_CODE = re.compile(rb"ltdscene\.h|LtdLock|ltd_time|(?<![>.\w])(?:(?:pow|exp|log|log2|log10|fmod|tan|asin|acos|atan|atan2|ceil|round|cbrt)f?\(|str(?:cpy|ncpy|cat|ncat|rchr|tok|cspn|spn|tod|tof|toul|toll)\(|(?:qsort|bsearch|rand|srand|abs|remove|rename|_mkdir|getenv|fseek|ftell|fputs)\()")
NEEDS = "Needs LTDSDK %s or newer."


def see_through(png):
    from PIL import Image
    with Image.open(io.BytesIO(png)) as im:
        return im.convert("RGBA").getextrema()[3][0] < 128


CODE_040 = re.compile(rb"ltdevents\.h|ltdpage\.h|ltdanswers\.h|\bltd_(?:type|remember|remembered|today|setting\w*)\(|\bLTD_(?:JAPANESE|KOREAN|CHINESE|TAIWANESE)\b")


def needs_newer(recipe, files):
    """The LTDSDK a package needs when 0.2.0 cannot build it; None when it can."""
    numbers = lambda v: isinstance(v, list) and any(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)
    trees = tuple(s["dir"] + "/" for s in recipe["steps"] if s["do"] == "ai build")
    if any(s["do"] == "move build" for s in recipe["steps"]) or trees and any(n.startswith(trees) and re.search(rb'"do":\s*"(branch|start)"', raw) for n, raw in files.items()):
        return "0.4.2"
    if any(n.startswith("code/src/") and CODE_040.search(raw) for n, raw in files.items()):
        return "0.4.0"
    if any(s["do"] in ("dream build", "page add") for s in recipe["steps"]) or any(s.get("accent") in ("japanese", "korean", "chinese", "taiwanese") for s in recipe["steps"]):
        return "0.4.0"
    if any(n.endswith(".bwav.opus") for n in files):
        return "0.3.2"
    if any(n.startswith("code/src/") and b"ltdvoice.h" in raw for n, raw in files.items()):
        return "0.3.0"
    if any(re.search(r"Cloth\w+_Alb[^/]*\.png$", n) and see_through(raw) for n, raw in files.items()):
        return "0.3.0"
    for s in recipe["steps"]:
        if s["do"] in ("place walls", "font build", "food clone", "goods clone", "quirk clone", "cloth sign") or s["do"] == "layout clone" and "text" in s or any(numbers(v) for k, v in s.items() if k != "loop"):
            return "0.3.0"
    for s in recipe["steps"]:
        if s["do"] in ("place play", "ai build", "tex clone") or s["do"] == "place clone" and {"shop", "code", "bare"} & set(s) \
                or s["do"] == "tex build" and {"resize", "format"} & set(s) or s["do"] == "text build" and s.get("lang") == "all":
            return "0.2.1"
    newer = any(n.endswith(".glb") or ".bars.zs/" in n or n.startswith("code/src/") and NEWER_CODE.search(raw) for n, raw in files.items())
    return "0.2.1" if newer else None


COMPILING = False                                 # set by cmd_compile: the steps' "put the folder in mod-kit" hints do not apply
RECIPE_STEPS = {                                  # do -> (ltdkit words, positional field, the step's input folder field)
    "place clone": (["place", "clone"], "source", None),
    "place look": (["place", "look"], "key", None),
    "place play": (["place", "play"], "key", None),
    "place walls": (["place", "walls"], "key", None),
    "cloth clone": (["cloth", "clone"], "source", None),
    "cloth cutout": (["cloth", "cutout"], "key", None),
    "part clone": (["part", "clone"], "source", None),
    "food clone": (["food", "clone"], "source", None),
    "goods clone": (["goods", "clone"], "source", None),
    "quirk clone": (["quirk", "clone"], "source", None),
    "cloth sign": (["cloth", "sign"], "dir", "dir"),
    "layout clone": (["layout", "clone"], "source", None),
    "ai clone": (["ai", "clone"], "behaviour", None),
    "ai build": (["ai", "build"], "dir", "dir"),
    "move build": (["move", "build"], "dir", "dir"),
    "dream build": (["dream", "build"], "dir", "dir"),
    "page add": (["page", "add"], "page", None),
    "tex clone": (["tex", "clone"], "source", None),
    "text build": (["text", "build"], "dir", "dir"),
    "data build": (["data", "build"], "dir", "dir"),
    "tex build": (["tex", "build"], "dir", "dir"),
    "model build": (["model", "build"], "dir", "dir"),
    "sound build": (["sound", "build"], "dir", "dir"),
    "font build": (["font", "build"], "dir", "dir"),
    "code build": (None, None, None),
    "files": (None, "dir", "dir"),
}
PACK_TYPES = {"text build": (".txt",), "data build": (".json",), "tex build": (".png",), "model build": (".obj", ".glb"), "sound build": SOUND_TYPES, "font build": (".ttf", ".otf"), "cloth sign": (".png",), "ai build": (".json",), "move build": (".json",), "dream build": (".json",),
              "files": None}          # files: any type, but never a copy of a game file
CODE_TYPES = (".c", ".cpp", ".h", ".hpp")
PACK_EXTRA = ("README.md", "README.txt", "LICENSE", "LICENSE.txt", "icon.png", "clock.txt", "settings.txt", "settings.json", "probe.txt")
PACK_MIIS, MII_TYPES = "miis", (".ltd", ".ltdmii")     # Mii files a code mod reads
PACK_LIMITS = (4000, 64 << 20, 256 << 20)         # files, one file, all files (uncompressed)


STEPS_FILE = ".ltdkit-steps.json"                 # in the mod folder: the copies made in it so far, as recipe steps


def step_id(step):
    """Which copy a step makes: running a command again for the same one replaces its step."""
    return step["do"], str(step.get("as") or step.get("key") or step.get(RECIPE_STEPS[step["do"]][1])), str(step.get("layout", ""))


def steps_made(src):
    f = Path(src) / STEPS_FILE
    try:
        return [s for s in json.loads(f.read_text(encoding="utf-8")) if s.get("do") in RECIPE_STEPS] if f.is_file() else []
    except (ValueError, AttributeError):
        return []


def remember_step(parser, a):
    """After a command that puts a copy into a mod: note it, so that `pack` can put it into the recipe."""
    do = "%s %s" % (getattr(a, "area", ""), getattr(a, "cmd", ""))
    words, positional, folder = RECIPE_STEPS.get(do, (None, None, None))
    if COMPILING or not words or not getattr(a, "mod", None) or getattr(a, "show", False) or folder and do != "cloth sign" or not (Path(a.mod) / "mod.json").is_file():
        return
    while True:                                   # the parser of this very command
        deeper = next((x for x in parser._actions if isinstance(x, argparse._SubParsersAction)), None)
        if deeper is None:
            break
        parser = deeper.choices[getattr(a, deeper.dest)]
    step = {"do": do}
    for x in parser._actions:
        name = max(x.option_strings, key=len)[2:].replace("-", "_") if x.option_strings else x.dest
        v = getattr(a, x.dest, None)
        if name in ("help", "mod", "id", "name", "game_version", "romfs") or v is None or x.option_strings and v == x.default:
            continue
        step[name] = v
    if folder:
        try:
            step[folder] = Path(a.dir).resolve().relative_to(Path(a.mod).resolve()).as_posix()
        except ValueError:
            print("To share this mod, move %s into %s and run the command again: a package can only hold what is in the mod's folder." % (a.dir, a.mod))
            return
    steps = steps_made(a.mod)
    same = [i for i, s in enumerate(steps) if step_id(s) == step_id(step)]
    if same:
        steps[same[0]] = step
    else:
        steps.append(step)
    (Path(a.mod) / STEPS_FILE).write_text(json.dumps(steps, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def default_recipe(src):
    made = steps_made(src)
    last = [s for s in made if s["do"] == "place walls"]           # (they fit the model, so that has to be there first)
    steps = [s for s in made if s not in last]
    text = src / "text"
    if text.is_dir():
        for lang in sorted(p.name for p in text.iterdir() if p.is_dir() and p.name in LANGS):
            steps.append({"do": "text build", "dir": "text/" + lang, "lang": lang})
    for do, folder in (("data build", "data"), ("tex build", "tex"), ("model build", "model"), ("sound build", "sound"), ("font build", "font"), ("move build", "moves"), ("ai build", "ai"), ("dream build", "dreams"), ("files", "files")):
        if (src / folder).is_dir():
            steps.append({"do": do, "dir": folder})
    steps += last
    if (src / "code" / "src").is_dir() or (src / "plugin.dll").is_file():
        steps.append({"do": "code build"})
    return {"steps": steps}


def newer_sdk(recipe):
    """What to add to an error: the package was made with a newer LTDSDK than this one."""
    number = lambda v: [int(x) for x in re.findall(r"\d+", str(v))[:3]]
    made = recipe.get("sdk", "")
    return "\nThis mod was made with LTDSDK %s and this is %s: update LTDLauncher or its sdk-tools folder." % (made, VERSION) if number(made) > number(VERSION) else ""


def read_recipe(src):
    f = Path(src) / "recipe.json"
    recipe = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else default_recipe(Path(src))
    steps = recipe.get("steps") if isinstance(recipe, dict) else None
    if not isinstance(steps, list) or not steps:
        raise SystemExit("recipe.json: {\"steps\": [{\"do\": \"data build\", \"dir\": \"data\"}, ...]} (steps: %s)" % ", ".join(RECIPE_STEPS))
    for i, s in enumerate(steps):
        if not isinstance(s, dict) or s.get("do") not in RECIPE_STEPS:
            raise SystemExit("recipe.json step %d: \"do\" is one of: %s%s" % (i + 1, ", ".join(RECIPE_STEPS), newer_sdk(recipe)))
        d = s.get("dir")
        if d is not None and (not isinstance(d, str) or Path(d).is_absolute() or ".." in Path(d).parts or ":" in d):
            raise SystemExit("recipe.json step %d: \"dir\" must be a folder inside the mod (got %r)." % (i + 1, d))
    return {"steps": steps, "sdk": str(recipe.get("sdk", ""))}


def step_argv(step, folder, out):
    """The ltdkit arguments of one recipe step; folders are resolved inside the (unpacked) package folder."""
    words, positional, _ = RECIPE_STEPS[step["do"]]
    argv = list(words)
    if positional:
        v = step.get(positional)
        if not isinstance(v, str) or not v:
            raise SystemExit("recipe step %r needs \"%s\"." % (step["do"], positional))
        argv.append(str(Path(folder) / v) if positional == "dir" else v)
    for k, v in step.items():
        if k in ("do", positional, "note"):
            continue
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", k) or k in ("mod", "romfs", "out", "profile"):
            raise SystemExit("recipe step %r: option %r is not allowed." % (step["do"], k))
        flag = "--" + k.replace("_", "-")
        together = isinstance(v, list) and v and (k == "loop" or all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v))     # [0, 90]: one option with two numbers
        for item in (v if isinstance(v, list) and not together else [v]):
            if item is True:
                argv.append(flag)
            elif isinstance(item, list):
                argv += [flag] + [str(x) for x in item]
            elif item not in (False, None):
                argv += [flag + "=" + item] if isinstance(item, str) and item.startswith("-") else [flag, str(item)]
    return argv + ["--mod", str(out)]


def minimal_patch(base, new):
    """What new changes in base, as a patch merge() lays back over base."""
    if isinstance(base, dict) and isinstance(new, dict) and type(base) is type(new):
        out = byml.HashDict({}, base.width) if isinstance(base, byml.HashDict) else {}
        for k, v in new.items():
            if k not in base:
                out[k] = v
            elif v != base[k]:
                out[k] = minimal_patch(base[k], v)
        for k in base:
            if k not in new:
                out[k] = bymljson.REMOVE
        return out
    return new


def rows_patch(rel, base_rows, new_rows, key="__RowId"):
    base_at = {r[key]: r for r in base_rows}
    new_ids = {r[key] for r in new_rows}
    spec = {"table": rel}
    change = {r[key]: minimal_patch(base_at[r[key]], r) for r in new_rows if r[key] in base_at and r != base_at[r[key]]}
    add = []
    for r in new_rows:
        if r[key] in base_at:
            continue
        like = max(base_rows, key=lambda b: sum(1 for k, v in r.items() if k != key and b.get(k) == v))
        patch = minimal_patch(like, r)
        patch[key] = r[key]
        add.append({"copy": like[key], "set": patch})
    remove = [i for i in base_at if i not in new_ids]
    if change:
        spec["change"] = change
    if add:
        spec["add"] = add
    if remove:
        spec["remove"] = remove
    return spec


def pack_text(romfs, lang, folder):
    """{relative path: reduced text}: only the labels whose text differs from the game's (and new labels)."""
    if lang == "all":
        out, kept, dropped = {}, 0, 0
        for one in [x for x in LANGS if (Path(folder) / x).is_dir()]:         # translations
            got = pack_text(romfs, one, Path(folder) / one)
            out.update({one + "/" + k: v for k, v in got[0].items()}); kept += got[1]; dropped += got[2]
        # the lines for all others: never one that is the game's own in any language
        game = {x: load_archive(romfs, x) for x in LANGS}
        names, known = tag_names(game["USen"]), set(game["USen"].names())
        for path in text_files(folder, "all")[1]:
            name = path.relative_to(folder).as_posix()[:-len(".txt")]
            if name not in known:
                raise SystemExit("%s: the game has no message file %s." % (path, name))
            own = {}
            for x in LANGS:
                if name in game[x].names():
                    m = msbt.Msbt.parse(game[x].get(name), names)
                    for i, label in m.labels.items():
                        own.setdefault(label, set()).add(m.texts[i])
            lines = ["# LTDSDK text | all | %s | only the lines this mod changes\n" % name]
            for label, text in from_text(path.read_text(encoding="utf-8")):
                if text in own.get(label, ()):
                    dropped += 1
                    continue
                kept += 1
                lines += ["@ %s\n" % label, "".join(("\\" + ln if ln.startswith(("@", "\\", "#")) else ln) + "\n" for ln in text.split("\n"))]
            if len(lines) > 1:
                out[path.relative_to(folder).as_posix()] = "".join(lines)
        return out, kept, dropped
    s = load_archive(romfs, lang)
    names = tag_names(s)
    known = set(s.names())
    out, kept, dropped = {}, 0, 0
    for path in sorted(Path(folder).rglob("*.msbt.txt")):
        name = path.relative_to(folder).as_posix()[:-len(".txt")]
        if name not in known:
            raise SystemExit("%s: the game has no message file %s in %s." % (path, name, lang))
        m = msbt.Msbt.parse(s.get(name), names)
        lines = ["# LTDSDK text | %s | %s | only the lines this mod changes\n" % (lang, name)]
        for label, text in from_text(path.read_text(encoding="utf-8")):
            try:
                same = m.texts[m.index_of(label)] == text
            except KeyError:
                same = False
            if same:
                dropped += 1
                continue
            kept += 1
            lines.append("@ %s\n" % label)
            lines.append("".join(("\\" + ln if ln.startswith(("@", "\\", "#")) else ln) + "\n" for ln in text.split("\n")))
        if len(lines) > 1:
            out[path.relative_to(folder).as_posix()] = "".join(lines)
    return out, kept, dropped


def pack_data(romfs, folder):
    """{relative path: patch text}: each edited file reduced to what it changes; a table becomes a row patch."""
    out = {}
    for path in sorted(Path(folder).rglob("*.json")):
        relpath = path.relative_to(folder).as_posix()
        if path.name.endswith(ROWS_SUFFIX):
            out[relpath] = path.read_text(encoding="utf-8")       # already only the mod's rows
            continue
        rel = relpath[:-len(".json")]
        stock = Path(romfs) / rel
        if not rel.endswith(BYML_SUFFIXES) or not stock.is_file():
            raise SystemExit("%s: the game has no BYML file %s." % (path, rel))
        base = byml.Document.parse(zs.read(stock)).root
        full = bymljson.merge(base, bymljson.loads(path.read_text(encoding="utf-8")))
        if full == base:
            continue
        if isinstance(base, list) and isinstance(full, list) and base and all(isinstance(r, dict) and "__RowId" in r for r in base + full):
            spec = rows_patch(rel, base, full)
            name = relpath[:-len(".json")].rsplit("/", 1)[-1].split(".", 1)[0] + ROWS_SUFFIX
            out[(relpath.rsplit("/", 1)[0] + "/" if "/" in relpath else "") + name] = bymljson.dumps(spec) + "\n"
        else:
            out[relpath] = bymljson.dumps(minimal_patch(base, full)) + "\n"
    return out


def pack_tex(romfs, src, folder):
    """The PNGs that differ from the texture they replace (the game's, or the copy the mod's place look made)."""
    from PIL import Image
    keep = []
    for png in sorted(Path(folder).rglob("*.png")):
        parts = png.relative_to(folder).parts
        cut = next((i for i in range(1, len(parts)) if (Path(romfs) / Path(*parts[:i])).is_file() or (Path(src) / "romfs" / Path(*parts[:i])).is_file()), None)
        same = False
        rel = "/".join(parts[:cut]) if cut is not None else None
        if rel is not None and not (Path(romfs) / rel).is_file():
            rel = recorded_copies(src).get(rel)              # a copy place look / cloth clone made: compared with what it copies
        if rel is not None and (Path(romfs) / rel).is_file():
            try:
                containers, _ = open_textures(romfs, rel)
                b = dict(containers)["/".join(parts[cut:-1])]
                like = recorded_copies(src).get("%s#%s" % (rel, png.stem))      # a texture part clone added to a shared file
                t = b.get(like.split("#", 1)[1]) if like else b.textures[0] if rel != "/".join(parts[:cut]) and len(b.textures) == 1 else b.get(png.stem)
                same = Image.open(png).convert("RGBA").tobytes() == t.image().tobytes()
            except (KeyError, ValueError, OSError):
                same = False
        if not same:
            keep.append(png)
    return keep


def mod_miis(folder):
    miis = Path(folder) / PACK_MIIS
    return [p for p in sorted(miis.iterdir()) if p.is_file() and p.suffix.lower() in MII_TYPES] if miis.is_dir() else []


def copies_of(romfs, src, recipe, into):
    """A mod folder with sources only: runs the recipe's steps that copy things of the game (place clone, place look, tex clone, ...) into
    a folder of its own, so that pictures and models for those copies can be compared with what they are copies of."""
    import contextlib
    import io
    shutil.copyfile(src / "mod.json", into / "mod.json")
    for step in recipe["steps"]:
        if step["do"] not in ("code build", "place play", "place walls") and "dir" not in step:
            with contextlib.redirect_stdout(io.StringIO()):
                main(["--romfs", str(romfs)] + step_argv(step, src, into))
    return into


STARTER = '''import sys
sys.path.insert(0, %(tools)s)          # where LTDSDK is on this PC
from ltdsdk import Mod

mod = Mod(%(name)s, author="", description="")

# Change what you like, then run this file.
mod.text("Hold to grab", "Yoink!")
mod.when("marry", say="{mii} and {other} are married!")

mod.install()                          # makes the .ltdlmod and puts it into LTDLauncher. Only the file: mod.save()
'''


def cmd_start(a):
    short = re.sub(r"[^A-Za-z0-9_-]+", "-", a.name).strip("-") or "my-mod"
    folder = Path(a.into) / short
    f = folder / (short + ".py")
    if f.exists():
        raise SystemExit("%s already exists." % f)
    (folder / ".vscode").mkdir(parents=True, exist_ok=True)
    f.write_text(STARTER % {"tools": json.dumps(str(HERE), ensure_ascii=False), "name": json.dumps(a.name, ensure_ascii=False)}, encoding="utf-8")
    (folder / ".vscode" / "settings.json").write_text(json.dumps({"python.analysis.extraPaths": [str(HERE)]}, indent=2) + "\n", encoding="utf-8")
    print("Wrote %s. Open it in your editor and run it." % f)
    return 0


def cmd_pack(a):
    recipe = read_recipe(Path(a.source)) if (Path(a.source) / "mod.json").is_file() else {"steps": []}
    does = [s["do"] for s in recipe["steps"]]
    if (Path(a.source) / "romfs").is_dir() or not {"tex build", "model build"} & set(does) or all("dir" in s or s["do"] in ("code build", "place play", "place walls") for s in recipe["steps"]):
        return pack_mod(a, Path(a.source))
    with tempfile.TemporaryDirectory(prefix="ltdpack-") as tmp:
        return pack_mod(a, copies_of(find_romfs(a.romfs), Path(a.source), recipe, Path(tmp)))


def pack_mod(a, base):
    """base: where the copies of the game's things are (the mod itself when it was built there)."""
    import hashlib
    import zipfile
    romfs = find_romfs(a.romfs)
    src = Path(a.source)
    m = read_manifest(src)
    if m is None:
        raise SystemExit("%s has no mod.json." % src)
    for k in ("id", "name", "version", "gameVersion"):
        if not isinstance(m.get(k), str) or not m[k]:
            raise SystemExit("mod.json needs \"%s\"." % k)
    if not MOD_ID.fullmatch(m["id"]):
        raise SystemExit("mod.json \"id\": letters, digits, _ . - (up to 64).")
    recipe = read_recipe(src)
    made = [step_id(s) for s in recipe["steps"]]
    recipe["steps"], files = pack_cutouts(romfs, src, recipe["steps"])      # files: package path -> bytes
    hidden = set(files)
    report = ["cutouts: %d" % len(files)] if files else []
    for step in recipe["steps"]:
        do, d = step["do"], step.get("dir")
        if do == "code build":
            srcs = [p for p in sorted((src / "code" / "src").rglob("*")) if p.is_file() and p.suffix.lower() in CODE_TYPES] if (src / "code" / "src").is_dir() else []
            for p in srcs:
                files["code/src/" + p.relative_to(src / "code" / "src").as_posix()] = p.read_bytes()
            if not srcs or a.with_dll:
                if not (src / "plugin.dll").is_file():
                    raise SystemExit("code build: no code/src sources and no plugin.dll in %s." % src)
                files["plugin.dll"] = (src / "plugin.dll").read_bytes()
            report.append("code: %d source file(s)%s" % (len(srcs), " + plugin.dll" if "plugin.dll" in files else ""))
            continue
        if d is None:
            continue
        if do == "data build" and any(k.startswith(d + "/") for k in hidden):
            continue
        folder = src / d
        if not folder.is_dir():
            raise SystemExit("recipe step %r: no folder %s." % (do, folder))
        if do == "text build":
            reduced, kept, dropped = pack_text(romfs, step.get("lang", "USen"), folder)
            for rel, text in reduced.items():
                files[d + "/" + rel] = text.encode("utf-8")
            report.append("text %s: %d changed line(s) kept, %d unchanged left out" % (step.get("lang", "USen"), kept, dropped))
        elif do == "data build":
            for rel, text in pack_data(romfs, folder).items():
                files[d + "/" + rel] = text.encode("utf-8")
            report.append("data: %d patch file(s)" % sum(1 for k in files if k.startswith(d + "/")))
        elif do == "tex build":
            keep = pack_tex(romfs, base, folder)
            for p in keep:
                files[d + "/" + p.relative_to(folder).as_posix()] = p.read_bytes()
            report.append("textures: %d changed PNG(s)" % len(keep))
        elif do == "model build":
            for rel, _, model, meshes, p in changed_shapes(romfs, base, folder, recorded_copies(base)):
                if meshes:
                    files[d + "/" + p.relative_to(folder).as_posix()] = bfres.to_obj(meshes).encode("utf-8")
            for rel, model, c, p in changed_rigs(romfs, base, folder, recorded_copies(base)):
                if c.any():
                    files[d + "/" + p.relative_to(folder).as_posix()] = c.trimmed("LTDSDK")
            report.append("models: %d with changes" % sum(1 for k in files if k.startswith(d + "/")))
        elif do == "cloth sign":
            for p in sorted(folder.glob("*.png")):
                files[d + "/" + p.name] = p.read_bytes()
            report.append("sign: " + d)
        elif do == "font build":
            game = sarc.Sarc.parse(zs.read(next((Path(romfs) / "Font").glob("Font.*.bfarc.zs"))))
            own = {bfont.decode(game.get(n)).rstrip(b"\0") for n in game.names() if n.startswith("scft/")}
            for p in sorted(folder.rglob("*")):
                if p.suffix.lower() in PACK_TYPES[do]:
                    if p.read_bytes().rstrip(b"\0") in own:
                        raise SystemExit("%s is the game's own font: a .ltdlmod never carries the game's files." % p)
                    files[d + "/" + p.relative_to(folder).as_posix()] = p.read_bytes()
            report.append("fonts: %d" % sum(1 for k in files if k.startswith(d + "/")))
        elif do == "sound build":
            archives, left = {}, 0
            for p, rel in sound_files(folder):
                stock = game_sound(romfs, rel, archives)
                if stock is None:
                    raise SystemExit("%s: the game has no %s." % (p, rel))
                b = bwav.Bwav.parse(stock)
                if [list(c) for c in read_sound(p, b)[0]] == [list(c) for c in b.decode()]:
                    left += 1                                  # exported and not changed: the game's own sound
                    continue
                files[d + "/" + rel + p.suffix] = p.read_bytes()
            report.append("sounds: %d file(s)%s" % (sum(1 for k in files if k.startswith(d + "/")), ", %d unchanged left out" % left if left else ""))
        elif do == "ai build":
            for p, _ in tree_specs(folder):
                files[d + "/" + p.relative_to(folder).as_posix()] = p.read_bytes()
            report.append("AI trees: %d" % sum(1 for k in files if k.startswith(d + "/")))
        elif do == "move build":
            report.append("moves: %d" % len(move_specs(folder)[0]))
            for p in sorted(folder.rglob("*.json")):
                files[d + "/" + p.relative_to(folder).as_posix()] = p.read_bytes()
        elif do == "dream build":
            for p, _ in dream_specs(folder):
                files[d + "/" + p.relative_to(folder).as_posix()] = p.read_bytes()
            report.append("dreams: %d" % sum(1 for k in files if k.startswith(d + "/")))
        elif do == "files":
            n = 0
            for p in sorted(folder.rglob("*")):
                if not p.is_file():
                    continue
                rel = p.relative_to(folder).as_posix()
                game = Path(romfs) / rel
                if game.is_file() and game.stat().st_size == p.stat().st_size and game.read_bytes() == p.read_bytes():
                    raise SystemExit("files/%s is the game's own file: a .ltdlmod never carries the game's files." % rel)
                files[d + "/" + rel] = p.read_bytes()
                n += 1
            report.append("files: %d of the mod's own" % n)
    used = {str(s.get("dir", "")).replace("\\", "/").split("/")[0] for s in recipe["steps"]} | {"code" for s in recipe["steps"] if s["do"] == "code build"}
    left = [x for x in sorted({s["dir"].split("/")[0] for s in default_recipe(src)["steps"] if "dir" in s} | ({"code"} if (src / "code" / "src").is_dir() else set())) if x not in used]
    has = set(made)
    left += ["%s %s" % step_id(s)[:2] for s in steps_made(src) if step_id(s) not in has]
    if left:
        report.append("NOT in the package, because recipe.json has no step for it: " + ", ".join(left))
    if (src / COPIES_FILE).is_file() and not any(s["do"].endswith(("clone", "sign")) for s in recipe["steps"]):
        report.append("NOT in the package: the copies in this mod (places, clothes, goods ...). They were made with an older LTDSDK: run those commands again, "
                      "or list them in recipe.json")
    own = mod_settings(src)
    if own:
        report.append("settings: %d, shown behind the gear on the mod's card" % len(own))
    for extra in PACK_EXTRA:
        if (src / extra).is_file():
            files[extra] = (src / extra).read_bytes()
    for p in mod_miis(src):
        try:
            miifile.Mii.read(p)
        except (ValueError, OSError) as e:
            raise SystemExit("%s/%s: %s" % (PACK_MIIS, p.name, e))
        files["%s/%s" % (PACK_MIIS, p.name)] = p.read_bytes()
    manifest = dict(m)
    for k in ("compiledFrom", "kind", "entryPoint"):
        manifest.pop(k, None)
    manifest["ltdlmod"] = LTDLMOD_FORMAT
    recipe["sdk"] = VERSION
    needs = needs_newer(recipe, files)
    if needs:
        manifest["description"] = (str(manifest.get("description", "")).strip() + " " + NEEDS % needs).strip()
        report.append("needs LTDSDK %s or newer on the player's PC, too (its description says so)" % needs)
    files["mod.json"] = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    files["recipe.json"] = (json.dumps(recipe, indent=2) + "\n").encode("utf-8")
    if len(files) > PACK_LIMITS[0] or sum(len(b) for b in files.values()) > PACK_LIMITS[2] or any(len(b) > PACK_LIMITS[1] for b in files.values()):
        raise SystemExit("The mod is too big for one .ltdlmod (%d files, at most %d MB in all)." % (len(files), PACK_LIMITS[2] >> 20))
    out = Path(a.out) if a.out else src.parent / ("%s-%s.ltdlmod" % (m["id"], m["version"]))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, files[name])
    for line in report:
        print("  " + line)
    print("Packed %s: %d file(s), %d KB, sha256 %s" % (out, len(files), (out.stat().st_size + 1023) // 1024, hashlib.sha256(out.read_bytes()).hexdigest()[:16]))
    print("It holds only the mod's own changes. Players install it in LTDLauncher (Mods > Install mod file), which builds it on their PC.")
    return 0


def mod_settings(mod):
    """The settings a mod offers in the launcher (settings.json), checked; [] without that file."""
    f = Path(mod) / modsettings.FILE
    if not f.is_file():
        return []
    if f.stat().st_size > modsettings.LIMIT:
        raise SystemExit("%s is too large." % f)
    try:
        text = f.read_text(encoding="utf-8-sig")
        if not modsettings.is_ours(text):                      # (a code mod may already have had a settings.json of its own kind)
            print('  note: %s has no "settings" list, so the launcher shows no gear for this mod.' % modsettings.FILE)
            return []
        return modsettings.parse(text)
    except ValueError as e:                                    # (a text that is not UTF-8 is one, too)
        raise SystemExit(str(e))


def unpack_ltdlmod(path, into):
    """Safe unzip: no absolute paths, no '..', limited count and sizes."""
    import zipfile
    with zipfile.ZipFile(path) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > PACK_LIMITS[0] or sum(i.file_size for i in infos) > PACK_LIMITS[2]:
            raise SystemExit("%s is too big to be a mod." % path)
        for i in infos:
            parts = Path(i.filename.replace("\\", "/")).parts
            if not parts or i.filename.startswith(("/", "\\")) or ".." in parts or any(":" in p for p in parts) or i.file_size > PACK_LIMITS[1]:
                raise SystemExit("%s: unsafe entry %r." % (path, i.filename))
            target = Path(into).joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as f:
                target.write_bytes(f.read())


def cmd_compile(a):
    global COMPILING
    COMPILING = True
    try:
        return compile_package(a)
    finally:
        COMPILING = False


def compile_package(a):
    import hashlib
    pkg = Path(a.file)
    digest = hashlib.sha256(pkg.read_bytes()).hexdigest()
    work = Path(tempfile.mkdtemp(prefix="ltdlmod-"))
    try:
        unpack_ltdlmod(pkg, work / "src")
        src = work / "src"
        m = read_manifest(src)
        if m is None or m.get("ltdlmod") != LTDLMOD_FORMAT or not MOD_ID.fullmatch(str(m.get("id", ""))):
            raise SystemExit("%s is not a .ltdlmod this LTDSDK understands (format %d)." % (pkg, LTDLMOD_FORMAT))
        recipe = read_recipe(src)
        into = Path(a.into)
        final = into / m["id"]
        if final.exists():
            old = read_manifest(final) or {}
            if not old.get("compiledFrom") and not a.force:
                raise SystemExit("%s exists and was not made from a .ltdlmod: move it away first (or --force)." % final)
        out = work / "out"
        out.mkdir()
        built = dict(m)
        built.pop("ltdlmod", None)
        if isinstance(built.get("description"), str):           # (said before installing, not in the list of mods)
            built["description"] = re.sub(r"\s*" + re.escape(NEEDS).replace("%s", r"[\d.]+") + r"\Z", "", built["description"])
        built.update({"kind": "romfs", "entryPoint": "romfs", "compiledFrom": {"file": pkg.name, "sha256": digest}})
        write_manifest(out, built)
        zs.hold()
        for n, step in enumerate(recipe["steps"], 1):
            print("[%d/%d] %s" % (n, len(recipe["steps"]), step["do"]), flush=True)
            if step["do"] == "code build":
                if (src / "code" / "src").is_dir():
                    shutil.copytree(src / "code" / "src", out / "code" / "src", dirs_exist_ok=True)      # (an accent's quirk has put its own code there already)
                    rc = main(["code", "build", str(out)])
                elif (src / PLUGIN).is_file():
                    shutil.copyfile(src / PLUGIN, out / PLUGIN)
                    rc = 0
                elif (src / "plugin.dll").is_file():
                    raise SystemExit("This mod only holds a Windows plugin.dll and no source code, so it cannot run on Linux. Ask its author to pack it with the source (ltdkit pack does).")
                else:
                    raise SystemExit("code build: the package has no code.")
            elif step["do"] == "files":
                folder = src / step["dir"]
                for p in sorted(folder.rglob("*")):
                    if p.is_file():
                        t = out / "romfs" / p.relative_to(folder)
                        t.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(p, t)
                rc = 0
            else:
                argv = step_argv(step, src, out)
                if a.romfs:
                    argv = ["--romfs", a.romfs] + argv
                try:
                    rc = main(argv)
                except SystemExit as e:                          # (an option this LTDSDK does not know ends here, too)
                    if newer_sdk(recipe):
                        raise SystemExit("%s%s" % (e.code if isinstance(e.code, str) else "The step \"%s\" did not work." % step["do"], newer_sdk(recipe)))
                    raise
            if rc not in (0, None):
                print("  (this step changed nothing)")
        if (out / "romfs").is_dir():
            print_sizes(out, find_romfs(a.romfs))
        zs.release()
        romfs_dir, dll = (out / "romfs").is_dir(), (out / PLUGIN).is_file()
        built = read_manifest(out)
        built["kind"] = "mixed" if romfs_dir and dll else "native" if dll else "romfs"
        built["entryPoint"] = "plugin.dll" if dll else "romfs"
        if not romfs_dir and not dll:
            raise SystemExit("The recipe built nothing.")
        write_manifest(out, built)
        for extra in PACK_EXTRA:
            if (src / extra).is_file() and not (out / extra).exists():
                shutil.copyfile(src / extra, out / extra)
        for p in mod_miis(src):
            (out / PACK_MIIS).mkdir(exist_ok=True)
            shutil.copyfile(p, out / PACK_MIIS / p.name)
        shutil.rmtree(out / "code" / "obj", ignore_errors=True)
        into.mkdir(parents=True, exist_ok=True)
        if final.exists():
            shutil.rmtree(final)
        shutil.move(str(out), str(final))
        print("Built %s (%s%s) into %s." % (m["name"], built["kind"], ", runs code" if dll else "", final))
        return 0
    finally:
        zs.release(False)
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- merging mods that change the same game file
# LTDLauncher stages the chosen mods side by side (<stage>\<id>\romfs\...). Where two mods hold the same file, merge-stage
# combines them against the game's own copy: tables row by row and field by field, other BYML key by key, message
# archives label by label, packs member by member. It refuses only a real clash: two mods setting the same field / label /
# member to different values. The merged file goes to the first mod (in the stage's order), the others' copies are removed,
# and every mod's size table gets the merged file's entry.
class MergeClash(Exception):
    pass


def merge_lists(base, lists):
    """Several mods' versions of a list, when each only added to its end: the base with all additions; else None."""
    if not all(isinstance(x, list) and x[:len(base)] == base for x in lists):
        return None
    out = list(base)
    for x in lists:
        out += [v for v in x[len(base):] if v not in out]
    return out


def merge_textures(base_raw, raws, names, rel):
    """Several mods' versions of one texture file: every changed or added texture; a texture two mods paint differently is a clash."""
    base = bntx.Bntx.parse(base_raw)
    old = {x.name: x for x in base.textures}
    owners = {}
    for raw, name in zip(raws, names):
        for x in bntx.Bntx.parse(raw).textures:
            was = old.get(x.name)
            if was is not None and (was.width, was.height, was.gfx, was.blob) == (x.width, x.height, x.gfx, x.blob):
                continue
            if x.name in owners:
                if owners[x.name][0].blob != x.blob:
                    raise MergeClash("%s, picture %s: changed by %s and %s" % (rel, x.name, owners[x.name][1], name))
                continue
            owners[x.name] = (x, name)
    for x, name in owners.values():
        if x.name not in old:
            base.adopt(x)
        else:
            old[x.name].take(x)                                # its size and format, too
    return base.build()


def check_parts(rows, base):
    """Two mods' Mii parts with the same number: a Mii could not tell them apart. (Some of the game's hidden parts share -1.)"""
    seen, game = {}, {r["__RowId"] for r in base}
    for r in rows:
        if r["PartsIndex"] < 0 or r["__RowId"] in game:
            continue
        other = seen.setdefault((r["Category"], r["PartsIndex"]), r["FileName"])
        if other != r["FileName"]:
            raise MergeClash("the Mii parts %s and %s have the same number (%s %d); build one of them again with ltdkit part clone --index <another number>"
                             % (other, r["FileName"], r["Category"], r["PartsIndex"]))


def _overlay(acc, patch, path, owner, owners):
    """Lay patch over acc (both from minimal_patch); a leaf two mods set to different values is a clash."""
    if isinstance(patch, dict) and isinstance(acc, dict) and type(patch) is type(acc):
        for k, v in patch.items():
            p = "%s.%s" % (path, k)
            if k in acc and acc[k] != v:
                if isinstance(v, dict) and isinstance(acc[k], dict):
                    _overlay(acc[k], v, p, owner, owners)
                    continue
                raise MergeClash("%s: %s sets %s, %s sets %s" % (p, owners.get(p, "a mod"), short(acc[k]), owner, short(v)))
            acc[k] = v
            owners[p] = owner
        return acc
    return patch


def merge_named_rows(base, roots, names):
    """The same for a table whose rows go by their Name (RSDB/UIScreen): every mod's new and changed rows."""
    rows, owners = {r["Name"]: r for r in base}, {}
    for root, name in zip(roots, names):
        here = {r["Name"]: r for r in root}
        for key in {**rows, **here}:
            new = here.get(key)
            if new == rows.get(key):
                continue
            if key in owners and owners[key][0] != new:
                raise MergeClash("row %s: changed by %s and %s" % (key, owners[key][1], name))
            owners[key] = (new, name)
    rows.update({key: new for key, (new, _) in owners.items()})
    return sorted((r for r in rows.values() if r is not None), key=lambda r: r["Name"])


def merge_byml_roots(base, roots, names):
    """Merged BYML root of several mods' versions of one file."""
    table = isinstance(base, list) and base and all(isinstance(r, dict) and "__RowId" in r for r in base)
    if table and all(isinstance(r, list) and all(isinstance(x, dict) and "__RowId" in x for x in r) for r in roots):
        rows = {r["__RowId"]: r for r in base}
        order = [r["__RowId"] for r in base]
        changes, added, removed, owners = {}, {}, set(), {}
        longer, touched = {}, {}                             # lists in a row (such as what Miis can do together): every mod's additions
        for root in roots:
            for r in root:
                old = rows.get(r["__RowId"])
                for k in (k for k, v in old.items() if isinstance(v, list) and r.get(k) != v) if old else ():
                    touched.setdefault((r["__RowId"], k), []).append(r.get(k))
        for (rid, k), lists in touched.items():
            if len(lists) > 1 and (both := merge_lists(rows[rid][k], lists)) is not None:
                longer.setdefault(rid, {})[k] = both
        for root, name in zip(roots, names):
            if longer:
                root = [{**r, **{k: rows[r["__RowId"]][k] for k in longer[r["__RowId"]]}} if r["__RowId"] in longer else r for r in root]
            spec = rows_patch("", base, root)
            for rid, patch in spec.get("change", {}).items():
                _overlay(changes.setdefault(rid, {}), patch, rid, name, owners)
            for add in spec.get("add", []):
                rid = add["set"]["__RowId"]
                new = next(r for r in root if r["__RowId"] == rid)
                if rid in added and added[rid][0] != new:
                    raise MergeClash("row %s: added differently by %s and %s" % (rid, added[rid][1], name))
                added[rid] = (new, name)
            removed.update(spec.get("remove", []))
        out = [bymljson.merge(rows[rid], changes[rid]) if rid in changes else rows[rid] for rid in order if rid not in removed]
        for i, r in enumerate(out):
            if r["__RowId"] in longer:
                out[i] = {**r, **longer[r["__RowId"]]}
        out += [new for new, _ in added.values()]
        out.sort(key=row_order)
        return out
    named = lambda root: isinstance(root, list) and root and all(isinstance(r, dict) and "Name" in r for r in root) and len({r["Name"] for r in root}) == len(root)
    if named(base) and all(named(r) for r in roots) and base == sorted(base, key=lambda r: r["Name"]):
        return merge_named_rows(base, roots, names)
    acc, owners = {}, {}
    if not isinstance(base, dict):
        firsts = [r for r in roots if r != base]
        if len({bymljson.dumps(r) for r in firsts}) > 1:
            raise MergeClash("the whole file differs in %s" % " and ".join(n for r, n in zip(roots, names) if r != base))
        return firsts[0] if firsts else base
    longer = {}
    for k, v in base.items():                                # lists such as Mii/PartsOrder's: every mod's additions
        lists = [r[k] for r in roots if isinstance(r, dict) and r.get(k) != v]
        if isinstance(v, list) and len(lists) > 1 and (both := merge_lists(v, lists)) is not None:
            longer[k] = both
    for root, name in zip(roots, names):
        _overlay(acc, minimal_patch(base, {k: base[k] if k in longer else v for k, v in root.items()} if longer else root), "$", name, owners)
    out = bymljson.merge(base, acc)
    out.update(longer)
    return out


def merge_msbt_files(base_raw, raws, names, tags):
    base = msbt.Msbt.parse(base_raw, tags)
    texts, owners = {}, {}
    for raw, name in zip(raws, names):
        m = msbt.Msbt.parse(raw, tags)
        for i, text in enumerate(m.texts):
            label = m.label_of(i)
            try:
                same = base.texts[base.index_of(label)] == text
            except KeyError:
                same = False
            if same:
                continue
            if label in texts and texts[label] != text:
                raise MergeClash("text %s: changed by %s and %s" % (label, owners[label], name))
            texts[label], owners[label] = text, name
    for label, text in texts.items():
        try:
            base.set_text(base.index_of(label), text)
        except KeyError:
            base.add(label, text)
    return base.build()


def merge_sounds(base_raw, raws, names, rel):
    """Several mods' versions of one sound archive: every changed sound; one that two mods replaced differently is a clash."""
    base, owners = bars.Bars.parse(base_raw), {}
    old = {s.name: base.wave(s.name) for s in base.sounds}
    for raw, name in zip(raws, names):
        b = bars.Bars.parse(raw)
        for s in b.sounds:
            wave = b.wave(s.name)
            if s.name not in old or (wave or b"").rstrip(b"\0") == (old[s.name] or b"").rstrip(b"\0"):
                continue
            if s.name in owners and owners[s.name][0].rstrip(b"\0") != wave.rstrip(b"\0"):
                raise MergeClash("%s, sound %s: changed by %s and %s" % (rel, s.name, owners[s.name][1], name))
            owners[s.name] = (wave, name)
    for sound, (wave, _) in owners.items():
        base.replace(sound, wave)
    return base.build()


def merge_talk(pack, walk, versions):
    """Several mods' versions of a walking tree when all they did was to hang talking quirks into it: the tree with all of them; else None."""
    tree = lambda name: pack.get("AI/%s.ainb" % name)
    plain = tree(walk)
    # (the modules' nodes have random ids, so not byte by byte: the same names in the same places, the talking ones in any order)
    def looks(data):
        names = [(n["name"], n["type"]) for n in ainbtree.AinbTree(data).nodes]
        return [talktree.PREFIX if n.startswith(talktree.PREFIX) else (n, kind) for n, kind in names], sorted(names)

    if all(looks(v) == looks(talktree.hang(tree, plain, talktree.talkers(v))) for v in versions):
        return talktree.hang(tree, plain, set().union(*(talktree.talkers(v) for v in versions)))


def merge_file(romfs, rel, blobs, names):
    """Merged bytes of one romfs file (blobs: each mod's file as stored, .zs compressed or not)."""
    stock_path = Path(romfs) / rel
    raw = [zs.decompress(b) if rel.endswith(".zs") else b for b in blobs]
    if len(set(raw)) == 1:
        return blobs[0]
    if not stock_path.is_file():
        raise MergeClash("%s is not a game file and differs between %s" % (rel, ", ".join(names)))
    base = zs.read(stock_path) if rel.endswith(".zs") else stock_path.read_bytes()
    changed = [(r, n) for r, n in zip(raw, names) if r != base]
    if len(changed) <= 1:
        return blobs[names.index(changed[0][1])] if changed else blobs[0]
    raw, names = [r for r, _ in changed], [n for _, n in changed]
    if base[:4] == b"SARC":
        s = sarc.Sarc.parse(base)
        tags = tag_names(s) if rel.startswith("Mals/") else None
        mods = [sarc.Sarc.parse(r) for r in raw]
        members = sorted(set(s.names()).union(*[set(m.names()) for m in mods]))
        for name in members:
            vers = [(m.get(name), n) for m, n in zip(mods, names) if name in m.names()]
            have = name in s.names()
            old = s.get(name) if have else None
            diff = [(v, n) for v, n in vers if v != old]
            if not diff:
                continue
            if len({v for v, _ in diff}) == 1:
                s.set(name, diff[0][0])
            elif name.endswith(".msbt") and have and tags is not None:
                s.set(name, merge_msbt_files(old, [v for v, _ in diff], [n for _, n in diff], tags))
            elif have and old[:2] in (b"BY", b"YB"):
                doc = byml.Document.parse(old)
                doc.root = merge_byml_roots(doc.root, [byml.Document.parse(v).root for v, _ in diff], [n for _, n in diff])
                s.set(name, doc.build())
            elif have and name[3:-5] in talktree.WALKS and (both := merge_talk(s, name[3:-5], [v for v, _ in diff])):
                s.set(name, both)
            else:
                raise MergeClash("%s :: %s: changed by %s" % (rel, name, " and ".join(n for _, n in diff)))
        out = s.build()
    elif base[:2] in (b"BY", b"YB"):
        doc = byml.Document.parse(base)
        roots = [byml.Document.parse(r).root for r in raw]
        doc.root = gamedata.merge_lists(doc.root, roots) if rel == SAVE_LAYOUT else merge_byml_roots(doc.root, roots, names)
        if rel == PARTS_TABLE:
            check_parts(doc.root, byml.Document.parse(base).root)
        out = doc.build()
    elif base[:4] == b"BNTX":
        out = merge_textures(base, raw, names, rel)
    elif base[:4] == b"BARS":
        out = merge_sounds(base, raw, names, rel)
    else:
        raise MergeClash("%s: changed by %s (this kind of file cannot be combined)" % (rel, " and ".join(names)))
    return zs.compress(out) if rel.endswith(".zs") else out


def cmd_merge_stage(a):
    romfs = Path(find_romfs(a.romfs))
    stage = Path(a.stage)
    mods = [d for d in sorted(stage.iterdir(), key=lambda d: d.name.lower()) if (d / "romfs").is_dir()]
    holders = {}
    for d in mods:
        for f in (d / "romfs").rglob("*"):
            if f.is_file():
                rel = f.relative_to(d / "romfs").as_posix()
                if rel != RESTBL_PATH:
                    holders.setdefault(rel, []).append(d)
    shared = {rel: ds for rel, ds in holders.items() if len(ds) > 1}
    if not shared:
        print("merge: nothing shared")
        return 0
    merged = []
    for rel, ds in sorted(shared.items()):
        names = [d.name for d in ds]
        try:
            data = merge_file(romfs, rel, [(d / "romfs" / rel).read_bytes() for d in ds], names)
        except MergeClash as e:
            raise SystemExit("These mods clash: %s. Untick one of %s." % (e, " / ".join(names)))
        if rel == FOOD_TABLE:                                 # each mod counted its foods from the same number
            doc = byml.Document.parse(zs.decompress(data))
            number_foods(doc.root, len(table_look(romfs / FOOD_TABLE).root))
            data = zs.compress(doc.build())
        (ds[0] / "romfs" / rel).write_bytes(data)
        for d in ds[1:]:
            (d / "romfs" / rel).unlink()
        merged.append((rel, data))
        print("merge: %s from %s" % (rel, ", ".join(names)))
    # size table: the merged files' entries (the game refuses a file bigger than its entry)
    tables = [d / "romfs" / RESTBL_PATH for d in mods if (d / "romfs" / RESTBL_PATH).is_file()]
    table = restbl.Restbl.parse(zs.read(tables[0] if tables else romfs / RESTBL_PATH))
    grew = False
    for t in tables[1:]:                     # every mod's entries, the largest (the launcher merged them already; ltdkit alone has not)
        other = restbl.Restbl.parse(zs.read(t))
        for c, size in other.crcs.items():
            if size > table.crcs.get(c, 0):
                table.crcs[c] = size
                grew = True
        for n, size in other.names.items():
            if size > table.names.get(n, 0):
                table.names[n] = size
                grew = True
    stock_table = restbl.Restbl.parse(zs.read(romfs / RESTBL_PATH))
    for rel, data in merged:
        stock = romfs / rel
        entry = stock_table.get(rel)
        if entry is None or not stock.is_file():
            continue
        size = len(zs.decompress(data)) if rel.endswith(".zs") else len(data)
        need = entry + max(0, size - len(zs.read(stock) if rel.endswith(".zs") else stock.read_bytes()))
        if need > (table.get(rel) or 0):
            table.set(rel, need)
            grew = True
    if grew or not tables:
        built = zs.store(table.build())
        for t in tables or [mods[0] / "romfs" / RESTBL_PATH]:
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_bytes(built)
    print("merge: %d file(s) combined" % len(merged))
    return 0


def main(argv=None):
    for s in (sys.stdout, sys.stderr):                        # a Mii's name in letters this console does not have is no reason to stop
        if hasattr(s, "reconfigure"):
            s.reconfigure(errors="replace")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version="LTDSDK " + VERSION)
    p.add_argument("--romfs", help="your dumped romfs folder (default: the project's native-test/build/state.json)")
    top = p.add_subparsers(dest="area", required=True)
    text = top.add_parser("text", help="text and dialogue (Mals message archives)").add_subparsers(dest="cmd", required=True)
    f = text.add_parser("find", help="find which message file and label hold a phrase")
    f.add_argument("phrase"); f.add_argument("--lang", default="USen"); f.add_argument("--limit", type=int, default=30)
    f.set_defaults(fn=cmd_find)
    tg = text.add_parser("tags", help="list every text tag by name")
    tg.add_argument("--lang", default="USen")
    tg.set_defaults(fn=cmd_tags)
    e = text.add_parser("export", help="export messages as editable .txt files")
    e.add_argument("--out", required=True); e.add_argument("--lang", default="USen")
    e.add_argument("--match", help="only message files whose path matches, e.g. 'ProgramMsg/DemoChat/*'")
    e.set_defaults(fn=cmd_export)
    b = text.add_parser("build", help="build a romfs text mod from edited .txt files")
    b.add_argument("dir"); b.add_argument("--mod", required=True); b.add_argument("--lang", default="USen", help="one of the game's languages, or all: the same lines in every language (DIR/<language> holds translations)")
    b.add_argument("--id"); b.add_argument("--name"); b.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    b.set_defaults(fn=cmd_build)

    data = top.add_parser("data", help="gameplay data (BYML parameter files)").add_subparsers(dest="cmd", required=True)
    dl = data.add_parser("list", help="the BYML files of the game, by folder")
    dl.add_argument("--match", help="romfs path pattern, e.g. 'Game/*'"); dl.set_defaults(fn=cmd_data_list)
    df = data.add_parser("find", help="BYML files containing a key or string")
    df.add_argument("text"); df.add_argument("--match"); df.add_argument("--limit", type=int, default=40)
    df.set_defaults(fn=cmd_data_find)
    de = data.add_parser("export", help="BYML files as editable .json")
    de.add_argument("pattern", help="romfs path or pattern, e.g. 'Game/MarketParam/*'"); de.add_argument("--out", required=True)
    de.add_argument("--max", type=int, default=200); de.set_defaults(fn=cmd_data_export)
    db = data.add_parser("build", help="build a romfs mod from edited .json files")
    db.add_argument("dir"); db.add_argument("--mod", required=True)
    db.add_argument("--id"); db.add_argument("--name"); db.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    db.set_defaults(fn=cmd_data_build)

    lay = top.add_parser("layout", help="the game's menus: their pieces, and copies of them (one more button, text or picture)").add_subparsers(dest="cmd", required=True)
    las = lay.add_parser("show", help="the pieces of a menu")
    las.add_argument("name", help="a file of Layout/, e.g. MiiEditor_Global"); las.add_argument("--mod", help="as this mod has it"); las.set_defaults(fn=cmd_layout_show)
    lac = lay.add_parser("clone", help="copy a piece under a new name, right after the original")
    lac.add_argument("pane", help="the piece to copy, e.g. L_BtnGlobal_02"); lac.add_argument("--layout", required=True); lac.add_argument("--as", dest="key", required=True)
    lac.add_argument("--move", nargs=2, type=float, metavar=("X", "Y"), help="how far from the original (the screen is 1920 x 1080; y goes up)")
    lac.add_argument("--hidden", action="store_true", help="not shown until a code mod shows it"); lac.add_argument("--mod", required=True)
    lac.add_argument("--code-text", action="store_true", help="a code mod fills in its text (else it shows the original's, or none)")
    lac.add_argument("--text", help="words of its own, for a text or a button; \"\" = no text")
    lac.add_argument("--id"); lac.add_argument("--name"); lac.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"]); lac.set_defaults(fn=cmd_layout_clone)

    pag = top.add_parser("page", help="a menu page of your own: tabs, switches, drop-downs, text boxes, buttons").add_subparsers(dest="cmd", required=True)
    paa = pag.add_parser("add", help="adds an empty page to the game; your code fills it (ltdpage.h)")
    paa.add_argument("page", help="its name, e.g. WeatherPage"); paa.add_argument("--mod", required=True)
    paa.add_argument("--id"); paa.add_argument("--name"); paa.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"]); paa.set_defaults(fn=cmd_page_add)

    tex = top.add_parser("tex", help="textures (BNTX in Tex/ and the layout archives)").add_subparsers(dest="cmd", required=True)
    tf = tex.add_parser("find", help="texture files and layout textures whose name contains a text")
    tf.add_argument("text"); tf.add_argument("--limit", type=int, default=40); tf.set_defaults(fn=cmd_tex_find)
    ti = tex.add_parser("info", help="the textures in some files: size, format, mips")
    ti.add_argument("pattern"); ti.set_defaults(fn=cmd_tex_info)
    te = tex.add_parser("export", help="textures as PNG (as the game samples them)")
    te.add_argument("pattern", help="romfs path or pattern, e.g. 'Layout/Balloon_Icon_00*'"); te.add_argument("--out", required=True)
    te.add_argument("--max", type=int, default=100)
    te.add_argument("--name", help="only the textures with this name or pattern, e.g. 'Title_WW_*'")
    te.add_argument("--mod", help="also (and first) the texture files of this mod, e.g. the copies ltdkit place look made")
    te.set_defaults(fn=cmd_tex_export)
    tb = tex.add_parser("build", help="build a romfs mod from edited PNGs")
    tb.add_argument("dir"); tb.add_argument("--mod", required=True)
    tb.add_argument("--id"); tb.add_argument("--name"); tb.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    tb.add_argument("--resize", action="store_true", help="take the size of your PNGs for the game's own textures, too (copies always do)")
    tb.add_argument("--format", help="another format for these textures, e.g. ASTC_4x4 (sharper), RGBA8, BC3")
    tb.set_defaults(fn=cmd_tex_build)
    tc = tex.add_parser("clone", help="copy a one-texture file (an icon) under a new name, to paint")
    tc.add_argument("source", help="e.g. Icon/Treasure_9VDryBattery.bntx.zs"); tc.add_argument("--as", dest="new_key", required=True, help="the new name, not longer than the original's")
    tc.add_argument("--mod", required=True)
    tc.add_argument("--id"); tc.add_argument("--name"); tc.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    tc.set_defaults(fn=cmd_tex_clone)

    mi = top.add_parser("mii", help="the Miis of a save (Mii.sav): list, export, import, duplicate").add_subparsers(dest="cmd", required=True)
    for name, fn, hlp in (("list", cmd_mii_list, "the Miis of a save"), ("export", cmd_mii_export, "one Mii as a .ltdmii file (or .ltd, ShareMii's kind)"),
                          ("import", cmd_mii_import, "a .ltdmii file into a free slot"), ("duplicate", cmd_mii_duplicate, "copy a Mii into a free slot")):
        sp = mi.add_parser(name, help=hlp)
        sp.add_argument("--profile", required=True, help="the profile folder (holding save\\Mii.sav)")
        if name == "list": sp.add_argument("--json", action="store_true")
        if name in ("export", "duplicate"): sp.add_argument("slot", type=int)
        if name == "export": sp.add_argument("--out", required=True)
        if name == "import": sp.add_argument("file"); sp.add_argument("--slot", type=int)
        if name == "duplicate": sp.add_argument("--to", type=int)
        sp.set_defaults(fn=fn)
    mr = mi.add_parser("replace", help="put a Mii file (.ltdmii, or ShareMii's .ltd) over a resident: its home, friends and level stay")
    mr.add_argument("slot", type=int); mr.add_argument("file"); mr.add_argument("--profile", required=True); mr.set_defaults(fn=cmd_mii_replace)
    mf = mi.add_parser("info", help="what a Mii file holds"); mf.add_argument("file"); mf.add_argument("--json", action="store_true"); mf.set_defaults(fn=cmd_mii_info)
    md = mi.add_parser("details", help="a Mii's name, personality, voice, birthday, gender")
    md.add_argument("slot", type=int); md.add_argument("--profile", required=True); md.add_argument("--json", action="store_true"); md.set_defaults(fn=cmd_mii_details)
    mx = mi.add_parser("edit", help="change them: KEY=VALUE ... (mii details lists the keys; backs the save up first)")
    mx.add_argument("slot", type=int); mx.add_argument("change", nargs="+", metavar="KEY=VALUE"); mx.add_argument("--profile", required=True); mx.set_defaults(fn=cmd_mii_edit)

    sv = top.add_parser("save", help="an island's save: money, names, hemisphere, and any field by name").add_subparsers(dest="cmd", required=True)
    s1 = sv.add_parser("show", help="the values save set changes"); s1.add_argument("--profile", required=True); s1.add_argument("--json", action="store_true"); s1.set_defaults(fn=cmd_save_show)
    s2 = sv.add_parser("set", help="change them: KEY=VALUE ... (backs the save up first)")
    s2.add_argument("change", nargs="+", metavar="KEY=VALUE"); s2.add_argument("--profile", required=True); s2.set_defaults(fn=cmd_save_set)
    s3 = sv.add_parser("field", help="read any field of the saves by its full name (Player.Money) or hash")
    s3.add_argument("name"); s3.add_argument("--profile", required=True); s3.add_argument("--limit", type=int, default=70); s3.set_defaults(fn=cmd_save_field)

    ml = mi.add_parser("look", help="a Mii's look, field by field (parts, colours, sliders)")
    ml.add_argument("slot", type=int); ml.add_argument("--profile", required=True); ml.add_argument("--json", action="store_true"); ml.set_defaults(fn=cmd_mii_look)
    ms = mi.add_parser("set", help="change a Mii's look: FIELD=VALUE ... (backs the save up first)",
                       description="FIELD=VALUE: mii look lists the fields and how far the game lets each one go. A number past that, a colour like #FF8800, and one side alone "
                                   "(left_eye_colour=#00FF66, right_eye_size=8; =off takes it away) are kept in the save folder and shown by the mod Free Mii Parts.")
    ms.add_argument("slot", type=int); ms.add_argument("change", nargs="+", metavar="FIELD=VALUE"); ms.add_argument("--profile", required=True); ms.set_defaults(fn=cmd_mii_set)
    me = mi.add_parser("editor-data", help="the part lists (in the game's editor order) and their icons as PNGs, for LTDLauncher's Mii editor")
    me.add_argument("--out", required=True); me.add_argument("--force", action="store_true"); me.set_defaults(fn=cmd_mii_editor_data)

    pl = top.add_parser("place", help="island buildings and objects (actors): list, clone").add_subparsers(dest="cmd", required=True)
    pll = pl.add_parser("list", help="buildings and objects: category, price, shop listing, name label")
    pll.add_argument("--match", help="key pattern, e.g. 'Obj*Fountain*'"); pll.add_argument("--all", action="store_true", help="also colour variants")
    pll.set_defaults(fn=cmd_place_list)
    plc = pl.add_parser("clone", help="copy a building or object under a new key, as a romfs mod")
    plc.add_argument("source", help="the key to copy, e.g. ObjDrinkingFountain"); plc.add_argument("--as", dest="new_key", required=True)
    plc.add_argument("--mod", required=True); plc.add_argument("--price", type=int, help="shop price of the copy")
    plc.add_argument("--label", help="message label of the copy's name (ltdkit text find shows labels)")
    own = plc.add_mutually_exclusive_group()
    own.add_argument("--shop", metavar="NAME", help="a shop of its own: the same screen as the original, and a stock that the example own-buildings (or your own code) picks by this name")
    own.add_argument("--code", metavar="NAME", help="entering it runs code: a code mod knows it by this name")
    plc.add_argument("--bare", action="store_true", help="without the smaller things that belong to the original (the item shop's curtains and shelves, the restaurant's tables)")
    plc.add_argument("--id"); plc.add_argument("--name"); plc.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    plc.set_defaults(fn=cmd_place_clone)
    ppl = pl.add_parser("play", help="let a place or object play one of its model's animations all the time (moving parts)")
    ppl.add_argument("key", help="the place, e.g. FacilityCornerCafe"); ppl.add_argument("--animation", default="Auto", help="its name in the model (default Auto)")
    ppl.add_argument("--mod", required=True, help="mod folder"); ppl.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"]); ppl.set_defaults(fn=cmd_place_play)
    plk = pl.add_parser("look", help="give a cloned place its own copy of the model and textures, to paint without changing the original")
    pwl = pl.add_parser("walls", help="walls, door and paths that fit a building's own model")
    pwl.add_argument("key", help="the place, e.g. FacilityCornerCafe"); pwl.add_argument("--mod", help="mod folder")
    pwl.add_argument("--fit", action="store_true", help="make the walls from its model, as it is in the mod now")
    pwl.add_argument("--box", nargs=6, type=float, action="append", metavar=("X0", "Y0", "Z0", "X1", "Y1", "Z1"), help="or give them yourself, one --box each: two opposite corners (y is up, z is the front)")
    pwl.add_argument("--door", nargs="+", type=float, metavar="X", help="where the door is: X, or X Z (default: where it was, in the front wall)")
    pwl.add_argument("--door-width", type=float, default=4.4, help="how wide the spot in front of the door is (default 4.4)")
    pwl.add_argument("--show", action="store_true", help="only show what it has now")
    pwl.add_argument("--id"); pwl.add_argument("--name"); pwl.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"]); pwl.set_defaults(fn=cmd_place_walls)
    plk.add_argument("key", help="the clone's key, e.g. ObjSDKFountain"); plk.add_argument("--mod", required=True)
    plk.add_argument("--model", help="the copy's model name (as long as the original's; default: made from the key)")
    plk.add_argument("--remove", action="store_true", help="undo: the clone uses the original's model and textures again")
    plk.add_argument("--original", help="with --remove: the game model the look was copied from")
    plk.add_argument("--id"); plk.add_argument("--name")
    plk.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    plk.set_defaults(fn=cmd_place_look)
    plu = pl.add_parser("unlock", help="put a cloned place or object in an island's unlock list (the build menu offers only those)")
    plu.add_argument("key", nargs="?", help="the clone's key, e.g. FacilitySDKPlace"); plu.add_argument("--like", help="an unlocked original whose state it copies, e.g. FacilityFamilyRestaurant")
    plu.add_argument("--pair", action="append", metavar="KEY=ORIGINAL", help="several at once, one save write (repeatable)")
    plu.add_argument("--profile", required=True, help="the profile folder (holding save\\Player.sav)")
    plu.set_defaults(fn=cmd_place_unlock)

    ai = top.add_parser("ai", help="Mii behaviours: what Miis do with objects, what they say, which animation").add_subparsers(dest="cmd", required=True)
    ais = ai.add_parser("show", help="a behaviour: its objects, animations and lines")
    ais.add_argument("behaviour", help="an AIDefine key, e.g. DrinkFountain"); ais.set_defaults(fn=cmd_ai_show)
    aic = ai.add_parser("clone", help="copy a behaviour for one object, with other lines / animations, as a romfs mod")
    aic.add_argument("behaviour"); aic.add_argument("--as", dest="new_key", required=True)
    aic.add_argument("--for", dest="for_key", required=True, help="the object it is for (an actor key, e.g. your cloned ObjSDKFountain)")
    aic.add_argument("--say", action="append", metavar="OLD=NEW", help="a line label the copy says instead (repeatable)")
    aic.add_argument("--anim", action="append", metavar="OLD=NEW", help="an animation the copy plays instead (repeatable)")
    aic.add_argument("--param", action="append", metavar="NAME=VALUE", help="a behaviour parameter of the copy, e.g. NoSpeakWeight=0 (repeatable; ai show lists them)")
    aic.add_argument("--mod", required=True)
    aic.add_argument("--id"); aic.add_argument("--name"); aic.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    aic.set_defaults(fn=cmd_ai_clone)
    ait = ai.add_parser("tree", help="an AI tree's nodes, numbered for ai build")
    ait.add_argument("tree", help="e.g. DemoPR000116 (the minigame Coin Turn)"); ait.add_argument("--mod", help="a mod whose trees to read too")
    ait.set_defaults(fn=cmd_ai_tree)
    aib = ai.add_parser("build", help="build new AI trees (minigames, scenes) from the game's own and your .json files")
    aib.add_argument("dir"); aib.add_argument("--mod", required=True)
    aib.add_argument("--id"); aib.add_argument("--name"); aib.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    aib.set_defaults(fn=cmd_ai_build)

    mv = top.add_parser("move", help="Mii moves: let AI trees play animations of your own").add_subparsers(dest="cmd", required=True)
    mvb = mv.add_parser("build", help="put the moves of your .json files into the game's list of moves")
    mvb.add_argument("dir", help='a folder with files like {"moves": {"MyMod_Wave": "MyModWave"}}: the name for the trees (ASName), and the animation'); mvb.add_argument("--mod", required=True)
    mvb.add_argument("--id"); mvb.add_argument("--name"); mvb.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    mvb.set_defaults(fn=cmd_move_build)

    dr = top.add_parser("dream", help="dreams: see the game's, make your own").add_subparsers(dest="cmd", required=True)
    drl = dr.add_parser("list", help="the game's dreams; with a name: its poses, outfits and effects")
    drl.add_argument("dream", nargs="?"); drl.set_defaults(fn=cmd_dream_list)
    drb = dr.add_parser("build", help="new dreams from your .json files (docs/guides/dreams.md)")
    drb.add_argument("dir", help="a folder with your dreams, or one file"); drb.add_argument("--mod", required=True)
    drb.add_argument("--id"); drb.add_argument("--name"); drb.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"]); drb.set_defaults(fn=cmd_dream_build)

    fo = top.add_parser("font", help="the game's fonts").add_subparsers(dest="cmd", required=True)
    fe = fo.add_parser("export", help="the game's fonts as plain .otf / .ttf files")
    fe.add_argument("--out", required=True); fe.add_argument("--match", help="file name pattern, e.g. 'ninP_Seurat*'")
    fe.set_defaults(fn=cmd_font_export)
    fb = fo.add_parser("build", help="let the game write with your own font (.ttf, .otf); letters it lacks stay in the game's font")
    fb.add_argument("dir", help="a folder with the font"); fb.add_argument("--mod", required=True)
    fb.add_argument("--where", action="append", choices=sorted(FONT_USES), help="talk (what Miis and windows say), menus, serif, small; more than one --where is fine (default: talk and menus)")
    fb.add_argument("--size", type=float, default=1.0, help="bigger or smaller letters, e.g. 1.1")
    fb.add_argument("--lang", action="append", choices=sorted(FONT_ARCHIVES), help="all = every language but Chinese and Korean, which have fonts of their own: name them too for those")
    fb.add_argument("--id"); fb.add_argument("--name"); fb.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"]); fb.set_defaults(fn=cmd_font_build)

    snd = top.add_parser("sound", help="sounds: music, ambience and short effects").add_subparsers(dest="cmd", required=True)
    sl = snd.add_parser("list", help="the sounds: length, channels, rate, loop")
    sl.add_argument("--match", help="name pattern, e.g. 'BGM_*'"); sl.set_defaults(fn=cmd_sound_list)
    se = snd.add_parser("export", help="sounds as WAV")
    se.add_argument("pattern"); se.add_argument("--out", required=True); se.add_argument("--max", type=int, default=20)
    se.set_defaults(fn=cmd_sound_export)
    sb = snd.add_parser("build", help="build a romfs mod from replacement WAVs")
    sb.add_argument("dir"); sb.add_argument("--mod", required=True)
    sb.add_argument("--loop", nargs=2, metavar=("START", "END"), help="loop points in seconds (default: the whole track, when the game's file loops)")
    sb.add_argument("--id"); sb.add_argument("--name"); sb.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    sb.set_defaults(fn=cmd_sound_build)
    sp = snd.add_parser("pack", help="music as .opus files, about a tenth of the size (needs LTDLauncher 0.3.2)")
    sp.add_argument("dir"); sp.add_argument("--out", required=True); sp.add_argument("--kbps", type=int, default=128, choices=[64, 96, 128, 160, 192, 256])
    sp.add_argument("--loop", nargs=2, metavar=("START", "END"), help="loop points in seconds, written into the files")
    sp.set_defaults(fn=cmd_sound_pack)

    co = top.add_parser("code", help="code mods: a DLL that hooks and changes the game's own code").add_subparsers(dest="cmd", required=True)
    cn = co.add_parser("new", help="start a code mod (or add a source file to a mod): code/src/<name>.c from a template")
    cn.add_argument("--mod", required=True); cn.add_argument("--file", help="the source file's name (default: the mod id)")
    cn.add_argument("--id"); cn.add_argument("--name"); cn.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    cn.set_defaults(fn=cmd_code_new)
    cb = co.add_parser("build", help="compile code/src/*.c into the mod's plugin.dll with the port's LLVM (no Visual Studio needed)")
    cb.add_argument("mod"); cb.set_defaults(fn=cmd_code_build)

    cl = top.add_parser("cloth", help="clothes: list, copy one under a new key to paint, put a mod's clothes in a wardrobe").add_subparsers(dest="cmd", required=True)
    cll = cl.add_parser("list", help="the game's clothes: type, colours, price, name")
    cll.add_argument("--match", help="key or name pattern, e.g. '*cap*'"); cll.add_argument("--swings", action="store_true", help="only what swings when a Mii moves (tails, capes, wings, ...), with the bones that do"); cll.set_defaults(fn=cmd_cloth_list)
    clc = cl.add_parser("clone", help="a new piece of clothing, copied from one of the game's, with its own pictures, icons, name and price")
    clc.add_argument("source", help="the piece to copy: its key or English name (ltdkit cloth list)"); clc.add_argument("--as", dest="new_key", required=True, help="the new key, e.g. ClothHeadwearMyCap")
    clc.add_argument("--mod", required=True); clc.add_argument("--title", help="its name in the game (default: the original's)")
    clc.add_argument("--lang", choices=LANGS, help="write the name for this language only (default: all of them)")
    clc.add_argument("--price", type=int, help="its price, as in ltdkit cloth list"); clc.add_argument("--colors", type=int, help="keep only the first N colours")
    clc.add_argument("--give", type=int, default=3, help="how many of each colour the island gets at the first visit (default 3)")
    clc.add_argument("--hide", metavar="CUTOUT", help="the parts of the body it hides, so that none pokes through: a name from ltdkit cloth cutouts, parts (chest,arm), or clothing that has the right one (default: as the original)")
    clc.add_argument("--index", type=int, help="its slot in the save (default: chosen from the key)")
    clc.add_argument("--id"); clc.add_argument("--name"); clc.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    clc.set_defaults(fn=cmd_cloth_clone)
    clh = cl.add_parser("cutouts", help="which parts of the body clothes can hide, and which clothes do"); clh.set_defaults(fn=cmd_cloth_cutouts)
    clt = cl.add_parser("cutout", help="the parts of the body that a piece of clothing hides")
    clt.add_argument("key", help="the piece: one of this mod's, or one of the game's (then it changes that one)")
    clt.add_argument("--hide", required=True, metavar="CUTOUT", help="a name from ltdkit cloth cutouts, parts (chest,arm), or clothing that has the right one"); clt.add_argument("--mod", required=True)
    clt.add_argument("--id"); clt.add_argument("--name"); clt.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"]); clt.set_defaults(fn=cmd_cloth_cutout)
    clu = cl.add_parser("unlock", help="put mods' clothes in an island's wardrobe (LTDLauncher does this before a visit)")
    clu.add_argument("--mod", action="append", required=True, help="a mod folder with clothes in its mod.json (repeatable)")
    clu.add_argument("--profile", required=True, help="the profile folder (holding save\\Player.sav)"); clu.set_defaults(fn=cmd_cloth_unlock)
    cls = cl.add_parser("sign", help="a flat sign above the head from one PNG, see-through where the picture is")
    cls.add_argument("dir", help="a folder with one .png"); cls.add_argument("--as", dest="new_key", required=True, help="the new key, e.g. ClothHeadwearMySign"); cls.add_argument("--mod", required=True)
    cls.add_argument("--title", help="its name in the game"); cls.add_argument("--price", type=int); cls.add_argument("--give", type=int, default=3, help="how many the island gets at the first visit (default 3)")
    cls.add_argument("--width", type=float, default=0.9, help="how wide it is (default 0.9; a Mii is about 1.2 high); the height follows the picture")
    cls.add_argument("--up", type=float, default=0.45, help="how far above the middle of the head it starts (default 0.45)"); cls.add_argument("--index", type=int, help="its slot in the save (default: chosen from the key)")
    cls.add_argument("--id"); cls.add_argument("--name"); cls.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"]); cls.set_defaults(fn=cmd_cloth_sign)
    mo = top.add_parser("model", help="3D models: list, export to OBJ for Blender, build changed shapes back in").add_subparsers(dest="cmd", required=True)
    mol = mo.add_parser("list", help="models and their shapes")
    mol.add_argument("--match", default="Mii*", help="name pattern, e.g. 'MiiHairAll01*'"); mol.add_argument("--rig", action="store_true", help="also the bones and animations"); mol.add_argument("--animation", help="only animations of this name (a pattern)"); mol.add_argument("--mod", help="also this mod's own models"); mol.set_defaults(fn=cmd_model_list)
    moe = mo.add_parser("export", help="a model as OBJ files, one for each of its versions (hair has a second one for wearing a hat)")
    moe.add_argument("name", help="the model's name, e.g. MiiNose03, or the name part clone printed"); moe.add_argument("--out", required=True)
    moe.add_argument("--mod", help="take the mod's own version or copy"); moe.add_argument("--max", type=int, default=20); moe.add_argument("--rig", action="store_true", help="with bones and animations, as one .glb per model"); moe.add_argument("--animation", help="which animations of the Miis (AnimationProduct, ...), a pattern: one .glb each"); moe.set_defaults(fn=cmd_model_export)
    mob = mo.add_parser("build", help="put the changed OBJ files back into the mod's models")
    mob.add_argument("dir"); mob.add_argument("--mod", required=True); mob.add_argument("--id"); mob.add_argument("--name")
    mob.add_argument("--once", action="append", metavar="ANIMATION", help="a new animation that does not start again at its end")
    mob.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"]); mob.set_defaults(fn=cmd_model_build)
    pa = top.add_parser("part", help="Mii parts (eyes, mouths, hair, noses, ...): list, copy one under a new name to paint").add_subparsers(dest="cmd", required=True)
    pal = pa.add_parser("list", help="the types of Mii parts, or the parts of one type")
    pal.add_argument("--type", help="e.g. Eye, Mouth, Eyebrow"); pal.add_argument("--match", help="name pattern, e.g. 'Eye00*'"); pal.add_argument("--swings", action="store_true", help="only parts that swing when the Mii moves (hair), with the bones that do"); pal.set_defaults(fn=cmd_part_list)
    pac = pa.add_parser("clone", help="a new Mii part, copied from one of the game's, with its own pictures and icon; it is added to the Mii editor")
    pac.add_argument("source", help="the part to copy (ltdkit part list)"); pac.add_argument("--as", dest="new_key", required=True, help="the new name, e.g. EyeHeart")
    pac.add_argument("--mod", required=True); pac.add_argument("--index", type=int, help="its number (default: chosen from the name)")
    pac.add_argument("--id"); pac.add_argument("--name"); pac.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    pac.set_defaults(fn=cmd_part_clone)
    fd = top.add_parser("food", help="the game's foods (RSDB FoodParam)").add_subparsers(dest="cmd", required=True)
    fl = fd.add_parser("list", help="foods: key, English name, price")
    fl.add_argument("--match", help="key or name pattern, e.g. '*tofu*'"); fl.set_defaults(fn=cmd_food_list)
    fc = fd.add_parser("clone", help="a new food, copied from one of the game's, with its own name, price, taste and picture")
    fc.add_argument("source", help="the food to copy: its key or English name (ltdkit food list)"); fc.add_argument("--as", dest="new_key", required=True, help="the new key, e.g. PizzaRoll")
    fc.add_argument("--mod", required=True); fc.add_argument("--title", help="its name in the game (default: the original's)"); fc.add_argument("--plural", help="its name when there are several")
    fc.add_argument("--about", help="what the game says about it"); fc.add_argument("--price", type=int, help="in cents: 450 is $4.50")
    fc.add_argument("--taste", action="append", choices=TASTES, help="what it tastes like (more than one is fine; default: as the original)")
    fc.add_argument("--kind", action="append", choices=FOOD_KINDS, help="what it is (more than one is fine; default: as the original)")
    fc.add_argument("--id"); fc.add_argument("--name"); fc.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"]); fc.set_defaults(fn=cmd_food_clone)
    qu = top.add_parser("quirk", help="little quirks: how Miis walk, stand, eat, greet ... (RSDB HabitParam)").add_subparsers(dest="cmd", required=True)
    ql = qu.add_parser("list", help="little quirks: key, what they are about, English name")
    ql.add_argument("--match", help="key or name pattern, e.g. 'walks*'"); ql.set_defaults(fn=cmd_quirk_list)
    qc = qu.add_parser("clone", help="a new little quirk, copied from one of the game's; it can take its walk, pose, face, voice ... from others, all at once")
    qc.add_argument("source", help="key or English name, e.g. WalkFloat or 'walks like a robot'; it decides the tab the new one is in"); qc.add_argument("--as", dest="new_key", required=True); qc.add_argument("--mod", required=True)
    qc.add_argument("--title", help="its name, e.g. 'moves like a superhero'"); qc.add_argument("--about", help="the text under it")
    qc.add_argument("--say", nargs="+", action="extend", metavar="LINE", help="what a Mii with it says now and then while walking; {catchphrase}, {happy}, {sad}, {angry}, {greeting} and {shout} are the Mii's own expressions")
    qc.add_argument("--every", type=float, nargs=2, metavar=("LEAST", "MOST"), help="seconds between two lines (6 15)")
    qc.add_argument("--accent", choices=sorted(ACCENTS), help="a Mii with it speaks with this accent: the voice of that country reads its lines (makes code, game 1.0.0)")
    for part in QUIRK_PARTS:
        qc.add_argument("--" + part, metavar="QUIRK", help="also %s like this one" % part if part not in ("face", "stomach", "voice", "other") else "also the %s of this one" % part)
    qc.add_argument("--id"); qc.add_argument("--name"); qc.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"]); qc.set_defaults(fn=cmd_quirk_clone)
    gd = top.add_parser("goods", help="what Miis get and use: the level-up gifts and treasures (RSDB GoodsParam)").add_subparsers(dest="cmd", required=True)
    gl = gd.add_parser("list", help="goods Miis use: key, English name, how many things they do with it, which items they hold")
    gl.add_argument("--match", help="key or name pattern, e.g. '*set*'"); gl.add_argument("--all", action="store_true", help="the treasures, too"); gl.set_defaults(fn=cmd_goods_list)
    gc = gd.add_parser("clone", help="a new good, copied from one of the game's: Miis use it the same way, with your item, words and picture")
    gc.add_argument("source", help="key or English name, e.g. Easel or 'painting set'"); gc.add_argument("--as", dest="new_key", required=True); gc.add_argument("--mod", required=True)
    gc.add_argument("--title", help="its name"); gc.add_argument("--plural"); gc.add_argument("--about", help="the text under it")
    gc.add_argument("--item", action="append", metavar="OLD=NEW", help="Miis hold or put down your item (made with place clone) instead, e.g. ItemEasel=ItemTelescope; can be repeated")
    gc.add_argument("--say", nargs="+", action="extend", metavar="LINE", help="what Miis say to themselves while they use it: one or more lines")
    gc.add_argument("--anim", action="append", metavar="OLD=NEW", help="Miis move differently while they use it; can be repeated")
    gc.add_argument("--wish", type=int, metavar="LEVEL", help="players wish for it at the fountain first, from this fountain level on (without it: a gift from the start)")
    gc.add_argument("--scenes", action="store_true", help="the short scenes with the old good, too")
    gc.add_argument("--id"); gc.add_argument("--name"); gc.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"]); gc.set_defaults(fn=cmd_goods_clone)
    sh = top.add_parser("shop", help="the supermarket").add_subparsers(dest="cmd", required=True)
    ss = sh.add_parser("specials", help="today's four daily specials of an island (Player.sav); --set changes them (backs the save up first)")
    ss.add_argument("--profile", required=True, help="the profile folder (holding save\\Player.sav)")
    ss.add_argument("--set", nargs="+", metavar="FOOD", help="four foods, by key or English name (ltdkit food list)")
    ss.set_defaults(fn=cmd_shop_specials)

    mg = top.add_parser("merge-stage", help="(LTDLauncher) combine the staged mods that change the same game file")
    mg.add_argument("stage", help="the staged folder: one sub-folder per mod, each with its romfs"); mg.set_defaults(fn=cmd_merge_stage)

    st = top.add_parser("start", help="a new mod as one Python file, made with the library (docs/guides/library.md)")
    st.add_argument("name", help="the mod's name"); st.add_argument("--in", dest="into", default=".", help="where its folder goes (default: here)"); st.set_defaults(fn=cmd_start)
    pk = top.add_parser("pack", help="make a .ltdlmod (the mod's own changes + recipe.json) from a mod's source folder")
    pk.add_argument("source"); pk.add_argument("--out", help="the .ltdlmod file (default: <id>-<version>.ltdlmod beside the folder)")
    pk.add_argument("--with-dll", action="store_true", help="also carry the built plugin.dll (default: code ships as source and is compiled on install)")
    pk.set_defaults(fn=cmd_pack)
    cp = top.add_parser("compile", help="build a .ltdlmod into a mod folder against this PC's game dump (what LTDLauncher's install does)")
    cp.add_argument("file"); cp.add_argument("--into", required=True, help="the mods folder (LTDLauncher: mod-kit)")
    cp.add_argument("--force", action="store_true", help="replace a mod folder of the same id that was not built from a .ltdlmod")
    cp.set_defaults(fn=cmd_compile)
    a = p.parse_args(argv)
    done = a.fn(a)
    remember_step(p, a)
    return done


if __name__ == "__main__":
    sys.exit(main())
