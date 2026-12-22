#!/usr/bin/env python3
"""LTDSDK kit: turn the game's own data into editable files and back into a romfs mod for LTDLauncher.

Run with the project's bundled Python (it has the zstandard module):
    native-test\\upstream\\deps\\python\\python.exe sdk-tools\\ltdkit.py <command> ...

Text and dialogue (the Mals message archives, one per language: USen, EUen, JPja, ...):
    text find "phrase" [--lang USen]                  where a line lives (file and label)
    text tags [--lang USen]                            every text tag by name ({{Color:0000}}, {{PageBreak}}, ...)
    text export --out DIR [--lang USen] [--match GLOB]  messages as editable .txt files
    text build DIR --mod MODDIR [--lang USen]          your edited .txt files -> MODDIR/romfs/Mals/<lang>.Product.100.sarc.zs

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
    tex build DIR --mod MODDIR                         your edited PNGs -> MODDIR/romfs/<same file> (stored uncompressed)

Sounds (streamed BWAV in Sound/Resource/Stream: music, ambience):
    sound list --match "BGM_*"                         length, channels, rate, loop
    sound export "BGM_FirstBoot_02a*" --out DIR        WAV files
    sound build DIR --mod MODDIR [--loop S E]          your replacement WAVs -> MODDIR/romfs/Sound/Resource/Stream/...

Places (island buildings and objects: actor packs + RSDB rows):
    place list [--match "*Fountain*"]                  key, category, price, shop listing, name label
    place clone ObjDrinkingFountain --as ObjMine --mod MODDIR [--price N] [--label LBL]
                                                       a copy under a new key (run again with the same MODDIR for more)

Every build also raises the mod's entries in the game's resource size table when a file grew (the game refuses a file
bigger than its entry).

Reads the game files you dumped from your own copy (native-test/build/state.json names them); never writes into them.
"""
import argparse
import array
import fnmatch
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ltdformats import zs, sarc, msbt, msbp, msbpcolor, byml, bymljson, restbl, bntx, bwav, bfont, gamedata, ainb  # noqa: E402

LANGS = ["USen", "USes", "USfr", "EUen", "EUde", "EUes", "EUfr", "EUit", "EUnl", "JPja", "KRko", "CNzh", "TWzh"]
MOD_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
HEADER = "# LTDSDK text export | {lang} | {file}\n# Edit the text under a label. Keep the '@ label' lines. Tags look like {{{{Color:0000}}}} or {{{{PageBreak}}}} (ltdkit text tags lists them).\n"


def find_romfs(arg):
    if arg:
        p = Path(arg)
    else:
        state = HERE.parent / "native-test" / "build" / "state.json"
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


def cmd_build(a):
    romfs = find_romfs(a.romfs)
    src = Path(a.dir) / a.lang
    if not src.is_dir():
        src = Path(a.dir)
    edited = sorted(src.rglob("*.msbt.txt"))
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
    finish_mod(mod, romfs, a, [rel] + extra, "your .txt files")
    return 0


# ---------------------------------------------------------------- mod output shared by every build command
RESTBL_PATH = "System/Resource/ResourceSizeTable.Product.100.Nin_NX_NVN.rsizetable.zs"


def write_mod_file(mod, rel, data):
    target = Path(mod) / "romfs" / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    zs.write(target, data)
    return target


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
            need = table.get(source) + max(0, len(zs.read(f)) - len(zs.read(Path(romfs) / source)))
            table.set(rel, need)
            raised.append((rel, 0, need))
            continue
        if not stock.is_file() and entry is None:
            # a file the game does not have (an added actor, icon, ...): the entry of a file of the same kind next to it,
            # minus its size, plus this one's size (the game reserves a fixed overhead per kind of file)
            extra = sibling_overhead(table, Path(romfs), rel)
            if extra is not None:
                table.set(rel, len(zs.read(f)) + extra)
                raised.append((rel, 0, len(zs.read(f)) + extra))
            continue
        if entry is None or not stock.is_file():
            continue
        grow = len(zs.read(f)) - len(zs.read(stock))
        if grow > 0:
            table.set(rel, entry + grow)
            raised.append((rel, entry, entry + grow))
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
            seen.append(entry - len(zs.read(f)))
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
    for rel in written:
        print("Wrote %s" % (mod / "romfs" / rel))
    for rel, old, new in sync_restbl(mod, romfs):
        if old:
            print("Size table: %s grew, entry %d -> %d (written to the mod's own size table)" % (rel, old, new))
        else:
            print("Size table: new file %s, entry %d (written to the mod's own size table)" % (rel, new))
    if not COMPILING:
        print("Put the folder %s in the project's mod-kit folder, then tick it in LTDLauncher > Mods." % mod)
        print("The built files contain the game's own data: keep them local. To share the mod: ltdkit pack (a .ltdlmod holds only %s)." % share_what)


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
    seen = set()
    for root in ([Path(mod) / "romfs"] if mod else []) + [Path(romfs)]:
        for folder in ("Tex", "Layout", "Icon"):
            if not (root / folder).is_dir():
                continue
            for f in sorted((root / folder).rglob("*")):
                rel = f.relative_to(root).as_posix()
                if rel not in seen and f.is_file() and rel.endswith((".bntx.zs", ".bntx", ".blarc.zs")) and (not pattern or fnmatch.fnmatch(rel, pattern)):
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
    written = []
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
                raise SystemExit("%s: %s has no texture %r" % (png, rel, name))
            img = Image.open(png).convert("RGBA")
            if img.tobytes() == t.image().tobytes():
                continue
            try:
                t.replace(img)
            except ValueError as e:
                raise SystemExit("%s: %s" % (png, e))
            changed.add(inner)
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
    if not written:
        print("No image differs from the game's: no mod written.")
        return 1
    finish_mod(a.mod, romfs, a, written, "your PNG files")
    return 0


