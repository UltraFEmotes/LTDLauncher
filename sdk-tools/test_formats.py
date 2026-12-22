#!/usr/bin/env python3
"""Tests of ltdformats and the ltdkit text commands. The synthetic part needs no game data; with --romfs (or the project's
dump) every message archive of every language is also checked for byte-identical round trips. Writes only to a temp folder.

    native-test\\upstream\\deps\\python\\python.exe sdk-tools\\test_formats.py [--romfs <dumped romfs>]
"""
import argparse
import glob
import os
from pathlib import Path
import struct
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ltdformats import zs, sarc, msbt, msbp, byml, bymljson, restbl, bntx, texenc, ltdtex, bwav, ainb  # noqa: E402
import ltdkit  # noqa: E402

PASSED = 0


def check(cond, label):
    global PASSED
    if not cond:
        raise SystemExit("FAIL: " + label)
    PASSED += 1
    print("PASS: " + label)


def section(magic, body):
    out = magic.encode() + struct.pack("<I", len(body)) + b"\0" * 8 + body
    return out + b"\xab" * (-len(out) % 16)


def make_msbt(entries):
    """A small UTF-16 MSBT: LBL1 (one bucket per label) and TXT2; entries = [(label, raw TXT2 string bytes)]."""
    nb = len(entries)
    labels = bytearray(struct.pack("<I", nb))
    blobs, off = [], 4 + 8 * nb
    for i, (label, _) in enumerate(entries):
        rec = bytes([len(label)]) + label.encode() + struct.pack("<I", i)
        labels += struct.pack("<II", 1, off)
        blobs.append(rec)
        off += len(rec)
    labels += b"".join(blobs)
    strings = [raw for _, raw in entries]
    offs, pos = [], 4 + 4 * len(strings)
    for s in strings:
        offs.append(pos)
        pos += len(s)
    txt2 = struct.pack("<I%dI" % len(strings), len(strings), *offs) + b"".join(strings)
    body = section("LBL1", bytes(labels)) + section("TXT2", txt2)
    head = bytearray(b"MsgStdBn" + struct.pack("<HHBBHHI", 0xFEFF, 0, 1, 3, 2, 0, 0x20 + len(body)) + b"\0" * 10)
    return bytes(head) + body


def synthetic():
    tag = struct.pack("<HHHH", 0x0E, 0, 3, 2) + b"\x00\x00"           # {{0.3:0000}} colour on
    end = struct.pack("<HHH", 0x0F, 0, 3)                             # {{/0.3}}
    raw1 = "Hello ".encode("utf-16-le") + tag + "island".encode("utf-16-le") + end + "!\n".encode("utf-16-le") + b"\0\0"
    raw2 = "{a} \U0001F33A".encode("utf-16-le") + struct.pack("<H", 0x09) + b"\0\0"
    data = make_msbt([("Greeting", raw1), ("Odd", raw2)])
    m = msbt.Msbt.parse(data)
    check(m.label_of(0) == "Greeting" and m.index_of("Odd") == 1, "MSBT labels read from LBL1")
    check(m.texts[0] == "Hello {{0.3:0000}}island{{/0.3}}!\n", "tags become {{g.t:hex}} / {{/g.t}} tokens, newlines stay")
    check(m.texts[1] == "{{U+007B}}a} \U0001F33A{{U+0009}}", "a literal '{', a surrogate pair and a control code survive")
    check(all(msbt.encode(t) == r for t, r in zip(m.texts, m.raw_texts)), "every string encodes back to its exact bytes")
    check(m.build() == data, "an unchanged MSBT rebuilds byte for byte")
    check(m.set_text(0, "Bye {{0.3:0000}}friend{{/0.3}}!") and not m.set_text(1, m.texts[1]), "set_text reports only real changes")
    again = msbt.Msbt.parse(m.build())
    check(again.texts[0] == "Bye {{0.3:0000}}friend{{/0.3}}!" and again.texts[1] == m.texts[1], "a changed text survives a rebuild and re-parse")
    for bad in ("an {{oops}} token", "a lone { brace"):
        try:
            msbt.encode(bad)
            check(False, "bad text refused: " + bad)
        except ValueError:
            check(True, "bad text refused: " + bad)

    names = {(0, 3): "Color", (0, 4): "PageBreak"}
    named = msbt.Msbt.parse(data, names)
    check(named.texts[0] == "Hello {{Color:0000}}island{{/Color}}!\n" and named.build() == data, "tags by name: shown as {{Color:0000}} / {{/Color}}, rebuilt exactly")
    check(msbt.encode("A{{PageBreak}}B{{0.4}}C", names) == msbt.encode("A{{0.4}}B{{PageBreak}}C", names), "a tag name and its number encode the same")
    try:
        msbt.encode("{{NoSuchTag}}", names)
        check(False, "an unknown tag name is refused")
    except ValueError:
        check(True, "an unknown tag name is refused")

    s = sarc.Sarc()
    s.files = [[n, b, 8] for n, b in sorted([("A/one.msbt", data), ("B/two.bin", b"xyz")], key=lambda f: sarc.name_hash(f[0]))]
    built = s.build()
    s2 = sarc.Sarc.parse(built)
    check(s2.names() == s.names() and s2.get("A/one.msbt") == data and s2.build() == built, "SARC builds, parses and rebuilds identically")
    s2.set("B/two.bin", b"a longer payload")
    check(sarc.Sarc.parse(s2.build()).get("B/two.bin") == b"a longer payload", "a replaced SARC file is read back")
    check(zs.decompress(zs.compress(built)) == built, "zstd round trip")

    text = ltdkit.to_text(m, "USen", "A/one.msbt")
    check(dict(ltdkit.from_text(text)) == {ltdkit_label: t for ltdkit_label, t in zip(["Greeting", "Odd"], m.texts)},
          "the .txt form reads back to the same labels and texts")
    weird = msbt.Msbt.parse(make_msbt([("L", "@home\n\\path\n# not a comment".encode("utf-16-le") + b"\0\0")]))
    check(ltdkit.from_text(ltdkit.to_text(weird, "USen", "x"))[0][1] == weird.texts[0], "lines starting with @, \\ or # are escaped and restored")


