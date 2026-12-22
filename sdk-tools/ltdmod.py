#!/usr/bin/env python3
"""Local authoring CLI for LTDLauncher. Validation never executes native code."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import sys
import zipfile

IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){1,3}(?:[-+][A-Za-z0-9.-]{1,24})?\Z")
RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])\Z", re.I)
INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
SUPPORTED = {"1.0.0", "1.0.4"}
FIELDS = {"id", "name", "version", "gameVersion", "kind", "entryPoint"}
KINDS = {"native": "plugin.dll", "romfs": "romfs", "mixed": "plugin.dll"}
LIMIT_FILE = 64 * 1024**2
LIMIT_TOTAL = 256 * 1024**2
BLOCKED = {".key", ".keys", ".pem", ".pfx", ".nsp", ".xci", ".nca", ".nro",
           ".nso", ".npdm", ".ncz", ".nsz", ".xcz", ".sav", ".rom", ".iso",
           ".elf", ".exe", ".dll", ".sys", ".bat", ".cmd", ".ps1", ".lnk", ".zip",
           ".7z", ".rar", ".py", ".js", ".msi"}
BAD_DIRS = {"exefs", ".git", "__pycache__"}


class Invalid(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Invalid(message)


def component(name):
    require(bool(name) and name not in {".", ".."} and len(name) <= 100
            and not INVALID.search(name) and not name.endswith((" ", "."))
            and not RESERVED.fullmatch(name.split(".", 1)[0])
            and name.casefold() not in BAD_DIRS, f"Unsafe path component: {name!r}")


def ident(value, what="identifier"):
    require(isinstance(value, str) and bool(IDENT.fullmatch(value)), f"Invalid {what}")
    component(value)
    return value


def label(value, what, limit=128):
    require(isinstance(value, str) and 1 <= len(value.strip()) <= limit
            and not any(ord(c) < 32 or ord(c) == 127 for c in value),
            f"Invalid {what}")
    return value


def checked(path):
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode)
            and not getattr(info, "st_file_attributes", 0) & 0x400
            and not (stat.S_ISREG(info.st_mode) and info.st_nlink > 1),
            f"Link or reparse point is not allowed: {path.name}")
    return info


def local_path(path):
    full = Path(os.path.abspath(path))
    for p in reversed(full.parents):
        if p.exists():
            checked(p)
    return full


def read_object(path):
    require(stat.S_ISREG(checked(path).st_mode) and path.stat().st_size <= 256 * 1024,
            f"Not a regular JSON file within limit: {path.name}")
    def unique_pairs(pairs):
        value = {}
        for k, v in pairs:
            require(k not in value, f"Duplicate JSON key: {k}")
            value[k] = v
        return value
    try:
        value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_pairs,
                           parse_constant=lambda c: (_ for _ in ()).throw(Invalid(f"Invalid number: {c}")))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise Invalid(f"Invalid UTF-8 JSON in {path.name}: {exc}") from exc
    require(isinstance(value, dict), f"Expected an object in {path.name}")
    return value


def manifest(path):
    m = read_object(path)
    require(set(m) == FIELDS, "mod.json must use the six LTDLauncher fields")
    ident(m["id"], "mod ID")
    label(m["name"], "mod name")
    require(isinstance(m["version"], str) and VERSION.fullmatch(m["version"]), "Invalid version")
    require(isinstance(m["gameVersion"], str) and m["gameVersion"] in SUPPORTED,
            "gameVersion must be 1.0.0 or 1.0.4 (only 1.0.0 live-tested)")
    require(isinstance(m["kind"], str) and m["kind"] in KINDS, "Invalid mod kind")
    require(m["entryPoint"] == KINDS[m["kind"]], "entryPoint does not match kind")
    return m


def verify_dll(path):
    data = path.read_bytes()
    def u16(off):
        return struct.unpack_from("<H", data, off)[0]
    def u32(off):
        return struct.unpack_from("<I", data, off)[0]
    try:
        require(data[:2] == b"MZ", "plugin.dll lacks an MZ signature")
        pe = u32(60)
        require(pe >= 64 and data[pe:pe+4] == b"PE\0\0", "Invalid PE signature")
        opt = pe + 24
        sections, opt_size = u16(pe+6), u16(pe+20)
        require(u16(pe+4) == 0x8664 and u16(pe+22) & 0x2000
                and opt_size >= 120 and u16(opt) == 0x20B and 1 <= sections <= 96,
                "plugin.dll is not a Windows x64 PE32+ DLL")
        require(u32(opt+108) >= 1, "DLL lacks an export directory")
        rva, size = u32(opt+112), u32(opt+116)
        table = opt + opt_size
        require(rva and size >= 40 and table + sections*40 <= len(data),
                "Invalid export data or section table")
        regions = []
        for off in range(table, table + sections*40, 40):
            va, raw_size, raw = u32(off+12), u32(off+16), u32(off+20)
            require(raw + raw_size <= len(data), "PE section points outside file")
            regions.append((va, raw_size, raw))
        def map_rva(address, length):
            for va, raw_size, raw in regions:
                delta = address - va
                if 0 <= delta and delta + length <= raw_size:
                    return raw + delta
            raise Invalid("Export field points outside PE raw sections")
        ex = map_rva(rva, 40)
        nfunc, nnames = u32(ex+20), u32(ex+24)
        require(0 < nfunc <= 8192 and 0 < nnames <= 8192, "Invalid export count")
        fun = map_rva(u32(ex+28), nfunc*4)
        names = map_rva(u32(ex+32), nnames*4)
        ords = map_rva(u32(ex+36), nnames*2)
        for i in range(nnames):
            ptr = u32(names + i*4)
            offset = map_rva(ptr, 14)
            if data[offset:offset+14] == b"tomo_mod_init\0":
                ordinal = u16(ords+i*2)
                require(ordinal < nfunc, "Invalid initializer ordinal")
                fn = u32(fun+ordinal*4)
                require(fn and not rva <= fn < rva+size, "Initializer must not be forwarded")
                map_rva(fn, 1)
                return
        raise Invalid("plugin.dll does not export tomo_mod_init")
    except struct.error as exc:
        raise Invalid("Truncated plugin.dll") from exc


def folder(path):
    root = local_path(path)
    require(root.name and stat.S_ISDIR(checked(root).st_mode), "Package directory does not exist")
    m = manifest(root / "mod.json")
    expect = {"mod.json"}
    if m["kind"] in {"native", "mixed"}:
        expect.add("plugin.dll")
    if m["kind"] in {"romfs", "mixed"}:
        expect.add("romfs")
    require({p.name for p in root.iterdir()} == expect,
            "Deploy folder must contain exactly mod.json plus the payload for its kind")
    files, paths, total = {"mod.json": root / "mod.json"}, set(), (root / "mod.json").stat().st_size
    if "plugin.dll" in expect:
        dll = root / "plugin.dll"
        info = checked(dll)
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= LIMIT_FILE, "Invalid DLL size/type")
        verify_dll(dll)
        files["plugin.dll"] = dll
        total += info.st_size
    if "romfs" in expect:
        romfs = root / "romfs"
        require(stat.S_ISDIR(checked(romfs).st_mode), "romfs is not a directory")
        stack = [(romfs, PurePosixPath(), 0)]
        while stack:
            here, prefix, depth = stack.pop()
            require(depth <= 16, "Too many directory levels")
            for p in here.iterdir():
                component(p.name)
                rel = prefix / p.name
                key = str(rel).casefold()
                require(key not in paths, f"Windows case-insensitive path collision: {rel}")
                paths.add(key)
                require(len(paths) <= 4096 and len(str(rel)) <= 180, "Package path/count limit exceeded")
                info = checked(p)
                require(p.suffix.casefold() not in BLOCKED, f"Blocked asset type: {rel}")
                if stat.S_ISDIR(info.st_mode):
                    stack.append((p, rel, depth+1))
                else:
                    require(stat.S_ISREG(info.st_mode) and info.st_size <= LIMIT_FILE,
                            f"Nonregular or oversized file: {rel}")
                    total += info.st_size
                    require(total <= LIMIT_TOTAL, "Package exceeds total size limit")
                    files[f"romfs/{rel}"] = p
        require(any(x.startswith("romfs/") for x in files), "romfs has no files")
    return m, files


def validate_set(folders):
    checked_folders = [folder(p) for p in folders]
    ids, assets = {}, {}
    game = None
    for m, files in checked_folders:
        key = m["id"].casefold()
        require(key not in ids, f"Case-insensitive duplicate mod ID: {m['id']}")
        ids[key] = m["id"]
        game = game or m["gameVersion"]
        require(game == m["gameVersion"], "All packages in an enabled set must target the same game version")
        for f in files:
            if f.startswith("romfs/"):
                parts = f.casefold().split("/")
                key = "/".join(parts)
                require(key not in assets, f"ROMFS file collision: {f} ({assets.get(key)} and {m['id']})")
                for j in range(2, len(parts)):
                    parent = "/".join(parts[:j])
                    require(parent not in assets, f"ROMFS file/directory collision: {f}")
                require(not any(x.startswith(key + "/") for x in assets),
                        f"ROMFS file/directory collision: {f}")
                assets[key] = m["id"]
    return checked_folders


def check_prototype(path):
    p = read_object(local_path(path))
    require(set(p) == {"schema", "dialogue", "items", "personalities", "voices"}
            and type(p["schema"]) is int and p["schema"] == 1, "Unexpected prototype schema")
    for category in ("dialogue", "items", "personalities", "voices"):
        rows = p[category]
        require(isinstance(rows, list) and len(rows) <= 1024, f"Invalid {category} list")
        seen = set()
        for row in rows:
            require(isinstance(row, dict), f"Expected an object in {category}")
            fields = ({"id", "speaker", "event", "startHour", "endHour", "priority", "text"}
                      if category == "dialogue" else {"id", "label", "metadata"})
            require(set(row) == fields, f"Unexpected fields in {category}")
            rid = ident(row["id"])
            require(rid == rid.lower(), f"Prototype IDs must be lowercase: {rid}")
            require(rid not in seen, f"Duplicate {category} ID: {rid}")
            seen.add(rid)
            if category == "dialogue":
                for key in ("speaker", "event"):
                    if row[key] != "*":
                        value = ident(row[key], key)
                        require(value == value.lower(), f"Prototype {key} IDs must be lowercase")
                start, end, priority = row["startHour"], row["endHour"], row["priority"]
                require(type(start) is int and 0 <= start <= 23
                        and type(end) is int and 0 <= end <= 23,
                        "Hour must be an integer from 0 to 23")
                require(type(priority) is int and -1000 <= priority <= 1000, "Invalid priority")
                label(row["text"], "dialogue text", 512)
            else:
                label(row["label"], "content label")
                require(isinstance(row["metadata"], dict), "Metadata must be an object")
    return p


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as file:
        json.dump(value, file, indent=2, allow_nan=False)
        file.write("\n")


def new(args):
    ident(args.id, "mod ID")
    label(args.name, "mod name")
    out = local_path(args.out)
    out.mkdir()
    mod = out / "mod"
    mod.mkdir()
    m = {"id": args.id, "name": args.name, "version": "0.1.0", "gameVersion": args.game,
         "kind": args.kind, "entryPoint": KINDS[args.kind]}
    write_json(mod / "mod.json", m)
    if args.kind in {"native", "mixed"}:
        (out / "plugin.cpp").write_text(
            (Path(__file__).parent / "templates" / "plugin.cpp").read_text(encoding="utf-8")
            .replace("@TEXT_SIZE@", {"1.0.0": "0x25ce6a0u", "1.0.4": "0x256d250u"}[args.game])
            .replace("@GAME_VERSION@", args.game),
            encoding="utf-8")
    if args.kind in {"romfs", "mixed"}:
        (mod / "romfs").mkdir()
    write_json(out / "prototype-content.json",
               read_object(Path(__file__).parent / "examples" / "prototype-content.json"))
    print(f"Created {out.name}/mod plus authoring files; add the real payload before validating")


def pack(args):
    require(args.original_assets, "Confirm all packaged content is yours or redistributable: --original-assets")
    m, files = folder(args.folder)
    root = local_path(args.folder)
    out = local_path(args.out)
    require(out.suffix.casefold() == ".zip" and not out.is_relative_to(root),
            "ZIP output must be outside the deploy source folder")
    created = False
    try:
        with out.open("xb") as target:
            created = True
            with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                for relative, source in sorted(files.items()):
                    info = zipfile.ZipInfo(f"{m['id']}/{relative}", (1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.create_system = 3
                    info.external_attr = 0o100644 << 16
                    archive.writestr(info, source.read_bytes(), compress_type=zipfile.ZIP_DEFLATED,
                                     compresslevel=6)
    except (OSError, ValueError, RuntimeError):
        if created:
            out.unlink(missing_ok=True)
        raise
    print(f"Packed {m['id']}: {len(files)} file(s), {out.stat().st_size} bytes")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    n = sub.add_parser("new", help="create a mod authoring workspace")
    n.add_argument("id")
    n.add_argument("name")
    n.add_argument("--game", choices=sorted(SUPPORTED), default="1.0.0")
    n.add_argument("--kind", choices=sorted(KINDS), default="native")
    n.add_argument("--out", required=True, type=Path)
    v = sub.add_parser("validate", help="lint one or more folders as an enabled set")
    v.add_argument("folders", nargs="+", type=Path)
    p = sub.add_parser("pack", help="emit a deterministic ZIP, without executing mods")
    p.add_argument("folder", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--original-assets", action="store_true", help="attest to redistribution rights")
    d = sub.add_parser("check-prototype", help="lint offline content examples only (not loadable)")
    d.add_argument("file", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == "new":
            new(args)
        elif args.action == "validate":
            checked_folders = validate_set(args.folders)
            for m, fs in checked_folders:
                print(f"OK {m['id']} ({m['kind']}, game {m['gameVersion']}): {len(fs)} file(s)")
            print("Package structure only. Native code trust and runtime compatibility are not certified.")
        elif args.action == "pack":
            pack(args)
        else:
            q = check_prototype(args.file)
            print("Prototype only: " + ", ".join(f"{len(q[k])} {k}" for k in
                                                   ("dialogue", "items", "personalities", "voices")))
        return 0
    except (OSError, Invalid) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