# ---------------------------------------------------------------- sounds (streamed BWAV: music, ambience)
def stream_files(romfs, pattern=None):
    root = Path(romfs) / "Sound" / "Resource" / "Stream"
    for f in sorted(root.glob("*.bwav")):
        rel = f.relative_to(Path(romfs)).as_posix()
        if not pattern or fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(f.name, pattern):
            yield rel


def cmd_sound_list(a):
    romfs = find_romfs(a.romfs)
    n = 0
    for rel in stream_files(romfs, a.match):
        with open(Path(romfs) / rel, "rb") as f:
            head = f.read(0x10 + 0x4C * 8)
        try:
            print("%-56s %s" % (rel.rsplit("/", 1)[-1], bwav.Bwav.parse(head).describe()))
        except ValueError as e:
            print("%-56s (%s)" % (rel.rsplit("/", 1)[-1], e))
        n += 1
    print("%d stream file(s) in Sound/Resource/Stream" % n)
    return 0


def cmd_sound_export(a):
    import wave
    romfs = find_romfs(a.romfs)
    files = list(stream_files(romfs, a.pattern))
    if not files:
        raise SystemExit("No stream file matches %r (sound list shows them)." % a.pattern)
    if len(files) > a.max:
        raise SystemExit("%d files match; narrow the pattern or pass --max %d." % (len(files), len(files)))
    for rel in files:
        b = bwav.Bwav.parse((Path(romfs) / rel).read_bytes())
        chans = b.decode()
        target = Path(a.out) / (rel + ".wav")
        target.parent.mkdir(parents=True, exist_ok=True)
        inter = array.array("h", bytes(2 * len(chans) * len(chans[0])))
        for i, c in enumerate(chans):
            inter[i::len(chans)] = c
        with wave.open(str(target), "wb") as w:
            w.setnchannels(len(chans)); w.setsampwidth(2); w.setframerate(b.rate)
            w.writeframes(inter.tobytes())
        print("%s  %s" % (target, b.describe()))
    print("Replace the WAVs (16-bit PCM, any rate and length), then: sound build %s --mod <your mod folder>" % a.out)
    return 0