def synthetic_data():
    root = {"Int": -5, "Float": 0.1, "Bool": True, "Str": "hi", "Null": None, "U": byml.U32(4000000000), "L": byml.S64(-2 ** 40),
            "UL": byml.U64(2 ** 63), "D": byml.F64(0.1), "Bin": byml.Binary(b"\x01\x02", 0), "File": byml.Binary(b"abc", 16),
            "List": [1, 2.5, "x", [], {}], "Same": [{"a": 1}, {"a": 1}],
            "Hash": byml.HashDict({0xDEADBEEF: 1, 7: "s"}, 32), "!odd": 1}
    root["Float"] = bymljson.loads("0.1")
    for big in (False, True):
        for share in (True, False):
            data = byml.build(root, 7, big, share)
            doc = byml.Document.parse(data)
            check(doc.root == root and doc.big_endian == big and doc.build() == data,
                  "BYML %s-endian%s: every type round-trips and rebuilds identically" % ("big" if big else "little", "" if share else " (unshared)"))
    text = bymljson.dumps(root)
    check(bymljson.loads(text) == root and '"!!odd"' in text and '"!u32": 4000000000' in text and '"Float": 0.1' in text,
          "JSON form keeps every type, escapes '!' keys and writes floats shortly")
    patched = bymljson.merge(root, bymljson.loads('{"Int": 9, "Hash": {"!hash32": {"0x00000007": "t"}}, "Str": {"!remove": true}, "New": [1]}'))
    check(patched["Int"] == 9 and patched["Hash"][7] == "t" and patched["Hash"][0xDEADBEEF] == 1 and "Str" not in patched
          and patched["New"] == [1] and root["Int"] == -5, "a partial .json merges key by key, removes on request, leaves the base alone")
    for bad in ('{"X": 3000000000}', '{"X": {"!u32": -1}}', '{"X": 1e39}'):
        try:
            bymljson.loads(bad)
            check(False, "out-of-range value refused: " + bad)
        except ValueError:
            check(True, "out-of-range value refused: " + bad)
    t = restbl.Restbl()
    t.crcs = {5: 10, 1: 20}
    t.names = {"b/x": 3, "a/y": 4}
    t2 = restbl.Restbl.parse(t.build())
    check(t2.crcs == t.crcs and t2.names == t.names and t2.build() == t.build(), "RESTBL round trip")
    t2.set("a/y.zs", 9)
    t2.set("Some/File.bgyml", 77)
    check(t2.get("a/y") == 9 and t2.get("Some/File.bgyml.zs") == 77 and t2.get("Some/File.bgyml") == 77, "RESTBL lookup by path, '.zs' dropped")
    for n in (0, 5, 1 << 17, (1 << 17) + 3):
        payload = bytes(range(256)) * (n // 256) + b"z" * (n % 256)
        check(zs.decompress(zs.store(payload)) == payload, "uncompressed zstd frame of %d bytes reads back" % n)


def synthetic_textures():
    import math
    import random
    rnd = random.Random(5)
    w, h = 36, 30
    img = bytearray()
    for y in range(h):
        for x in range(w):
            img += bytes((x * 7 % 256, y * 8 % 256, (x * y) % 256, 255 if x < 18 else 128 + y))
    smooth = bytearray()
    for y in range(h):
        for x in range(w):
            smooth += bytes((int(128 + 100 * math.sin(x / 6)), int(128 + 100 * math.cos(y / 5)), (x + y) * 3, 255))
    for name, nvn, chans, need in (("ASTC 6x6 sRGB", 0x8B, 4, 26), ("ASTC 4x4", 0x79, 4, 26), ("ASTC 6x5", 0x7C, 4, 26),      # (a hard synthetic pattern; game textures: 42-48 dB)
                                   ("BC1", 0x42, 3, 30), ("BC3", 0x44, 4, 30), ("BC4", 0x49, 1, 40), ("BC5 signed", 0x4C, 2, 40)):
        src = smooth if nvn != 0x44 else bytes(v if i % 4 != 3 else 100 + (i // 4) // w * 4 for i, v in enumerate(smooth))
        enc = texenc.encode(nvn, bytes(src), w, h)
        back = ltdtex.to_rgba8(nvn, enc, w, h)
        f = ltdtex.fmt(nvn)
        if f.snorm:      # compare in the exported (0..255) form both ways
            ref = bytes(src)
            se = sum((back[i + c] - ref[i + c]) ** 2 for i in range(0, len(ref), 4) for c in range(chans))
        else:
            se = sum((back[i + c] - src[i + c]) ** 2 for i in range(0, len(src), 4) for c in range(chans))
        mse = se / (w * h * chans)
        psnr = 99 if mse == 0 else 10 * math.log10(255 * 255 / mse)
        magenta = f.codec == 8 and any(back[i:i + 4] == b"\xff\x00\xff\xff" for i in range(0, len(back), 4))
        check(len(enc) == ((w + f.bw - 1) // f.bw) * ((h + f.bh - 1) // f.bh) * f.bpb and psnr >= need and not magenta,
              "%s encoder: the port's decoder reads it back at %.1f dB, no invalid blocks" % (name, psnr))
    flat = bytes((10, 200, 30, 255)) * (w * h)
    check(ltdtex.to_rgba8(0x7D, texenc.encode(0x7D, flat, w, h), w, h) == flat, "ASTC uniform blocks (void extent) decode exactly")
    check(bntx.unapply_mapping(bntx.apply_mapping(bytes(range(8)), (2, 2, 2, 1)), (2, 2, 2, 1))[0::4] == bytes([0, 4])
          and bntx.apply_mapping(bytes([9, 0, 0, 0]), (1, 1, 1, 2)) == bytes([255, 255, 255, 9]), "channel mappings apply and invert")


def synthetic_sound():
    import array
    import math
    n = 48000 * 2 + 5                                     # not a whole number of frames
    tone = array.array("h", (int(9000 * math.sin(2 * math.pi * 440 * i / 48000) + 3000 * math.sin(2 * math.pi * 1250 * i / 48000)) for i in range(n)))
    fake = bytearray(b"BWAV" + bytes([0xFF, 0xFE]) + (1).to_bytes(2, "little") + (0x1234).to_bytes(4, "little") + b"\0\0" + (2).to_bytes(2, "little"))
    for pan in (0, 1):
        fake += (1).to_bytes(2, "little") + pan.to_bytes(2, "little") + (48000).to_bytes(4, "little") + bytes(0x4C - 8)
    fake[0x10 + 0x38:0x10 + 0x3C] = (1).to_bytes(4, "little")           # the original loops
    orig = bwav.Bwav.parse(bytes(fake))
    out = bwav.with_adpcm(orig, [tone, tone], 48000, (14 * 1000 + 3, n))
    b = bwav.Bwav.parse(out)
    back = b.decode()
    sig = sum(v * v for v in tone)
    err = sum((x - y) ** 2 for x, y in zip(tone, back[0]))
    snr = 10 * math.log10(sig / err)
    check(snr > 30 and back[0] == back[1], "DSP-ADPCM encoder: a two-tone signal reads back at %.1f dB" % snr)
    c = b.channels[0]
    frames = (n // 14) * 8 + 1 + (n % 14 + 1) // 2
    check(c.offset == 0xC0 and b.channels[1].offset == 0xC0 + frames + (-(0xC0 + frames) % 0x40) and len(out) == b.channels[1].offset + frames,
          "BWAV layout: data at 0xC0, channels 0x40-aligned, the last frame cut to its nibbles")
    check(c.loop_flag == 1 and c.loop_start == 14003 and c.loop_end == n and c.ps == out[c.offset + 1000 * 8]
          and (c.hist1, c.hist2) == (back[0][14002], back[0][14001]) and b.crc == 0x1234 and [x.pan for x in b.channels] == [0, 1],
          "BWAV loop context, pans and CRC field written as the game's files hold them")


def ltdlmod_patches():
    """.ltdlmod: a mod's edits reduced to patches, and laid back over the base they came from."""
    base = {"A": 1, "B": {"x": 2, "y": 3}, "L": [1, 2], "Gone": "z"}
    new = {"A": 1, "B": {"x": 2, "y": 4}, "L": [1, 2, 3], "New": True}
    patch = ltdkit.minimal_patch(base, new)
    check(patch == {"B": {"y": 4}, "L": [1, 2, 3], "New": True, "Gone": bymljson.REMOVE}, "minimal_patch keeps only what changed (and removals)")
    check(bymljson.merge(base, patch) == new, "the patch laid over the base gives the edit back")
    check('{"!remove": true}' in bymljson.dumps(patch) and bymljson.loads(bymljson.dumps(patch))["Gone"] is bymljson.REMOVE,
          "a removal is written and read back as {\"!remove\": true}")
    rows = [{"__RowId": "a", "N": 1, "T": "x"}, {"__RowId": "b", "N": 2, "T": "y"}, {"__RowId": "c", "N": 3, "T": "z"}]
    edited = [{"__RowId": "a", "N": 5, "T": "x"}, {"__RowId": "b", "N": 2, "T": "y"}, {"__RowId": "d", "N": 2, "T": "q"}]
    spec = ltdkit.rows_patch("RSDB/T.rstbl.byml.zs", rows, edited)
    check(spec["change"] == {"a": {"N": 5}} and spec["remove"] == ["c"], "rows_patch: changed rows as field patches, missing rows removed")
    check(spec["add"] == [{"copy": "b", "set": {"T": "q", "__RowId": "d"}}], "rows_patch: a new row is a copy of the most similar row plus its differences")
    check(ltdkit.step_argv({"do": "place clone", "source": "ObjA", "as": "ObjB", "price": 300}, "/pkg", "/out")
          == ["place", "clone", "ObjA", "--as", "ObjB", "--price", "300", "--mod", "/out"], "a recipe step becomes ltdkit arguments")
    check(ltdkit.step_argv({"do": "ai clone", "behaviour": "B", "as": "N", "for": "O", "say": ["a=b", "c=d"]}, "/pkg", "/out")[5:]
          == ["--for", "O", "--say", "a=b", "--say", "c=d", "--mod", "/out"], "repeatable recipe options repeat")
    for bad in ({"do": "data build", "dir": "../x"}, {"do": "rm -rf"}):
        try:
            with tempfile.TemporaryDirectory() as d:
                Path(d, "recipe.json").write_text('{"steps": [%s]}' % bymljson.dumps(bad), encoding="utf-8")
                ltdkit.read_recipe(d)
            check(False, "an unsafe recipe step is refused: %r" % bad)
        except SystemExit:
            check(True, "an unsafe recipe step is refused: %r" % bad)
    try:
        ltdkit.step_argv({"do": "data build", "dir": "d", "profile": "x"}, "/pkg", "/out")
        check(False, "a recipe cannot point a step at a save profile")
    except SystemExit:
        check(True, "a recipe cannot point a step at a save profile")


def merge_checks():
    """Two mods changing one file: combined against the base, clashes refused."""
    base = [{"__RowId": "a", "N": 1, "T": "x"}, {"__RowId": "b", "N": 2, "T": "y"}]
    m1 = [{"__RowId": "a", "N": 5, "T": "x"}, {"__RowId": "b", "N": 2, "T": "y"}, {"__RowId": "c", "N": 3, "T": "z"}]
    m2 = [{"__RowId": "a", "N": 1, "T": "q"}, {"__RowId": "b", "N": 2, "T": "y"}, {"__RowId": "d", "N": 4, "T": "w"}]
    out = ltdkit.merge_byml_roots(base, [m1, m2], ["one", "two"])
    check([r["__RowId"] for r in out] == ["a", "b", "c", "d"] and out[0] == {"__RowId": "a", "N": 5, "T": "q"},
          "merge: rows added by two mods and different fields of one row changed by each are all kept")
    clash = [{"__RowId": "a", "N": 9, "T": "x"}, {"__RowId": "b", "N": 2, "T": "y"}]
    try:
        ltdkit.merge_byml_roots(base, [m1, clash], ["one", "three"])
        check(False, "merge: one field set to two values is a clash")
    except ltdkit.MergeClash:
        check(True, "merge: one field set to two values is a clash")
    d = ltdkit.merge_byml_roots({"A": 1, "B": 2, "C": {"x": 1}}, [{"A": 7, "B": 2, "C": {"x": 1}}, {"A": 1, "B": 2, "C": {"x": 3}}], ["one", "two"])
    check(d == {"A": 7, "B": 2, "C": {"x": 3}}, "merge: settings files combine key by key")


def real(romfs):
    for path in sorted(glob.glob(os.path.join(romfs, "Mals", "*.sarc.zs"))):
        data = zs.read(path)
        s = sarc.Sarc.parse(data)
        ok = s.build() == data
        names = ltdkit.tag_names(s)
        ok = ok and len(names) > 50
        for name, blob, _ in s.files:
            if name.endswith(".msbt"):
                m = msbt.Msbt.parse(blob)
                n = msbt.Msbt.parse(blob, names)
                ok = ok and m.build() == blob and all(msbt.encode(t) == r for t, r in zip(m.texts, m.raw_texts))
                ok = ok and all(msbt.encode(t, names) == r for t, r in zip(n.texts, n.raw_texts))
        check(ok, "game archive %s: SARC, every MSBT and every string (numeric and named tags) round-trip byte for byte" % os.path.basename(path))
    files = list(ltdkit.byml_files(romfs))
    same = equal = 0
    for rel in files:
        data = zs.read(os.path.join(romfs, rel))
        try:
            doc = byml.Document.parse(data)
        except ValueError:
            continue
        built = doc.build()
        same += built == data
        equal += byml.parse(built)[1] == doc.root and bymljson.loads(bymljson.dumps(doc.root)) == doc.root
    check(same >= 1960 and equal >= len(files) - 1,
          "game BYML files: %d of %d rebuild byte for byte, %d keep every value through rebuild and JSON" % (same, len(files), equal))
    import random
    texfiles = sorted(glob.glob(os.path.join(romfs, "Tex", "*.bntx.zs")))
    sample = random.Random(11).sample(texfiles, min(120, len(texfiles)))
    ok = 0
    for p in sample:
        data = zs.read(p)
        b = bntx.Bntx.parse(data)
        ok += b.build() == data and all(t._layout() is not None for t in b.textures if t.supported())
    check(ok == len(sample), "game textures: %d of %d sampled BNTX files rebuild byte for byte and match the port's layout rules" % (ok, len(sample)))
    with tempfile.TemporaryDirectory() as tmp:
        ltdkit.main(["--romfs", romfs, "tex", "export", "Layout/Common_DialogBase_00*", "--out", tmp + "/t"])
        pngs = glob.glob(tmp + "/t/**/*.png", recursive=True)
        check(len(pngs) == 4, "tex export writes every texture of a layout archive as PNG")
        r = ltdkit.main(["--romfs", romfs, "tex", "build", tmp + "/t", "--mod", tmp + "/tm"])
        check(r == 1 and not os.path.exists(tmp + "/tm"), "unchanged PNGs build no mod")
        from PIL import Image, ImageDraw
        target = [p for p in pngs if "CmnFacePartsBG_00" in p][0]
        im = Image.open(target).convert("RGBA")
        ImageDraw.Draw(im).rectangle([100, 100, 300, 300], fill=(255, 255, 255, 255))
        im.save(target)
        ltdkit.main(["--romfs", romfs, "tex", "build", tmp + "/t", "--mod", tmp + "/tm"])
        built = sarc.Sarc.parse(zs.read(Path(tmp) / "tm/romfs/Layout/Common_DialogBase_00.Nin_NX_NVN.blarc.zs"))
        stock = sarc.Sarc.parse(zs.read(os.path.join(romfs, "Layout/Common_DialogBase_00.Nin_NX_NVN.blarc.zs")))
        nb, sb = bntx.Bntx.parse(built.get("timg/__Combined.bntx")), bntx.Bntx.parse(stock.get("timg/__Combined.bntx"))
        t = nb.get("CmnFacePartsBG_00^r")
        check(t.gfx == sb.get("CmnFacePartsBG_00^r").gfx and t.image().getpixel((200, 200))[0] >= 250
              and all(a.blob == b.blob for a, b in zip(nb.textures, sb.textures) if a.name != t.name)
              and len(built.get("timg/__Combined.bntx")) == len(stock.get("timg/__Combined.bntx")),
              "tex build re-encodes an edited texture in its own format, same size, other textures untouched")
    agree = 0
    names = ("BGM_Ballet_01.bwav", "BGM_FirstBoot_02b.bwav", "BGM_FirstBoot_02a.bwav")
    for name in names:
        b = bwav.Bwav.parse(Path(romfs, "Sound/Resource/Stream", name).read_bytes())
        pcm = b.decode()
        agree += all((c.hist1, c.hist2) == ((x[c.loop_start - 1], x[c.loop_start - 2]) if c.loop_start >= 2 else (c.hist1, c.hist2))
                     and c.ps == b.data[c.offset + (c.loop_start // 14) * 8] for c, x in zip(b.channels, pcm))
    check(agree == len(names), "the DSP-ADPCM decoder reproduces the loop contexts stored in the game's own music files")
    table = restbl.Restbl.parse(zs.read(os.path.join(romfs, ltdkit.RESTBL_PATH)))
    check(table.build() == zs.read(os.path.join(romfs, ltdkit.RESTBL_PATH)) and table.get("Mals/USen.Product.100.sarc.zs"),
          "the game's size table rebuilds identically and lists the text archives")
    with tempfile.TemporaryDirectory() as tmp:
        patch = Path(tmp) / "d" / "Game" / "MarketParam" / "MarketParameter.game__MarketParam.bgyml.json"
        patch.parent.mkdir(parents=True)
        patch.write_text('{"NightPrice": 4321, "Padding": "' + "x" * 5000 + '"}', encoding="utf-8")
        ltdkit.main(["--romfs", romfs, "data", "build", tmp + "/d", "--mod", tmp + "/dm", "--id", "TestData"])
        out = Path(tmp) / "dm" / "romfs"
        built = byml.Document.parse((out / "Game/MarketParam/MarketParameter.game__MarketParam.bgyml").read_bytes()).root
        stock = byml.Document.parse(zs.read(os.path.join(romfs, "Game/MarketParam/MarketParameter.game__MarketParam.bgyml"))).root
        rest = {k: v for k, v in built.items() if k not in ("NightPrice", "Padding")}
        mt = restbl.Restbl.parse(zs.read(out / ltdkit.RESTBL_PATH))
        grew = len((out / "Game/MarketParam/MarketParameter.game__MarketParam.bgyml").read_bytes()) - len(zs.read(os.path.join(romfs, "Game/MarketParam/MarketParameter.game__MarketParam.bgyml")))
        check(built["NightPrice"] == 4321 and rest == {k: v for k, v in stock.items() if k != "NightPrice"},
              "data build from a partial .json changes only the given keys")
        check(mt.get("Game/MarketParam/MarketParameter.game__MarketParam.bgyml") == table.get("Game/MarketParam/MarketParameter.game__MarketParam.bgyml") + grew
              and (out / ltdkit.RESTBL_PATH).read_bytes()[4] == 0xA0, "a grown file raises its size-table entry by the growth, stored uncompressed")
        patch.write_text('{"NightPrice": 4321}', encoding="utf-8")
        ltdkit.main(["--romfs", romfs, "data", "build", tmp + "/d", "--mod", tmp + "/dm"])
        check(not (out / ltdkit.RESTBL_PATH).exists(), "rebuilding without growth removes the mod's size table")
    with tempfile.TemporaryDirectory() as tmp:
        ltdkit.main(["--romfs", romfs, "text", "export", "--out", tmp + "/e", "--match", "LayoutMsg/Tutorial_OpeningMii_00.msbt"])
        f = Path(tmp) / "e" / "USen" / "LayoutMsg" / "Tutorial_OpeningMii_00.msbt.txt"
        f.write_text("@ Welcome_Page_01\nA test line from test_formats.\n", encoding="utf-8", newline="\n")
        ltdkit.main(["--romfs", romfs, "text", "build", tmp + "/e", "--mod", tmp + "/m", "--id", "TestText"])
        built = sarc.Sarc.parse(zs.read(Path(tmp) / "m" / "romfs" / "Mals" / "USen.Product.100.sarc.zs"))
        game = ltdkit.load_archive(romfs, "USen")
        mm = msbt.Msbt.parse(built.get("LayoutMsg/Tutorial_OpeningMii_00.msbt"))
        same_rest = all(built.get(n) == game.get(n) for n in game.names() if n != "LayoutMsg/Tutorial_OpeningMii_00.msbt")
        check(mm.texts[mm.index_of("Welcome_Page_01")] == "A test line from test_formats." and same_rest,
              "text build from a partial file changes that one line and leaves every other file of the archive identical")
        check((Path(tmp) / "m" / "mod.json").is_file(), "text build writes a romfs mod.json")
        g = Path(tmp) / "n" / "USen" / "ReplaceMsg" / "MapObjectObj_Name.msbt.txt"
        g.parent.mkdir(parents=True)
        g.write_text("@ ObjTestNewLabel\nA brand new name\n", encoding="utf-8", newline="\n")
        ltdkit.main(["--romfs", romfs, "text", "build", tmp + "/n", "--mod", tmp + "/nm", "--id", "TestLabel"])
        built = sarc.Sarc.parse(zs.read(Path(tmp) / "nm" / "romfs" / "Mals" / "USen.Product.100.sarc.zs"))
        old = msbt.Msbt.parse(game.get("ReplaceMsg/MapObjectObj_Name.msbt"))
        new = msbt.Msbt.parse(built.get("ReplaceMsg/MapObjectObj_Name.msbt"))
        check(new.texts[new.index_of("ObjTestNewLabel")] == "A brand new name" and new.texts[:len(old.texts)] == old.texts
              and all(new.index_of(l) == i for i, l in old.labels.items()),
              "text build adds a new label (in a file with attribute strings) and keeps every old one")
    with tempfile.TemporaryDirectory() as tmp:
        mod = Path(tmp) / "pm"
        ltdkit.main(["--romfs", romfs, "place", "clone", "ObjDrinkingFountain", "--as", "ObjTestA", "--price", "7", "--mod", str(mod), "--id", "TestPlace"])
        ltdkit.main(["--romfs", romfs, "place", "clone", "ObjDrinkingFountain", "--as", "ObjTestB", "--mod", str(mod)])
        out = mod / "romfs"
        stock = byml.Document.parse(zs.read(os.path.join(romfs, "RSDB/Price.Product.100.rstbl.byml.zs"))).root
        built = byml.Document.parse(zs.read(out / "RSDB/Price.Product.100.rstbl.byml.zs")).root
        ids = [r["__RowId"].encode() for r in built]
        new = {r["__RowId"]: r["Price"] for r in built if r not in stock}
        check(ids == sorted(ids) and all(r in built for r in stock) and new == {
            "Work/Component/Price/ObjTestA.actor__PriceParam.gyml": 7, "Work/Component/Price/ObjTestB.actor__PriceParam.gyml": 1200},
            "place clone adds sorted rows for two clones in one mod, keeps every game row, applies --price")
        pack = sarc.Sarc.parse(zs.read(out / "Pack/Actor/ObjTestA.pack.zs"))
        actor = byml.Document.parse(pack.get("Actor/ObjTestA.actor__ActorParam.bgyml")).root
        refs = [v for v in actor["Components"].values() if isinstance(v, str)]
        check(all("ObjDrinkingFountain" not in n for n in pack.names()) and any("/ObjTestA." in v for v in refs)
              and all(sarc.Sarc.parse(zs.read(out / "Pack/Actor/ObjTestA.pack.zs")).get(n) for n in pack.names()),
              "place clone renames the pack's own files and the paths that point at them")
        mt = restbl.Restbl.parse(zs.read(out / ltdkit.RESTBL_PATH))
        check(mt.get("Pack/Actor/ObjTestA.pack.zs") >= len(zs.read(out / "Pack/Actor/ObjTestA.pack.zs")) + 388,
              "place clone gives the new pack a size-table entry")
        ltdkit.main(["--romfs", romfs, "ai", "clone", "DrinkFountain", "--as", "TestDrink", "--for", "ObjTestA", "--say", "DrinkFoutainAfter=TestAfter",
                     "--anim", "AI_DrinkingFountain_WipeMouth=Common_Touch", "--mod", str(mod)])
        aid = byml.Document.parse(zs.read(out / "RSDB/AIDefine.Product.100.rstbl.byml.zs")).root
        ecs = {r["__RowId"]: r for r in byml.Document.parse(zs.read(out / "RSDB/ExecutionCondition.Product.100.rstbl.byml.zs")).root}
        tree = ainb.Ainb(sarc.Sarc.parse(zs.read(out / "Pack/AI.Product.100.pack.zs")).get("AI/TestDrink.root.ainb"))
        vals = {(n, v) for _, n, v in tree.string_params()}
        tp = byml.Document.parse(sarc.Sarc.parse(zs.read(out / "Pack/Actor/ObjTestA.pack.zs")).get(
            "Component/MapObjectAITargetParam/ObjTestA.actor__MapObjectAITargetParam.bgyml")).root
        check({r["Key"] for r in aid} >= {"TestDrink", "TestDrink_N", "DrinkFountain"}
              and ecs["Work/AIParam/ExecutionCondition/TestDrink.cai__ExecutionCondition.gyml"]["AffordanceLink"]["KeyForMapObjectList"] == ["ObjTestA"]
              and ("MessageLabel", "TestAfter") in vals and ("MessageLabel", "DrinkFoutainAfter") not in vals
              and ("ASName", "AI_DrinkingFountain_WipeMouth") not in vals and tree.name == "TestDrink.root"
              and tp["AIAffordanceKey"][0] == "ObjTestA" and tp["AIAffordanceHash"][0] == ltdkit.murmur3_32(b"ObjTestA")
              and "ObjTestA" in ecs["Work/AIParam/ExecutionCondition/SquirtDrinkingFountain.cai__ExecutionCondition.gyml"]["AffordanceLink"]["KeyForMapObjectList"],
              "ai clone: a behaviour copy for one object, with its own line label and animation, the object answering to its own key")
        ltdkit.main(["--romfs", romfs, "place", "look", "ObjTestA", "--mod", str(mod)])
        newm = ltdkit.look_name("DrinkingFountain", "ObjTestA")
        model = zs.read(out / "Model" / (newm + ".bfres.zs"))
        alb = bntx.Bntx.parse(zs.read(out / "Tex" / (newm + "_Body_Alb.00.bntx.zs")))
        mi = [r for r in byml.Document.parse(zs.read(out / "RSDB/ModelInfo.Product.100.rstbl.byml.zs")).root if "/ObjTestA." in r["__RowId"]][0]
        check(len(newm) == len("DrinkingFountain") and newm.endswith("Fountain") and b"DrinkingFountain" not in model and model.count(newm.encode()) == 25
              and alb.textures[0].name == newm + "_Body_Alb.00" and mi["Fmdb"].endswith("/" + newm + ".fmdb")
              and not (out / "Model" / "DrinkingFountain.bfres.zs").exists(),
              "place look gives a clone its own model and textures (names swapped in place, same length, ending kept), original untouched")
        mt2 = restbl.Restbl.parse(zs.read(out / ltdkit.RESTBL_PATH))
        game_t = restbl.Restbl.parse(zs.read(os.path.join(romfs, ltdkit.RESTBL_PATH)))
        check(mt2.get("Model/%s.bfres.zs" % newm) == game_t.get("Model/DrinkingFountain.bfres.zs")
              and mt2.get("Tex/%s_Body_Alb.00.bntx.zs" % newm) == game_t.get("Tex/DrinkingFountain_Body_Alb.00.bntx.zs"),
              "a copied model or texture takes its original's size-table entry (a model needs 1.03x to 2.77x its file size)")
        try:
            ltdkit.swap_name(b"\x05\x00ABCDE\x00xxABCDEyy", "ABCDE", "VWXYZ")
            check(False, "swap_name refuses an occurrence outside the string pool")
        except ValueError:
            check(True, "swap_name refuses an occurrence outside the string pool")
        aff = byml.Document.parse(zs.read(out / "RSDB/ActorAIAffordance.Product.100.rstbl.byml.zs")).root
        check(any(r["__RowId"].endswith("/ObjTestA.actor__AIAffordanceSetting.gyml") for r in aff),
              "ai clone gives the object's own affordance key its ActorAIAffordance row (without one the game froze while loading)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--romfs")
    ap.add_argument("--synthetic-only", action="store_true")
    a = ap.parse_args()
    synthetic()
    ltdlmod_patches()
    merge_checks()
    synthetic_data()
    synthetic_textures()
    synthetic_sound()
    if not a.synthetic_only:
        try:
            romfs = str(ltdkit.find_romfs(a.romfs))
        except SystemExit:
            romfs = None
        if romfs:
            real(romfs)
        else:
            print("SKIP: no dumped romfs found (the synthetic tests above need none)")
    print("%d checks passed" % PASSED)


if __name__ == "__main__":
    main()