def cmd_sound_build(a):
    import wave
    romfs = find_romfs(a.romfs)
    src = Path(a.dir)
    wavs = sorted(src.rglob("*.bwav.wav"))
    if not wavs:
        raise SystemExit("No *.bwav.wav files in %s (keep the names sound export made)." % src)
    written = []
    for path in wavs:
        rel = path.relative_to(src).as_posix()[:-len(".wav")]
        stock = Path(romfs) / rel
        if not stock.is_file():
            raise SystemExit("%s: the game has no %s." % (path, rel))
        b = bwav.Bwav.parse(stock.read_bytes())
        with wave.open(str(path), "rb") as w:
            if w.getsampwidth() != 2 or w.getcomptype() != "NONE":
                raise SystemExit("%s: save it as 16-bit PCM WAV." % path)
            nch, rate = w.getnchannels(), w.getframerate()
            pcm = array.array("h")
            pcm.frombytes(w.readframes(w.getnframes()))
        chans = [pcm[i::nch] for i in range(nch)]
        want = len(b.channels)
        if nch != want:          # mono -> both sides, stereo -> mixed down
            chans = [chans[0]] * want if nch == 1 else [array.array("h", (sum(s) // nch for s in zip(*chans)))] * want if want == 1 else chans[:want]
        chans = [bwav.resample(c, rate, b.rate) for c in chans]
        if [list(c) for c in chans] == [list(c) for c in b.decode()]:
            continue
        loop = None
        if a.loop:
            start, end = (int(float(x) * b.rate) for x in a.loop)
            loop = (start, min(end, len(chans[0])))
        data = bwav.with_adpcm(b, chans, b.rate, loop)
        target = Path(a.mod) / "romfs" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        written.append(rel)
        print("%s: %.1f s -> %.1f s, %d ch, %d Hz DSP-ADPCM%s" % (rel, b.samples / b.rate, len(chans[0]) / b.rate, want, b.rate,
                                                       "" if rate == b.rate else " (resampled from %d Hz)" % rate))
    if not written:
        print("No WAV differs from the game's sound: no mod written.")
        return 1
    finish_mod(a.mod, romfs, a, written, "your WAV files (if they are yours to share)")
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


def write_mii_save(path, save):
    import datetime
    import shutil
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
    rec = save.slot_record(a.slot)
    out = {"format": "ltdsdk-mii", "version": 1, "game": "1.0.0", "name": mii_name(save, a.slot),
           "fields": {"%08x" % h: (v if isinstance(v, int) else v.hex()) for h, v in rec.items()}}
    target = Path(a.out)
    target.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Exported %s (slot %d, %d fields) to %s" % (out["name"], a.slot, len(rec), target))
    return 0


def put_mii(save, record, slot):
    import secrets
    appearance = bytearray(record[APPEARANCE])
    appearance[:16] = secrets.token_bytes(16)                # a new create id: a copy is a new Mii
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
    """The icon's texture renamed in BNTX's string table, in place ({u16 length, name, NUL}); possible when the new name is
    not longer. Its one-entry name dictionary still finds it: a lookup ends by comparing the whole name."""
    raw_old, raw_new = old.encode(), new.encode()
    i = data.find(struct.pack("<H", len(raw_old)) + raw_old + b"\0")
    if i < 0 or len(raw_new) > len(raw_old) or data.count(raw_old) != 1:
        return data, False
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

    written = []
    for f in pack.files:
        work = "Work/" + f[0][:-len(".bgyml")] + ".gyml" if f[0].endswith(".bgyml") else None
        if work in refs:
            f[0] = work_to_romfs(refs[work])
        f[1] = rewrite_byml(f[1], refs)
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
                print("Note: the icon's texture keeps the name %s%s (the new key is longer, so it isn't renamed in place)." % (src, rest))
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


# The island's unlock list (Player.sav): field 26a4a909, 512 slots of actor-name hashes (murmur3), with per-slot companion
# fields of the same size beside it (two Lock/New/Arrived/Opened/Obtained states, flags, counters, 64-bit values). The build
# menu offers only what is in this list (19 Dec 2026: a cloned place's data loaded, but it was not offered).
UNLOCK_LIST = 0x26a4a909
_ELEM = {"BoolArray": 0, "IntArray": 4, "UIntArray": 4, "EnumArray": 4, "FloatArray": 4, "Int64Array": 8, "UInt64Array": 8}


def murmur3_32(data, seed=0):
    c1, c2, h, n = 0xcc9e2d51, 0x1b873593, seed, len(data) // 4
    def mix(k):
        k = (k * c1) & 0xffffffff; k = ((k << 15) | (k >> 17)) & 0xffffffff; return (k * c2) & 0xffffffff
    for i in range(n):
        h ^= mix(struct.unpack_from("<I", data, i * 4)[0]); h = ((h << 13) | (h >> 19)) & 0xffffffff; h = (h * 5 + 0xe6546b64) & 0xffffffff
    tail = data[n * 4:]
    if tail:
        h ^= mix(int.from_bytes(tail, "little"))
    h ^= len(data); h ^= h >> 16; h = (h * 0x85ebca6b) & 0xffffffff; h ^= h >> 13; h = (h * 0xc2b2ae35) & 0xffffffff
    return h ^ (h >> 16)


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


def player_save(profile, romfs):
    p = Path(profile)
    path = next((c for c in (p / "save" / "Player.sav", p / "Player.sav") if c.is_file()), None)
    if path is None:
        raise SystemExit("No Player.sav in %s (give the profile folder that holds save\\Player.sav)." % p)
    return path, gamedata.Save(path.read_bytes(), load_fields(romfs))


def write_player_save(path, save):
    import datetime
    import shutil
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


def cmd_place_unlock(a):
    import datetime
    import shutil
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


# ---------------------------------------------------------------- a Mii's look (field 0x881CA27A, 152 bytes)
# Mapped on 19 Dec 2026 by controlled edits in the game's editor (README "Mii look record"). Parts hold the game's PartsIndex
# (RSDB/MiiParts; Mii/PartsOrder gives the editor's order). "sure": changed exactly as predicted; "likely": inferred from
# the block pattern (part, colour, size, stretch, rotation, spacing, height) and the values over 69 Miis.
MII_LOOK = {
    # name:          (offset, size, category or kind, sure)
    "face":          (44, 1, "Faceline", True),
    "skin_colour":   (45, 1, "colour", True),
    "hair":          (68, 2, "HairAll", True),
    "hair_colour":   (70, 1, "colour", True),
    "ears":          (75, 1, "Ear", True),
    "eyes":          (78, 1, "Eye", True),
    "eye_colour":    (79, 1, "colour", True),
    "eye_size":      (80, 1, "slider", True),
    "eye_stretch":   (81, 1, "slider", True),
    "eye_rotation":  (82, 1, "slider", True),
    "eye_spacing":   (83, 1, "slider", True),
    "eye_height":    (84, 1, "slider", True),
    "eyelashes":     (92, 1, "EyelashUpper", False),
    "eyebrows":      (116, 1, "Eyebrow", True),
    "eyebrow_colour": (117, 1, "colour", False),
    "eyebrow_size":  (118, 1, "slider", False),
    "eyebrow_stretch": (119, 1, "slider", False),
    "eyebrow_rotation": (120, 1, "slider", False),
    "eyebrow_spacing": (121, 1, "slider", False),
    "eyebrow_height": (122, 1, "slider", False),
    "nose":          (123, 1, "Nose", True),
    "nose_size":     (124, 1, "slider", False),
    "nose_height":   (125, 1, "slider", False),
    "mouth":         (126, 1, "Mouth", True),
    "mouth_colour":  (127, 1, "colour", False),
    "mouth_size":    (128, 1, "slider", False),
    "mouth_stretch": (129, 1, "slider", False),
    "mouth_height":  (131, 1, "slider", False),
    "beard":         (132, 1, "Beard", True),
    "beard_colour":  (133, 1, "colour", False),
    "moustache":     (136, 1, "Mustache", True),
    "moustache_colour": (137, 1, "colour", False),
    "moustache_size": (138, 1, "slider", False),
    "moustache_height": (140, 1, "slider", False),
    "glasses":       (141, 1, "Glass", True),
    "glasses_colour": (142, 1, "colour", False),
    "glasses_size":  (143, 1, "slider", False),
    "glasses_height": (145, 1, "slider", False),
}
MII_MOLE = (43, 0x80)


def mii_look_get(rec):
    out = {k: int.from_bytes(rec[o:o + n], "little") for k, (o, n, _, _) in MII_LOOK.items()}
    out["mole"] = 1 if rec[MII_MOLE[0]] & MII_MOLE[1] else 0
    return out


def mii_look_set(rec, changes, parts=None):
    rec = bytearray(rec)
    for k, v in changes.items():
        if k == "mole":
            rec[MII_MOLE[0]] = rec[MII_MOLE[0]] | MII_MOLE[1] if int(v) else rec[MII_MOLE[0]] & ~MII_MOLE[1] & 0xFF
            continue
        if k not in MII_LOOK:
            raise SystemExit("No look field %s. Fields: %s, mole" % (k, ", ".join(MII_LOOK)))
        o, n, kind, _ = MII_LOOK[k]
        v = int(v)
        if not 0 <= v < (1 << (8 * n)):
            raise SystemExit("%s: %d does not fit in %d byte(s)." % (k, v, n))
        if parts is not None and kind in parts and v not in parts[kind]:
            raise SystemExit("%s: the game has no %s part %d (it has %s)." % (k, kind, v, ", ".join(map(str, sorted(parts[kind])))))
        rec[o:o + n] = v.to_bytes(n, "little")
    return bytes(rec)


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
    look = mii_look_get(save.get_slot(APPEARANCE, a.slot))
    if a.json:
        print(json.dumps({"slot": a.slot, "name": mii_name(save, a.slot), "look": look}))
        return 0
    print("%s (slot %d)" % (mii_name(save, a.slot), a.slot))
    for k, v in look.items():
        sure = MII_LOOK[k][3] if k in MII_LOOK else True
        print("  %-18s %4d%s" % (k, v, "" if sure else "   (likely)"))
    return 0


def cmd_mii_set(a):
    romfs = Path(find_romfs(a.romfs))
    path, save = open_mii_save(a)
    if a.slot not in used_slots(save):
        raise SystemExit("Slot %d is empty." % a.slot)
    changes = dict(x.split("=", 1) for x in a.change)
    old = save.get_slot(APPEARANCE, a.slot)
    new = mii_look_set(old, changes, mii_parts_index(romfs))
    if new == old:
        print("Nothing changes.")
        return 0
    save.set_slot(APPEARANCE, a.slot, new)
    before = mii_look_get(old)
    for k, v in mii_look_get(new).items():
        if before[k] != v:
            print("  %-18s %4d -> %d" % (k, before[k], v))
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
MII_SLIDER_RANGE = {"size": (0, 8), "stretch": (0, 6), "rotation": (0, 11), "spacing": (0, 12), "height": (0, 18)}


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
            if cat == "HairAll" and icon and "HairAll" not in icon:
                icon = icon.replace("MiiEditor_Face_Hair", "MiiEditor_Face_HairAll")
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
    fields = {k: {"offset": o, "size": n, "kind": kind, "sure": sure} for k, (o, n, kind, sure) in MII_LOOK.items()}
    for k, v in fields.items():
        if v["kind"] == "slider":
            v["min"], v["max"] = MII_SLIDER_RANGE[k.rsplit("_", 1)[1]]
        elif v["kind"] == "colour":
            v["min"], v["max"] = 0, 127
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
    clang, lld = find_llvm()
    obj_dir = mod / "code" / "obj"
    obj_dir.mkdir(parents=True, exist_ok=True)
    fltused = obj_dir / "_fltused.c"
    fltused.write_text("int _fltused = 0x9875;\n", encoding="utf-8")
    objs = []
    flags = ["--target=x86_64-pc-windows-msvc", "-O2", "-ffreestanding", "-fno-stack-protector", "-fms-extensions",
             "-I", str(CODEMOD / "include"), "-Wall", "-Wno-unused-function", "-c"]
    for s in srcs + [fltused]:
        o = obj_dir / (s.stem + ".obj")
        lang = ["-xc++", "-std=c++17", "-fno-exceptions", "-fno-rtti"] if s.suffix == ".cpp" else ["-std=c11"]
        r = subprocess.run([str(clang)] + flags + lang + [str(s), "-o", str(o)], capture_output=True, text=True)
        out = (r.stdout + r.stderr).strip()
        if out:
            print(out)
        if r.returncode:
            raise SystemExit("%s did not compile." % s.name)
        objs.append(o)
    dll = mod / "plugin.dll"
    r = subprocess.run([str(lld), "/dll", "/noentry", "/nodefaultlib", "/machine:x64", "/out:" + str(dll)] + [str(o) for o in objs]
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
LTDLMOD_FORMAT = 1
COMPILING = False                                 # set by cmd_compile: the steps' "put the folder in mod-kit" hints do not apply
RECIPE_STEPS = {                                  # do -> (ltdkit words, positional field, the step's input folder field)
    "place clone": (["place", "clone"], "source", None),
    "place look": (["place", "look"], "key", None),
    "ai clone": (["ai", "clone"], "behaviour", None),
    "text build": (["text", "build"], "dir", "dir"),
    "data build": (["data", "build"], "dir", "dir"),
    "tex build": (["tex", "build"], "dir", "dir"),
    "sound build": (["sound", "build"], "dir", "dir"),
    "code build": (None, None, None),
    "files": (None, "dir", "dir"),
}
PACK_TYPES = {"text build": (".txt",), "data build": (".json",), "tex build": (".png",), "sound build": (".wav",),
              "files": None}          # files: any type, but never a copy of a game file
CODE_TYPES = (".c", ".cpp", ".h", ".hpp")
PACK_EXTRA = ("README.md", "README.txt", "LICENSE", "LICENSE.txt", "icon.png", "clock.txt", "settings.txt")
PACK_LIMITS = (4000, 64 << 20, 256 << 20)         # files, one file, all files (uncompressed)


def default_recipe(src):
    steps = []
    text = src / "text"
    if text.is_dir():
        for lang in sorted(p.name for p in text.iterdir() if p.is_dir() and p.name in LANGS):
            steps.append({"do": "text build", "dir": "text/" + lang, "lang": lang})
    for do, folder in (("data build", "data"), ("tex build", "tex"), ("sound build", "sound"), ("files", "files")):
        if (src / folder).is_dir():
            steps.append({"do": do, "dir": folder})
    if (src / "code" / "src").is_dir() or (src / "plugin.dll").is_file():
        steps.append({"do": "code build"})
    return {"steps": steps}


def read_recipe(src):
    f = Path(src) / "recipe.json"
    recipe = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else default_recipe(Path(src))
    steps = recipe.get("steps") if isinstance(recipe, dict) else None
    if not isinstance(steps, list) or not steps:
        raise SystemExit("recipe.json: {\"steps\": [{\"do\": \"data build\", \"dir\": \"data\"}, ...]} (steps: %s)" % ", ".join(RECIPE_STEPS))
    for i, s in enumerate(steps):
        if not isinstance(s, dict) or s.get("do") not in RECIPE_STEPS:
            raise SystemExit("recipe.json step %d: \"do\" is one of: %s" % (i + 1, ", ".join(RECIPE_STEPS)))
        d = s.get("dir")
        if d is not None and (not isinstance(d, str) or Path(d).is_absolute() or ".." in Path(d).parts or ":" in d):
            raise SystemExit("recipe.json step %d: \"dir\" must be a folder inside the mod (got %r)." % (i + 1, d))
    return {"steps": steps}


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
        for item in (v if isinstance(v, list) and k != "loop" else [v]):
            if item is True:
                argv.append(flag)
            elif isinstance(item, list):
                argv += [flag] + [str(x) for x in item]
            elif item not in (False, None):
                argv += [flag, str(item)]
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
        if cut is not None and (Path(romfs) / Path(*parts[:cut])).is_file():
            try:
                containers, _ = open_textures(romfs, "/".join(parts[:cut]))
                t = dict(containers)["/".join(parts[cut:-1])].get(png.stem)
                same = Image.open(png).convert("RGBA").tobytes() == t.image().tobytes()
            except (KeyError, ValueError, OSError):
                same = False
        if not same:
            keep.append(png)
    return keep


def cmd_pack(a):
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
    files = {}                                    # package path -> bytes
    report = []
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
            keep = pack_tex(romfs, src, folder)
            for p in keep:
                files[d + "/" + p.relative_to(folder).as_posix()] = p.read_bytes()
            report.append("textures: %d changed PNG(s)" % len(keep))
        elif do == "sound build":
            for p in sorted(folder.rglob("*.wav")):
                files[d + "/" + p.relative_to(folder).as_posix()] = p.read_bytes()
            report.append("sounds: %d WAV(s)" % sum(1 for k in files if k.startswith(d + "/")))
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
    for extra in PACK_EXTRA:
        if (src / extra).is_file():
            files[extra] = (src / extra).read_bytes()
    manifest = dict(m)
    for k in ("compiledFrom", "kind", "entryPoint"):
        manifest.pop(k, None)
    manifest["ltdlmod"] = LTDLMOD_FORMAT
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
    import hashlib
    import shutil
    import tempfile
    global COMPILING
    COMPILING = True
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
        built.update({"kind": "romfs", "entryPoint": "romfs", "compiledFrom": {"file": pkg.name, "sha256": digest}})
        write_manifest(out, built)
        for n, step in enumerate(recipe["steps"], 1):
            print("[%d/%d] %s" % (n, len(recipe["steps"]), step["do"]))
            if step["do"] == "code build":
                if (src / "code" / "src").is_dir():
                    shutil.copytree(src / "code" / "src", out / "code" / "src")
                    rc = main(["code", "build", str(out)])
                elif (src / "plugin.dll").is_file():
                    shutil.copyfile(src / "plugin.dll", out / "plugin.dll")
                    rc = 0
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
                rc = main(argv)
            if rc not in (0, None):
                print("  (this step changed nothing)")
        romfs_dir, dll = (out / "romfs").is_dir(), (out / "plugin.dll").is_file()
        built = read_manifest(out)
        built["kind"] = "mixed" if romfs_dir and dll else "native" if dll else "romfs"
        built["entryPoint"] = "plugin.dll" if dll else "romfs"
        if not romfs_dir and not dll:
            raise SystemExit("The recipe built nothing.")
        write_manifest(out, built)
        for extra in PACK_EXTRA:
            if (src / extra).is_file() and not (out / extra).exists():
                shutil.copyfile(src / extra, out / extra)
        shutil.rmtree(out / "code" / "obj", ignore_errors=True)
        into.mkdir(parents=True, exist_ok=True)
        if final.exists():
            shutil.rmtree(final)
        shutil.move(str(out), str(final))
        print("Built %s (%s%s) into %s." % (m["name"], built["kind"], ", runs code" if dll else "", final))
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- merging mods that change the same game file
# LTDLauncher stages the chosen mods side by side (<stage>\<id>\romfs\...). Where two mods hold the same file, merge-stage
# combines them against the game's own copy: tables row by row and field by field, other BYML key by key, message
# archives label by label, packs member by member. It refuses only a real clash: two mods setting the same field / label /
# member to different values. The merged file goes to the first mod (in the stage's order), the others' copies are removed,
# and every mod's size table gets the merged file's entry.
class MergeClash(Exception):
    pass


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


def merge_byml_roots(base, roots, names):
    """Merged BYML root of several mods' versions of one file."""
    table = isinstance(base, list) and base and all(isinstance(r, dict) and "__RowId" in r for r in base)
    if table and all(isinstance(r, list) and all(isinstance(x, dict) and "__RowId" in x for x in r) for r in roots):
        rows = {r["__RowId"]: r for r in base}
        order = [r["__RowId"] for r in base]
        changes, added, removed, owners = {}, {}, set(), {}
        for root, name in zip(roots, names):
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
        out += [new for new, _ in added.values()]
        out.sort(key=lambda r: r["__RowId"].encode())
        return out
    acc, owners = {}, {}
    if not isinstance(base, dict):
        firsts = [r for r in roots if r != base]
        if len({bymljson.dumps(r) for r in firsts}) > 1:
            raise MergeClash("the whole file differs in %s" % " and ".join(n for r, n in zip(roots, names) if r != base))
        return firsts[0] if firsts else base
    for root, name in zip(roots, names):
        _overlay(acc, minimal_patch(base, root), "$", name, owners)
    return bymljson.merge(base, acc)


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
            else:
                raise MergeClash("%s :: %s: changed by %s" % (rel, name, " and ".join(n for _, n in diff)))
        out = s.build()
    elif base[:2] in (b"BY", b"YB"):
        doc = byml.Document.parse(base)
        doc.root = merge_byml_roots(doc.root, [byml.Document.parse(r).root for r in raw], names)
        out = doc.build()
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
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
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
    b.add_argument("dir"); b.add_argument("--mod", required=True); b.add_argument("--lang", default="USen")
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

    tex = top.add_parser("tex", help="textures (BNTX in Tex/ and the layout archives)").add_subparsers(dest="cmd", required=True)
    tf = tex.add_parser("find", help="texture files and layout textures whose name contains a text")
    tf.add_argument("text"); tf.add_argument("--limit", type=int, default=40); tf.set_defaults(fn=cmd_tex_find)
    ti = tex.add_parser("info", help="the textures in some files: size, format, mips")
    ti.add_argument("pattern"); ti.set_defaults(fn=cmd_tex_info)
    te = tex.add_parser("export", help="textures as PNG (as the game samples them)")
    te.add_argument("pattern", help="romfs path or pattern, e.g. 'Layout/Balloon_Icon_00*'"); te.add_argument("--out", required=True)
    te.add_argument("--max", type=int, default=100)
    te.add_argument("--mod", help="also (and first) the texture files of this mod, e.g. the copies ltdkit place look made")
    te.set_defaults(fn=cmd_tex_export)
    tb = tex.add_parser("build", help="build a romfs mod from edited PNGs")
    tb.add_argument("dir"); tb.add_argument("--mod", required=True)
    tb.add_argument("--id"); tb.add_argument("--name"); tb.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    tb.set_defaults(fn=cmd_tex_build)

    mi = top.add_parser("mii", help="the Miis of a save (Mii.sav): list, export, import, duplicate").add_subparsers(dest="cmd", required=True)
    for name, fn, hlp in (("list", cmd_mii_list, "the Miis of a save"), ("export", cmd_mii_export, "one Mii as a .ltdmii file"),
                          ("import", cmd_mii_import, "a .ltdmii file into a free slot"), ("duplicate", cmd_mii_duplicate, "copy a Mii into a free slot")):
        sp = mi.add_parser(name, help=hlp)
        sp.add_argument("--profile", required=True, help="the profile folder (holding save\\Mii.sav)")
        if name == "list": sp.add_argument("--json", action="store_true")
        if name in ("export", "duplicate"): sp.add_argument("slot", type=int)
        if name == "export": sp.add_argument("--out", required=True)
        if name == "import": sp.add_argument("file"); sp.add_argument("--slot", type=int)
        if name == "duplicate": sp.add_argument("--to", type=int)
        sp.set_defaults(fn=fn)
    ml = mi.add_parser("look", help="a Mii's look, field by field (parts, colours, sliders)")
    ml.add_argument("slot", type=int); ml.add_argument("--profile", required=True); ml.add_argument("--json", action="store_true"); ml.set_defaults(fn=cmd_mii_look)
    ms = mi.add_parser("set", help="change a Mii's look: FIELD=VALUE ... (mii look lists the fields; backs the save up first)")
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
    plc.add_argument("--id"); plc.add_argument("--name"); plc.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    plc.set_defaults(fn=cmd_place_clone)
    plk = pl.add_parser("look", help="give a cloned place its own copy of the model and textures, to paint without changing the original")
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

    fo = top.add_parser("font", help="the game's fonts").add_subparsers(dest="cmd", required=True)
    fe = fo.add_parser("export", help="the game's fonts as plain .otf / .ttf files")
    fe.add_argument("--out", required=True); fe.add_argument("--match", help="file name pattern, e.g. 'ninP_Seurat*'")
    fe.set_defaults(fn=cmd_font_export)

    snd = top.add_parser("sound", help="streamed sounds (BWAV: music, ambience)").add_subparsers(dest="cmd", required=True)
    sl = snd.add_parser("list", help="the stream files: length, channels, rate, loop")
    sl.add_argument("--match", help="name pattern, e.g. 'BGM_*'"); sl.set_defaults(fn=cmd_sound_list)
    se = snd.add_parser("export", help="stream files as WAV")
    se.add_argument("pattern"); se.add_argument("--out", required=True); se.add_argument("--max", type=int, default=20)
    se.set_defaults(fn=cmd_sound_export)
    sb = snd.add_parser("build", help="build a romfs mod from replacement WAVs")
    sb.add_argument("dir"); sb.add_argument("--mod", required=True)
    sb.add_argument("--loop", nargs=2, metavar=("START", "END"), help="loop points in seconds (default: the whole track, when the game's file loops)")
    sb.add_argument("--id"); sb.add_argument("--name"); sb.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    sb.set_defaults(fn=cmd_sound_build)

    co = top.add_parser("code", help="code mods: a DLL that hooks and changes the game's own code").add_subparsers(dest="cmd", required=True)
    cn = co.add_parser("new", help="start a code mod (or add a source file to a mod): code/src/<name>.c from a template")
    cn.add_argument("--mod", required=True); cn.add_argument("--file", help="the source file's name (default: the mod id)")
    cn.add_argument("--id"); cn.add_argument("--name"); cn.add_argument("--game-version", default="1.0.0", choices=["1.0.0", "1.0.4"])
    cn.set_defaults(fn=cmd_code_new)
    cb = co.add_parser("build", help="compile code/src/*.c into the mod's plugin.dll with the port's LLVM (no Visual Studio needed)")
    cb.add_argument("mod"); cb.set_defaults(fn=cmd_code_build)

    fd = top.add_parser("food", help="the game's foods (RSDB FoodParam)").add_subparsers(dest="cmd", required=True)
    fl = fd.add_parser("list", help="foods: key, English name, price")
    fl.add_argument("--match", help="key or name pattern, e.g. '*tofu*'"); fl.set_defaults(fn=cmd_food_list)
    sh = top.add_parser("shop", help="the supermarket").add_subparsers(dest="cmd", required=True)
    ss = sh.add_parser("specials", help="today's four daily specials of an island (Player.sav); --set changes them (backs the save up first)")
    ss.add_argument("--profile", required=True, help="the profile folder (holding save\\Player.sav)")
    ss.add_argument("--set", nargs="+", metavar="FOOD", help="four foods, by key or English name (ltdkit food list)")
    ss.set_defaults(fn=cmd_shop_specials)

    mg = top.add_parser("merge-stage", help="(LTDLauncher) combine the staged mods that change the same game file")
    mg.add_argument("stage", help="the staged folder: one sub-folder per mod, each with its romfs"); mg.set_defaults(fn=cmd_merge_stage)

    pk = top.add_parser("pack", help="make a .ltdlmod (the mod's own changes + recipe.json) from a mod's source folder")
    pk.add_argument("source"); pk.add_argument("--out", help="the .ltdlmod file (default: <id>-<version>.ltdlmod beside the folder)")
    pk.add_argument("--with-dll", action="store_true", help="also carry the built plugin.dll (default: code ships as source and is compiled on install)")
    pk.set_defaults(fn=cmd_pack)
    cp = top.add_parser("compile", help="build a .ltdlmod into a mod folder against this PC's game dump (what LTDLauncher's install does)")
    cp.add_argument("file"); cp.add_argument("--into", required=True, help="the mods folder (LTDLauncher: mod-kit)")
    cp.add_argument("--force", action="store_true", help="replace a mod folder of the same id that was not built from a .ltdlmod")
    cp.set_defaults(fn=cmd_compile)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
