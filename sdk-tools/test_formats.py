#!/usr/bin/env python3
"""Tests of ltdformats and the ltdkit text commands. The synthetic part needs no game data; with --romfs (or the project's
dump) every message archive of every language is also checked for byte-identical round trips. Writes only to a temp folder.

    native-test\\upstream\\deps\\python\\python.exe sdk-tools\\test_formats.py [--romfs <dumped romfs>]
"""
import argparse
import contextlib
import glob
import io
import json
import zipfile
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ltdformats import ainbtree, talktree, bflyt, bfont, bfres, gltf, rig, walls, zs, sarc, msbt, msbp, byml, bymljson, restbl, bntx, texenc, ltdtex, bwav, opus, bars, ainb, gamedata, miifile, miilook, modsettings, moves  # noqa: E402
import ltdkit  # noqa: E402

PASSED = 0


class Failed(Exception):
    """Not a SystemExit or ValueError: a check inside a try must not pass for the refusal that the try waits for."""


def check(cond, label):
    global PASSED
    if not cond:
        raise Failed("FAIL: " + label)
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
    two = b"".join(bytes((255, 0, 0, 255) if x < 14 else (0, 0, 255, 255)) for y in range(32) for x in range(32))
    for native in (True, False):
        got = ltdtex.to_rgba8(0x79, texenc.encode_astc(two, 32, 32, 4, 4, native=native), 32, 32)
        check(max(abs(p - q) for p, q in zip(got, two)) < 40, "ASTC: an edge from red to blue inside a block stays an edge (%s encoder)" % ("C" if native else "Python"))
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
    check(c.loops and c.loop_start == 14003 and c.loop_end == n and c.ps == out[c.offset + 1000 * 8]
          and (c.hist1, c.hist2) == (back[0][14002], back[0][14001]) and b.crc == 0x1234 and [x.pan for x in b.channels] == [0, 1],
          "BWAV loop context, pans and CRC field written as the game's files hold them")


def synthetic_opus():
    """Packed music: what comes back is as long, as loud and loops where the original did; damaged files are refused."""
    import array
    n = 48000 * 2 + 777
    left, right = (array.array("h", (int(9000 * math.sin(2 * math.pi * hz * i / 48000)) for i in range(n))) for hz in (440, 660))
    for chans in ([left], [left, right]):
        for loop in (None, (14003, n), (100, 48000)):
            data = opus.write(chans, loop)
            back, where = opus.read(data)
            err = [sum((x - y) ** 2 for x, y in zip(a, b)) for a, b in zip(chans, back)]
            snr = min(10 * math.log10(sum(v * v for v in a) / max(e, 1)) for a, e in zip(chans, err))
            check(len(back) == len(chans) and all(len(c) == n for c in back) and where == loop and snr > 15 and len(data) < n * 2 * len(chans) / 5,
                  "packed music: %d channel(s), loop %s, comes back at %.0f dB from %d of %d KB" % (len(chans), loop, snr, len(data) >> 10, n * 2 * len(chans) >> 10))
    refused = 0
    bad = (b"", b"RIFF" + bytes(60), data[:40], data[:len(data) // 2], data.replace(b"OpusHead", b"OpusXead"), data.replace(b"LOOPEND=48000", b"LOOPEND=98000"), data.replace(b"LOOPSTART=100", b"LOOPSTART=abc"))
    for one in bad:
        try:
            opus.read(one)
        except ValueError:
            refused += 1
    check(refused == len(bad), "packed music: %d damaged files are refused with a reason" % refused)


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
    screens, page = [{"Name": "A", "Class": "x"}, {"Name": "M", "Class": "x"}], lambda n: {"Name": n, "Class": "UICommonScreen"}
    both = ltdkit.merge_byml_roots(screens, [[screens[0], page("B"), screens[1]], screens + [page("Z")]], ["one", "two"])
    check([r["Name"] for r in both] == ["A", "B", "M", "Z"], "merge: two mods with a page each")
    try:
        ltdkit.merge_byml_roots(screens, [screens + [page("Z")], screens + [{"Name": "Z", "Class": "y"}]], ["one", "two"])
        raise Failed("FAIL: merge: two different pages with one name")
    except ltdkit.MergeClash:
        check(True, "merge: two different pages with one name are refused")
    d = ltdkit.merge_byml_roots({"A": 1, "B": 2, "C": {"x": 1}}, [{"A": 7, "B": 2, "C": {"x": 1}}, {"A": 1, "B": 2, "C": {"x": 3}}], ["one", "two"])
    check(d == {"A": 7, "B": 2, "C": {"x": 3}}, "merge: settings files combine key by key")


def mod_settings_checks():
    """settings.json: the same cases as in the launcher's tests (launcher/tests/Program.cs)."""
    good = '{"settings":[{"id":"weather","type":"multi","name":"Weather","options":["Rain","Snow","Fog"],"default":["Fog","Snow"]},{"id":"when","type":"choice","options":["Day","Night"]},{"id":"amount","type":"slider","min":-5,"max":10,"step":4,"default":3},{"id":"sound","type":"toggle","default":true},{"id":"sky","type":"color","default":"#8fb8d8"},{"id":"say","type":"text","max":5,"default":"Hi"}]}'
    s = modsettings.parse(good)
    check(modsettings.values_text(s, {}) == "weather=Snow|Fog\nwhen=Day\namount=3\nsound=on\nsky=#8FB8D8\nsay=Hi\n" and [x["name"] for x in s][:2] == ["Weather", "when"], "mod settings: the defaults, in the author's words")
    check(modsettings.values_text(s, dict([('weather', 'Fog|Rain'), ('when', 'Never'), ('amount', '99'), ('sound', 'off'), ('sky', '#zz0000'), ('say', ' a\nb=c|d ')])) == "weather=Rain|Fog\nwhen=Day\namount=10\nsound=off\nsky=#8FB8D8\nsay=a b=c\n", "mod settings: a choice that does not fit gives the default, one text stays one line")
    bad = ['{"settings":[]}',
           '{"settings":[{"id":"a b","type":"toggle"}]}',
           '{"settings":[{"id":"a","type":"toggle"},{"id":"A","type":"toggle"}]}',
           '{"settings":[{"id":"a","type":"wheel"}]}',
           '{"settings":[{"id":"a","type":"choice","options":["x"]}]}',
           '{"settings":[{"id":"a","type":"choice","options":["x","y"],"default":"z"}]}',
           '{"settings":[{"id":"a","type":"multi","options":["x|y"]}]}',
           '{"settings":[{"id":"a","type":"slider","min":5,"max":5}]}',
           '{"settings":[{"id":"a","type":"slider","min":0,"max":10,"step":3,"default":4}]}',
           '{"settings":[{"id":"a","type":"slider","max":1.5}]}',
           '{"settings":[{"id":"a","type":"text","max":3,"default":"long"}]}',
           '{"settings":[{"id":"a","type":"color","default":"red"}]}',
           '{"settings":[{"id":"a","type":"toggle","default":"yes"}]}',
           '[1]',
           'nope']
    refused = 0
    for text in bad:
        try:
            modsettings.parse(text)
            print("  taken: " + text)
        except ValueError:
            refused += 1
    check(refused == len(bad), "mod settings: %d wrong files are refused with a reason" % refused)
    check(modsettings.is_ours(good) and not modsettings.is_ours('{"speed": 3}'), "a settings.json of a mod's own kind is left alone")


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
        ltdkit.main(["--romfs", romfs, "place", "clone", "ObjRock", "--as", "ObjTestWithALongName", "--mod", str(mod)])
        inside = [[t.name for t in bntx.Bntx.parse(zs.read(out / "Icon" / (n + ".bntx.zs"))).textures] for n in ("ObjTestA", "ObjTestWithALongName")]
        check(inside == [["ObjTestA"], ["ObjTestWithALongName"]], "place clone gives the shop icon the copy's name inside too, short or long (the game mixes up icons with one name)")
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
        from PIL import Image
        paint = Path(tmp) / "paint" / "Tex" / (newm + "_Body_Alb.00.bntx.zs") / (newm + "_Body_Alb.00.png")
        paint.parent.mkdir(parents=True)
        lo = "Tex/Lo/%s.00.bntx.zs"
        look = lambda root, rel: {t.name: t for t in bntx.Bntx.parse(zs.read(Path(root) / rel)).textures}
        was = look(out, "Tex/%s_Body_Alb.00.bntx.zs" % newm)[newm + "_Body_Alb.00"]
        size = (was.width * 2, was.height) if was.width < 2048 else (was.width // 2, was.height)
        Image.new("RGBA", (12, 8), (200, 30, 30, 255)).save(paint)
        try:
            ltdkit.main(["--romfs", romfs, "tex", "build", str(Path(tmp) / "paint"), "--mod", str(mod)])
            check(False, "tex build refuses a size a texture cannot have")
        except SystemExit as e:
            check("a new size is" in str(e), "tex build refuses a size a texture cannot have")
        Image.new("RGBA", size, (200, 30, 30, 255)).save(paint)
        far = look(out, lo % newm)
        ltdkit.main(["--romfs", romfs, "tex", "build", str(Path(tmp) / "paint"), "--mod", str(mod)])
        big, small = look(out, "Tex/%s_Body_Alb.00.bntx.zs" % newm)[newm + "_Body_Alb.00"], look(out, lo % newm)
        red = lambda t: all(abs(a - b) < 6 for a, b in zip(t.image().resize((1, 1), Image.BOX).getpixel((0, 0)), (200, 30, 30, 255)))
        check((big.width, big.height) == size and red(big), "tex build: a picture of a copy can have another size than the original")
        check(red(small[newm + "_Body_Alb.00"]) and small[newm + "_Body_Alb.00"].width == far[newm + "_Body_Alb.00"].width
              and all(small[n].blob == far[n].blob for n in far if n != newm + "_Body_Alb.00") and not (out / (lo % "DrinkingFountain")).exists(),
              "tex build paints the small version (seen from far away) of a copy's picture too, and only that one")
        mt3 = restbl.Restbl.parse(zs.read(out / ltdkit.RESTBL_PATH))
        check(mt3.get(lo % newm) >= game_t.get(lo % "DrinkingFountain"), "the small version keeps its place in the size table")
        ltdkit.main(["--romfs", romfs, "place", "clone", "FacilityItemShop", "--as", "FacilityTestBare", "--bare", "--mod", str(mod)])
        shop = lambda root, key: {n.split("/")[1]: byml.Document.parse(s.get(n)).root for s in [sarc.Sarc.parse(zs.read(Path(root) / ("Pack/Actor/%s.pack.zs" % key)))]
                                  for n in s.names() if n.startswith(("Component/MapObjectSubActor/", "Component/FacilityItemShopSetting/"))}
        a, b = shop(romfs, "FacilityItemShop"), shop(out, "FacilityTestBare")
        check(len(a["MapObjectSubActor"]["SubActorInfoHash"]) == 8 and b["MapObjectSubActor"]["SubActorInfoHash"] == [] == b["FacilityItemShopSetting"]["SubActorSetHashReplaceItem"]
              and b["FacilityItemShopSetting"]["ActorHashPet"] == a["FacilityItemShopSetting"]["ActorHashPet"], "place clone --bare leaves out the shop's curtains and shelves")
        try:
            ltdkit.swap_name(b"\x05\x00ABCDE\x00xxABCDEyy", "ABCDE", "VWXYZ")
            check(False, "swap_name refuses an occurrence outside the string pool")
        except ValueError:
            check(True, "swap_name refuses an occurrence outside the string pool")
        aff = byml.Document.parse(zs.read(out / "RSDB/ActorAIAffordance.Product.100.rstbl.byml.zs")).root
        check(any(r["__RowId"].endswith("/ObjTestA.actor__AIAffordanceSetting.gyml") for r in aff),
              "ai clone gives the object's own affordance key its ActorAIAffordance row (without one the game froze while loading)")

    with tempfile.TemporaryDirectory() as tmp:
        clothes(romfs, Path(tmp))
        mii_parts(romfs, Path(tmp))
        textures(romfs, Path(tmp))
        sounds(romfs, Path(tmp))
        layouts(romfs, Path(tmp))
    with tempfile.TemporaryDirectory() as tmp:
        new_things(romfs, Path(tmp))
    with tempfile.TemporaryDirectory() as tmp:
        quirks(romfs, Path(tmp))
    with tempfile.TemporaryDirectory() as tmp:
        remembered(romfs, Path(tmp))
    with tempfile.TemporaryDirectory() as tmp:
        remembered_place(romfs, Path(tmp))
    with tempfile.TemporaryDirectory() as tmp:
        holes(romfs, Path(tmp))
    with tempfile.TemporaryDirectory() as tmp:
        thread_values(romfs, Path(tmp))
    with tempfile.TemporaryDirectory() as tmp:
        models(romfs, Path(tmp))
        trees(romfs, Path(tmp))
        rigs(romfs, Path(tmp))
        buildings(romfs, Path(tmp))
        examples(romfs, Path(tmp))


def trees(romfs, tmp):
    """ai build and tex clone: a new minigame's tree and pictures next to the game's own, from a file that holds only names and numbers."""
    from ltdformats import treeedit
    from ltdformats.ainbtree import AinbDoc, AinbTree
    mod, src = tmp / "tm", tmp / "trees"
    src.mkdir()
    game = sarc.Sarc.parse(zs.read(os.path.join(romfs, ltdkit.AI_PACK)))
    read = lambda name: game.get("AI/%s.root.ainb" % name)
    check(treeedit.build({"tree": "DemoPR000116", "from": "DemoPR000116"}, read) == read("DemoPR000116"), "a tree with no edits is the game's, byte for byte")
    spec = {"tree": "DemoTestTree", "from": "DemoPR000116", "uses": {"dice": "DemoPR000118"}, "edit": [
        {"do": "input", "node": 3, "name": "MessageLabel", "value": "TestTree_Start"},
        {"do": "choice", "node": 4, "answer": "Choice02", "to": 20},
        {"do": "copy", "node": 17, "as": "pick"},
        {"do": "unlink", "node": "pick", "kind": "transition"},
        {"do": "copy", "node": 37, "of": "dice", "as": "roll", "links": False},
        {"do": "input", "node": "roll", "name": "IntMax", "value": 2},
        {"do": "ask", "node": "pick", "query": "roll", "inputs": {"Input": 0}},
        {"do": "link", "node": 17, "kind": "child", "n": 1, "to": "pick"}]}
    (src / "a.json").write_text(json.dumps(spec), encoding="utf-8")
    ltdkit.main(["--romfs", romfs, "ai", "build", str(src), "--mod", str(mod), "--id", "TestTrees"])
    built = sarc.Sarc.parse(zs.read(mod / "romfs" / ltdkit.AI_PACK))
    data = built.get("AI/DemoTestTree.root.ainb")
    t = AinbTree(data)
    n = len(AinbTree(read("DemoPR000116")).nodes)
    check(t.name == "DemoTestTree.root" and len(t.nodes) == n + 2 and "'TestTree_Start'" in t.describe() and "Choice02" in t.describe()
          and "Input <- node %d output 0" % (n + 1) in t.describe() and AinbDoc.parse(data).build() == data, "ai build makes the new tree with its edits")
    check(all(built.get(x) == game.get(x) for x in game.names()) and len(built.names()) == len(game.names()) + 1, "ai build leaves every tree of the game as it is")
    edit = lambda *e: dict(spec, edit=list(e))
    wrong = [edit({"do": "input", "node": 9999, "name": "MessageLabel", "value": "x"}), edit({"do": "input", "node": 3, "name": "NoSuch", "value": "x"}), edit({"do": "fly"}), edit("input"),
             edit({"do": "link", "node": 4, "kind": "transition", "n": 9, "to": 1}), edit({"do": "link", "node": 4, "kind": "nothing", "to": 1}), edit({"do": "copy", "node": 3, "of": "nobody", "as": "x"}),
             edit({"do": "unlink", "node": "nobody", "kind": "child"}), edit({"do": "input", "node": 3, "name": "MessageLabel"}), dict(spec, tree="../x"), dict(spec, more=1), dict(spec, uses=["a"]), []]
    check(all(refused(treeedit.build, w, read) for w in wrong), "ai build refuses edits that make no sense")
    try:
        ltdkit.main(["--romfs", romfs, "ai", "build", str(src), "--mod", str(mod)])
        check(False, "ai build refuses a tree that is there already")
    except SystemExit as e:
        check("already" in str(e.code), "ai build refuses a tree that is there already")
    # a tree of the game with one more branch, and another first node
    up = AinbDoc.parse(read("BePickedUpRoot"))
    here = [struct.unpack_from("<iI3i", r.ljust(20, b"\0")) for _, r in up.plugs(1, "child")]
    more = {"tree": "BePickedUpRoot", "from": "BePickedUpRoot", "uses": {"lost": "FailsafeGoHomeRoot"}, "edit": [
        {"do": "copy", "node": 3, "as": "wave", "links": False}, {"do": "input", "node": "wave", "name": "ASName", "value": "TestMove_Wave"},
        {"do": "copy", "node": 4, "as": "group", "links": False}, {"do": "branch", "node": "group", "to": "wave", "like": {"node": 4, "n": 0}},
        {"do": "branch", "node": 1, "to": "group", "like": {"node": 1, "n": 0}, "when": 77}, {"do": "start", "node": "group"}]}
    d = AinbDoc.parse(treeedit.build(more, read))
    last = d.plugs(1, "child")[-1][1]
    check(len(d.plugs(1, "child")) == len(here) + 1 and struct.unpack_from("<i", last, 0)[0] == len(up.nodes) + 1 and struct.unpack_from("<i", last, 12)[0] == 77
          and [struct.unpack_from("<i", r, 0)[0] for _, r in d.plugs(len(up.nodes) + 1, "child")] == [len(up.nodes)], "ai build adds branches, with the number a selector chooses them by")
    check(struct.unpack_from("<H", d.commands[0], 20)[0] == len(up.nodes) + 1, "and lets a tree start at another node")
    edit = lambda *e: dict(more, edit=list(e))
    wrong = [edit({"do": "branch", "node": 1, "to": 4, "like": {"node": 1, "n": 99}}), edit({"do": "branch", "node": 1, "to": 4, "like": {"node": 9999}}), edit({"do": "branch", "node": 1, "to": 4, "like": {"of": "nobody", "node": 1}}),
             edit({"do": "branch", "node": 1, "to": 9999, "like": {"node": 1}}), edit({"do": "branch", "node": 1, "to": 4, "like": 3}), edit({"do": "start", "node": 1, "command": 9}), edit({"do": "start", "node": "nobody"})]
    check(all(refused(treeedit.build, w, read) for w in wrong), "ai build refuses branches that make no sense")
    # moves: an animation out of one of the game's scenes, and two names for the trees
    mvs = tmp / "mvs"
    (mvs / "moves").mkdir(parents=True)
    (mvs / "mod.json").write_text(json.dumps({"id": "TestMoves", "name": "Test moves", "version": "1.0.0", "gameVersion": "1.0.0", "kind": "romfs", "entryPoint": "romfs"}), encoding="utf-8")
    (mvs / "moves/a.json").write_text(json.dumps({"take": {"AnimationDemoDM104071": ["SwimBreaststrokeLpH0*"]}, "moves": {"TestMove_Swim": "SwimBreaststrokeLpH0W0", "TestMove_Lie": "LieBehindHead"}}), encoding="utf-8")
    ltdkit.main(["--romfs", romfs, "pack", str(mvs), "--out", str(tmp / "mvs.ltdlmod")])
    ltdkit.main(["--romfs", romfs, "compile", str(tmp / "mvs.ltdlmod"), "--into", str(tmp / "mvsout")])
    got, old = (tmp / "mvsout/TestMoves/romfs" / moves.LIST).read_bytes(), (Path(romfs) / moves.LIST).read_bytes()
    check(sorted(set(moves.names(got)) - set(moves.names(old))) == ["TestMove_Lie", "TestMove_Swim"] and moves.names(got) == sorted(moves.names(got)) and moves.count(got) == moves.count(old) + 2, "move build adds moves to the game's list, in its order")
    film, scene, before = (rig.Rig(zs.read(Path(x) / "Model" / (f + ".bfres.zs"))) for x, f in ((tmp / "mvsout/TestMoves/romfs", "AnimationProduct"), (romfs, "AnimationDemoDM104071"), (romfs, "AnimationProduct")))
    near = lambda p, q: p[2] == q[2] and set(p[1]) == set(q[1]) and all(a is b or abs(a - b) < 1e-5 for a, b in zip(p[0], q[0])) and all(len(p[1][k]) == len(q[1][k]) and all(abs(a - b) < 2e-3 for u, v in zip(p[1][k], q[1][k]) for a, b in zip(u, v)) for k in p[1])
    a, b = film.tracks("SwimBreaststrokeLpH0W0"), scene.tracks("SwimBreaststrokeLpH0W0")
    check(set(film.animations()) - set(before.animations()) == {"SwimBreaststrokeLpH0W0", "SwimBreaststrokeLpH0W127"} and set(a) == set(b) and all(near(a[k], b[k]) for k in a), "and takes animations out of the player's own scenes")
    table, stock = (restbl.Restbl.parse(zs.read(Path(x) / ltdkit.RESTBL_PATH)) for x in (tmp / "mvsout/TestMoves/romfs", romfs))
    check(table.get(moves.LIST) >= stock.get(moves.LIST) + len(got) - len(old) + 0x4000, "with room in memory for the longer list")
    check("0.4.2" in json.loads(zipfile.ZipFile(tmp / "mvs.ltdlmod").read("mod.json"))["description"], "a mod with moves says which LTDSDK it needs")
    bad = [{"moves": {"a b": "x"}}, {"moves": {}}, {"moves": {"a": 3}}, {"take": {"../x": ["a"]}}, {"take": {"AnimationDemoDM104071": "a"}}, {"moves": {"a": "b"}, "more": 1}, []]
    check(all(refused(moves.check, x) for x in bad) and refused(moves.add, old, {moves.names(old)[5]: "LieBehindHead"}, "x"), "move build refuses files that make no sense, and names the game has")
    icon = "Icon/Treasure_9VDryBattery.bntx.zs"
    ltdkit.main(["--romfs", romfs, "tex", "clone", icon, "--as", "Treasure_Test", "--mod", str(mod)])
    b = bntx.Bntx.parse(zs.read(mod / "romfs/Icon/Treasure_Test.bntx.zs"))
    check([x.name for x in b.textures] == ["Treasure_Test"] and not (mod / "romfs" / icon).exists() and ltdkit.recorded_copies(mod)["Icon/Treasure_Test.bntx.zs"] == icon, "tex clone gives a picture a new name next to the original")
    long = "Treasure_ANameThatIsMuchLongerThanTheOldOne"
    ltdkit.main(["--romfs", romfs, "tex", "clone", icon, "--as", long, "--mod", str(mod)])
    raw, stock = zs.read(mod / "romfs/Icon" / (long + ".bntx.zs")), bntx.Bntx.parse(zs.read(Path(romfs) / icon)).textures[0]
    b = bntx.Bntx.parse(raw)
    at = struct.unpack_from("<Q", raw, 0x38)[0]
    tree = [struct.unpack_from("<iHH", raw, at + 8 + 16 * i) for i in range(2)]
    name_at = struct.unpack_from("<Q", raw, at + 8 + 16 + 8)[0]
    check([x.name for x in b.textures] == [long] and bntx.find_name(tree, [long], long) == 0 and raw[at:at + 4] == b"_DIC" and name_at == struct.unpack_from("<Q", raw, b.textures[0].info_off + 0x60)[0],
          "a picture can get a longer name than it had, and is found by it")
    check(b.textures[0].blob == stock.blob and b.textures[0].image().tobytes() == stock.image().tobytes() and struct.unpack_from("<I", raw, 0x1C)[0] == len(raw), "and still holds the same picture")
    again = bntx.Bntx.parse(raw)
    again.rename(long, "Short")
    again = bntx.Bntx.parse(again.build())
    check([x.name for x in again.textures] == ["Short"] and again.textures[0].blob == stock.blob, "and can be renamed once more")
    for bad in ("Treasure With Spaces", "../Treasure", "Treasure_Test"):
        try:
            ltdkit.main(["--romfs", romfs, "tex", "clone", icon, "--as", bad, "--mod", str(mod)])
            check(False, "tex clone refuses the name " + bad)
        except SystemExit as e:
            check(isinstance(e.code, str), "tex clone refuses the name " + bad)
    # pack and compile: the tree file travels as it is, the game's trees do not
    pkg = tmp / "tp"
    (pkg / "ai").mkdir(parents=True)
    (pkg / "ai/a.json").write_text(json.dumps(spec), encoding="utf-8")
    (pkg / "mod.json").write_text(json.dumps({"id": "TestTrees", "name": "Trees", "version": "1.0.0", "gameVersion": "1.0.0"}), encoding="utf-8")
    ltdkit.main(["--romfs", romfs, "pack", str(pkg), "--out", str(tmp / "t.ltdlmod")])
    with zipfile.ZipFile(tmp / "t.ltdlmod") as z:
        check(sorted(z.namelist()) == ["ai/a.json", "mod.json", "recipe.json"], "a mod with a tree packs only the modder's file")
    ltdkit.main(["--romfs", romfs, "compile", str(tmp / "t.ltdlmod"), "--into", str(tmp / "ti")])
    check(AinbTree(sarc.Sarc.parse(zs.read(tmp / "ti/TestTrees/romfs" / ltdkit.AI_PACK)).get("AI/DemoTestTree.root.ainb")).describe() == t.describe(), "and builds the same tree on the player's PC")


def clothes(romfs, tmp):
    """cloth clone: a piece with a model of its own (cut to 2 colours) and one that shares its model, next to the game's own."""
    mod, out = tmp / "cm", tmp / "cm" / "romfs"
    run = lambda *a: ltdkit.main(["--romfs", romfs, "cloth", *map(str, a)])
    run("clone", "cat-ear cap", "--as", "ClothTestCap", "--title", "Test cap", "--price", 4200, "--colors", 2, "--mod", mod, "--id", "TestCloth", "--lang", "USen")
    run("clone", "ClothTopsYshirtLongCollege", "--as", "ClothTestShirt", "--mod", mod, "--lang", "USen")
    rows = lambda table, root: byml.Document.parse(zs.read(Path(root) / ("RSDB/%s.Product.100.rstbl.byml.zs" % table))).root
    kept, ordered = True, True
    for table, n in (("Cloth", 2), ("ClothModelParam", 2), ("ClothParam", 2), ("Price", 2)):
        old, new = rows(table, romfs), rows(table, out)
        kept = kept and len(new) == len(old) + n and [r for r in new if r in old] == old
        ordered = ordered and [ltdkit.row_order(r) for r in new] == sorted(ltdkit.row_order(r) for r in new)
    check(kept and ordered, "cloth clone only ADDS rows: every piece of the game stays as it is, in the table's order")
    cloth, models = {r["__RowId"]: r for r in rows("Cloth", out)}, {r["__RowId"]: r for r in rows("ClothModelParam", out)}
    cap, shirt = cloth["ClothTestCap"], cloth["ClothTestShirt"]
    cm, sm = models[cap["ModelHash"]], models[shirt["ModelHash"]]
    look, print_ = cm["ModelUnit"]["ModelResName"], sm["ModelUnit"]["TextureProjectName"]
    check(cap["KeyHash"] == ltdkit.murmur3_32(b"ClothTestCap") and 1078 <= cap["ClothIndex"] < 1200 and 1078 <= shirt["ClothIndex"] < 1200
          and cap["ClothIndex"] != shirt["ClothIndex"] and len(cm["ColorVariation"]) == 2, "each piece gets a slot of its own after the game's, and --colors cuts the colours")
    check(b"ClothHeadwearHatCatCap" not in zs.read(out / "Model" / (look + ".bfres.zs")) and len(look) == len("ClothHeadwearHatCatCap")
          and bntx.Bntx.parse(zs.read(out / "Tex" / (look + "_Body_Alb.01.bntx.zs"))).textures[0].name == look + "_Body_Alb.01"
          and not (out / "Tex" / (look + "_Body_Alb.02.bntx.zs")).exists() and (out / "Icon/ClothTestCap_01.bntx.zs").is_file() and not (out / "Icon/ClothTestCap_02.bntx.zs").exists(),
          "a piece with its own model gets a renamed copy of the model, the pictures and the icons of its colours")
    check(sm["ModelUnit"]["ModelResName"] == "ClothTopsYshirtLong" and print_ != "ClothTopsYshirtLongTexCollege" and list((out / "Tex").glob(print_ + "_*"))
          and len(list((out / "Model").iterdir())) == 1, "a piece that shares its model keeps it and gets pictures of its own")
    check(all(not (Path(romfs) / f.relative_to(out)).is_file() for d in ("Model", "Tex", "Icon") for f in (out / d).rglob("*") if f.is_file()),
          "cloth clone writes no picture, icon or model over one of the game's")
    s = sarc.Sarc.parse(zs.read(out / "Mals/USen.Product.100.sarc.zs"))
    m = msbt.Msbt.parse(s.get("ReplaceMsg/ClothHeadwear_Name.msbt"), ltdkit.tag_names(s))
    check(m.texts[m.index_of("ClothTestCap")].endswith("}}Test cap") and m.texts[m.index_of("ClothHeadwearHatCatCap")].endswith("cat-ear cap"), "its name is added, the original keeps its own")
    entry = json.loads((mod / "mod.json").read_text(encoding="utf-8"))["clothes"]
    check([(c["key"], c["index"], c["colors"]) for c in entry] == [("ClothTestCap", cap["ClothIndex"], 2), ("ClothTestShirt", shirt["ClothIndex"], len(sm["ColorVariation"]))],
          "mod.json lists the clothes, their slots and colours for the launcher")
    other = tmp / "other"
    other.mkdir()
    (other / "mod.json").write_text(json.dumps({"name": "Other", "clothes": [{"key": "ClothElse", "index": cap["ClothIndex"], "colors": 1, "give": 1}]}), encoding="utf-8")
    for args, what in ((("clone", "cat-ear cap", "--as", "ClothTestCap", "--mod", mod), "the same key twice"), (("clone", "cat-ear cap", "--as", "ClothTestB", "--index", 1055, "--mod", mod), "a slot of the game's own clothes"),
                       (("clone", "no such hat", "--as", "ClothTestB", "--mod", mod), "clothing the game does not have"), (("unlock", "--profile", tmp, "--mod", mod, "--mod", other), "two mods in one slot")):
        try:
            run(*args)
            check(False, "cloth refuses " + what)
        except SystemExit as e:
            check(isinstance(e.code, str), "cloth refuses " + what)
    hidden = ltdkit.cutouts(romfs)
    number = lambda root, key: next(r for r in rows("ClothModelParam", root) if r["__RowId"] == next(c for c in rows("Cloth", root) if c["__RowId"] == key)["ModelHash"])["BodyBaseCutline"]
    check(len(hidden) == 18 and set(hidden) == set(ltdkit.CUTOUT_NAMES.values()) and hidden["none"][1] == () and len(hidden["everything"][1]) == 12 and hidden["sleeves"][1] == ("chest", "arm")
          and len({x for _, x in hidden.values()}) == 18, "the game's 18 cutouts, each with its name and the parts it hides")
    cut = tmp / "cut"
    run("clone", "ClothTopsYshirtLongCollege", "--as", "ClothTestCut", "--hide", "waist,chest,arms,elbow", "--mod", cut, "--id", "CutTest", "--lang", "USen")
    first = number(cut / "romfs", "ClothTestCut")
    run("cutout", "ClothTestCut", "--hide", "semi-formal kimono", "--mod", cut)
    run("cutout", "ClothTopsTshirtHalfSimple", "--hide", "none", "--mod", cut)
    stock, now = rows("ClothModelParam", romfs), rows("ClothModelParam", cut / "romfs")
    check(first == hidden["jacket"][0] and number(cut / "romfs", "ClothTestCut") == hidden["kimono"][0] and number(cut / "romfs", "ClothTopsTshirtHalfSimple") == hidden["none"][0]
          and len([r for r in now if r not in stock]) == 2 and number(out, "ClothTestShirt") == number(romfs, "ClothTopsYshirtLongCollege"),
          "--hide takes parts, a cutout's name or other clothes, and changes only that piece; without it a copy keeps the original's")
    for wanted, hint in (("hand,chest", "--hide puff-sleeves"), ("wings", "no list of parts")):
        try:
            run("cutout", "ClothTestCut", "--hide", wanted, "--mod", cut)
            check(False, "a cutout the game does not have: " + wanted)
        except SystemExit as e:
            check(hint in str(e.code), "a cutout the game does not have is refused, with the closest ones: " + wanted)
    ltdkit.main(["--romfs", romfs, "pack", str(cut), "--out", str(tmp / "cut.ltdlmod")])
    with zipfile.ZipFile(tmp / "cut.ltdlmod") as z:
        steps = json.loads(z.read("recipe.json"))["steps"]
        check([s["do"] for s in steps] == ["cloth clone", "data build", "data build"] and "hide" not in steps[0] and "LTDSDK" not in json.loads(z.read("mod.json")).get("description", ""),
              "packed, a cutout is a change of one table row, so older launchers can build it, too")
    ltdkit.main(["--romfs", romfs, "compile", str(tmp / "cut.ltdlmod"), "--into", str(tmp / "cuti")])
    check(rows("ClothModelParam", tmp / "cuti/CutTest/romfs") == now, "and the player's PC makes the same table")
    tex = tmp / "cm" / "tex"
    ltdkit.main(["--romfs", romfs, "tex", "export", "Tex/%s_Body_Alb*" % look, "--mod", str(mod), "--out", str(tex)])
    check(len(list(tex.rglob("*.png"))) == 2 and not ltdkit.pack_tex(romfs, mod, tex), "pack leaves out copied pictures nobody painted (they are the game's)")
    from PIL import Image
    png = sorted(tex.rglob("*.png"))[0]
    im = Image.open(png).convert("RGBA")
    im.paste((255, 0, 0, 255), (0, 0, 64, 64))
    im.save(png)
    check(ltdkit.pack_tex(romfs, mod, tex) == [png], "pack keeps the one that was painted")


def mii_parts(romfs, tmp):
    """part clone: new eyes and a new mouth in two mods, then both mods at once."""
    from PIL import Image
    one, two = tmp / "pa", tmp / "pb"
    run = lambda *a: ltdkit.main(["--romfs", romfs, *map(str, a)])
    run("part", "clone", "Eye009", "--as", "EyeTestA", "--mod", one)
    run("part", "clone", "Mouth001", "--as", "MouthTestA", "--mod", one)
    run("part", "clone", "Eye001", "--as", "EyeTestB", "--mod", two)
    pack, icons, table = ltdkit.PARTS_PACK, ltdkit.ICONS_PACK, ltdkit.PARTS_TABLE
    rows = lambda root: byml.Document.parse(zs.read(Path(root) / table)).root
    tex = lambda root, rel: {x.name: x for x in bntx.Bntx.parse(zs.read(Path(root) / rel)).textures}
    order = lambda root: byml.Document.parse((Path(root) / (ltdkit.PARTS_ORDER % "Eye")).read_bytes()).root["Order"]
    old, new = rows(romfs), rows(one / "romfs")
    check(len(new) == len(old) + 2 and [r for r in new if r in old] == old and order(one / "romfs")[:-1] == order(romfs), "part clone only ADDS: every part of the game stays as it is")
    a = next(r for r in new if r["FileName"] == "EyeTestA")
    m = next(r for r in new if r["FileName"] == "MouthTestA")
    check(80 < a["PartsIndex"] <= 254 and order(one / "romfs")[-1] == a["PartsIndex"] and a["Category"] == "Eye", "a new eye has a number of its own that fits in a Mii's look, and is in the Mii editor's list")
    game, mine = tex(romfs, pack), tex(one / "romfs", pack)
    check(set(mine) - set(game) == {"EyeTestA", "MouthTestA", "MouthTestA_NoLip"} and all(mine[n].blob == game[n].blob for n in game) and mine["EyeTestA"].blob == game["Eye009"].blob,
          "its pictures are added to the shared file, the game's own are untouched")
    check(m["NoLipTextureName"] == "MouthTestA_NoLip" and all(r[f] in tex(one / "romfs", icons) for r in (a, m) for f in ("EditorIconName", "EditorMaskIconName") if r[f]), "and so are its icons")
    raw = zs.read(one / "romfs" / pack)
    names, at = list(mine), struct.unpack_from("<Q", raw, 0x38)[0]
    tree = [struct.unpack_from("<iHH", raw, at + 8 + 16 * i) for i in range(len(names) + 1)]
    first = zs.read(Path(romfs) / pack)
    at = struct.unpack_from("<Q", first, 0x38)[0]
    check(all(bntx.find_name(tree, names, n) == i for i, n in enumerate(names)) and bntx.find_name(tree, names, "Eye999") == -1
          and bntx.name_tree(list(game)) == [struct.unpack_from("<iHH", first, at + 8 + 16 * i) for i in range(len(game) + 1)], "every picture is found by name, and the name tree is built the way the game's is")
    out = tmp / "pt"
    run("tex", "export", pack, "--name", "EyeTestA", "--mod", one, "--out", out)
    png = next(out.rglob("*.png"))
    check(not ltdkit.pack_tex(romfs, one, out), "pack leaves out the copy nobody painted")
    im = Image.open(png).convert("RGBA")
    im.paste((255, 0, 0, 255), (0, 0, 64, 64))
    im.save(png)
    check(ltdkit.pack_tex(romfs, one, out) == [png], "pack keeps the painted one")
    run("tex", "build", out, "--mod", one)
    check(tex(one / "romfs", pack)["EyeTestA"].image().getpixel((9, 9)) == (255, 0, 0, 255), "a new part can be painted")
    for args, what in ((("Eye009", "--as", "EyeTestA", "--mod", one), "the same name twice"), (("Eye009", "--as", "EyeTestC", "--index", 60, "--mod", one), "a number of the game's own parts"),
                       (("Eye0099", "--as", "EyeTestC", "--mod", one), "a part the game does not have"), (("EyeNothing", "--as", "EyeTestC", "--mod", one), "the empty part")):
        try:
            run("part", "clone", *args)
            check(False, "part clone refuses " + what)
        except SystemExit as e:
            check(isinstance(e.code, str), "part clone refuses " + what)
    stage = tmp / "ps"
    for d in (one, two):
        shutil.copytree(d / "romfs", stage / d.name / "romfs")
    run("merge-stage", stage)
    left = {f.relative_to(stage / "pa/romfs").as_posix() for f in (stage / "pa/romfs").rglob("*") if f.is_file()}
    both = tex(stage / "pa/romfs", pack)
    check(not (stage / "pb/romfs" / pack).exists() and pack in left and {"EyeTestA", "EyeTestB", "MouthTestA"} <= set(both) and both["EyeTestA"].blob == tex(one / "romfs", pack)["EyeTestA"].blob
          and all(both[n].blob == game[n].blob for n in game) and len(rows(stage / "pa/romfs")) == len(old) + 3, "two mods with new parts work together")
    b = next(r for r in rows(two / "romfs") if r["FileName"] == "EyeTestB")
    check(order(stage / "pa/romfs") == order(romfs) + [a["PartsIndex"], b["PartsIndex"]], "and the Mii editor lists the parts of both")
    three = tmp / "pc"
    run("part", "clone", "Eye001", "--as", "EyeTestC", "--index", a["PartsIndex"], "--mod", three)
    for d in (one, three):
        shutil.copytree(d / "romfs", tmp / "px" / d.name / "romfs")
    try:
        run("merge-stage", tmp / "px")
        check(False, "two mods' parts with the same number are refused")
    except SystemExit as e:
        check("same number" in str(e.code), "two mods' parts with the same number are refused")


def synthetic_layout():
    """A menu with two pieces, one of them with a child: copies land after the original, children and all."""
    piece = lambda kind, body: kind + struct.pack("<I", 8 + len(body)) + body
    pane = lambda name, x: piece(b"pan1", bytes([1, 0, 0, 0]) + name.encode().ljust(32, b"\0") + struct.pack("<10f", x, 5, 0, 0, 0, 0, 1, 1, 30, 40))
    parts = [piece(b"lyt1", b"\0" * 8), pane("RootPane", 0), piece(b"pas1", b""), pane("First", 10), piece(b"usd1", b"\0" * 4), piece(b"pas1", b""),
             pane("Child", 1), piece(b"pae1", b""), pane("Second", 20), piece(b"pae1", b"")]
    body = b"".join(parts)
    data = struct.pack("<4s2sHIIHH", b"FLYT", b"\xff\xfe", 20, 0x9000000, 20 + len(body), len(parts), 0) + body
    f = bflyt.Bflyt.parse(data)
    check(f.build() == data and [(p.name, p.depth) for p in f.panes()] == [("RootPane", 0), ("First", 1), ("Child", 2), ("Second", 1)], "a menu's pieces are read, and written back the same")
    f.clone("First", "Third", (7, -2), False)
    again = bflyt.Bflyt.parse(f.build())
    check([(p.name, p.depth) for p in again.panes()] == [("RootPane", 0), ("First", 1), ("Child", 2), ("Third", 1), ("Child", 2), ("Second", 1)]
          and again.pane("Third").place == (17, 3) and not again.pane("Third").visible and again.pane("First").visible and again.pane("First").place == (10, 5), "a piece is copied with its children, moved and hidden; the original stays")
    words = lambda mark: piece(b"txt1", (bytes([1, 0, 0, 0]) + b"T_Text_00".ljust(32, b"\0")).ljust(0x7C, b"\0")[:0x78] + struct.pack("<I", 0x88 if mark else 0) + b"\0" * 4 + mark)
    holder = lambda *texts: piece(b"prt1", (bytes([1, 0, 0, 0]) + b"Button".ljust(32, b"\0")).ljust(0x4C, b"\0") + struct.pack("<3I", len(texts), 0, 0)
                                  + b"".join(b"T_Text_00".ljust(28, b"\0") + struct.pack("<3I", 0x60 + 40 * len(texts) + 8 + sum(map(len, texts[:i])), 0, 0) for i in range(len(texts))) + b"Part_00\0" + b"".join(texts))
    mark = lambda s: s[struct.unpack_from("<I", s, 0x80)[0]:].split(b"\0")[0] if struct.unpack_from("<I", s, 0x80)[0] else None
    inside = lambda s: [s[at:at + struct.unpack_from("<I", s, at + 4)[0]] for at in (struct.unpack_from("<I", s, 0x60 + 40 * i + 28)[0] for i in range(struct.unpack_from("<I", s, 0x54)[0]))]
    marked = bflyt.by_code(holder(words(b""), words(b"=../Other/T_Text_00\0"), words(b"")))
    check(mark(bflyt.by_code(words(b""))) == b"@" and [mark(s) for s in inside(marked)] == [b"@"] * 3 and len(marked) == struct.unpack_from("<I", marked, 4)[0] and all(s[:4] == b"txt1" for s in inside(marked))
          and bflyt.by_code(holder()) == holder(), "texts are marked for code, in a button with several of them too")
    text = lambda s: s[struct.unpack_from("<I", s, 0x64)[0]:][:struct.unpack_from("<H", s, 0x56)[0]].decode("utf-16-le")        # where the game itself looks for them
    said = bflyt.with_words(words(b""), "Hi there")
    check(text(said) == "Hi there\0" and mark(said) == b"@" and struct.unpack_from("<f", said, 0x60)[0] == 0 and len(said) == struct.unpack_from("<I", said, 4)[0], "words of its own are stored where the game reads them")
    check(refused(f.clone, "First", "Second") and refused(f.clone, "First", "x" * 25) and refused(bflyt.Bflyt.parse, data + b"\0") and refused(bflyt.Bflyt.parse, b"FLYT"[::-1] + data[4:]), "names in use, long names and damaged menus are refused")


def synthetic_walls():
    """Walls from a model: a house with a lower wing and a roof that hangs over its front."""
    def box(x0, y0, z0, x1, y1, z1):
        p = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        return p, [t for a, b, c, d in ((0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)) for t in ((a, b, c), (a, c, d))]
    house, wing, roof, mat = box(-4, 0, -4, 2, 8, 3), box(2, 0, -4, 4, 3, 0), box(-4, 3, 3, 2, 3.3, 5), box(-6, 0, -6, 6, .1, 6)
    every, low, ring = walls.fit([house, wing, roof, mat])
    inside = lambda bs, x, y, z: any(b[0] < x < b[3] and b[1] < y < b[4] and b[2] < z < b[5] for b in bs)
    check(inside(low, -3.5, 1, 2.5) and inside(low, 3.5, 1, -1) and inside(every, 0, 7, 0) and not inside(every, 3.5, 6, -2), "walls: the house and its lower wing are closed, up to their own height")
    check(not inside(low, 0, 1, 4) and inside(every, 0, 3.1, 4) and not inside(every, 3.5, 1, 2) and not inside(every, 5, .05, 5), "walls: one can stand under a roof and on a mat")
    check(len(every) <= 12 and walls.front(low, -1) == 3 and inside(ring, -1, 1, 0) and not inside(ring, -1, 1, 2.6), "walls: few boxes, the front is found, the round cursor reaches the wall")
    check(walls.fit([mat]) == ([], [], []) and walls.boxes_of(walls.shape(low)) == [tuple(round(v, 3) for v in b) for b in low], "walls: a flat thing has none; the boxes come back from their file")


def synthetic_fonts():
    """A font scrambled and back, its letters, and a font list."""
    cmap = struct.pack(">4H", 0, 1, 3, 1) + struct.pack(">I", 12) + struct.pack(">7H", 4, 32, 0, 4, 4, 1, 0) + struct.pack(">2H", 0x43, 0xFFFF) + b"\0\0" + struct.pack(">2H", 0x41, 0xFFFF) + struct.pack(">2H", 0, 1) + b"\0" * 4
    plain = b"\0\1\0\0" + struct.pack(">4H", 1, 16, 0, 0) + b"cmap" + struct.pack(">3I", 0, 28, len(cmap)) + cmap
    check(bfont.decode(bfont.encode(plain)).rstrip(b"\0") == plain.rstrip(b"\0") and bfont.letters(plain) == {0x41, 0x42, 0x43}, "a font is stored as the game does, and its letters are found")
    check(refused(bfont.encode, b"ttcf" + b"\0" * 60) and refused(bfont.encode, b"hello"), "a font collection and other files are refused")
    names = b"a.bfttf\0b.bfotf\0"
    rows = b"".join(struct.pack("<If8I", 0, 1.0, 0, at, 4, 0x3F800000, 0, 0, n, r) for at, n, r in ((0x20 + 80 + 8, 1, 0x20 + 80), (0x20 + 80 + 16, 0, 0x20 + 88)))
    data = struct.pack("<4s4HII", b"FCPX", 0xFEFF, 20, 0, 0x309, 0x18 + 0x20 + 80 + 8 + 16, 1) + struct.pack("<2If2I", 4, 1, 48.0, 0, 2) + struct.pack("<5I", 0x20, 0xE06B, 0, 0, 0)[:0] + b""
    data = data[:0x28] + struct.pack("<4I", 0x20, 0xE06B, 0, 0) + rows + struct.pack("<2I", 0x200B, 0x200B) + names
    f = bfont.Chain(data)
    check(f.build() == data and [x[0] for x in f.fonts] == ["a.bfttf", "b.bfotf"], "a font list is written back the same")
    f.add("Mine.bfttf", "b.bfotf", 1.25)
    check([(x[0], x[1]) for x in bfont.Chain(f.build()).fonts] == [("a.bfttf", [0x200B, 0x200B]), ("Mine.bfttf", []), ("b.bfotf", [])], "an own font goes in front of the game's, which stays for the letters it lacks")


def synthetic_models():
    """OBJ in and out, and the maths of a bone's place."""
    p = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)]
    square = (p, [(0.0, 0.0, 1.0)] * 4, [(0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)], [(0, 1, 2), (0, 2, 3)])
    again = bfres.from_obj(bfres.to_obj({"Hair__mt_Hair": square, "Second": square}, "note"))
    check(list(again) == ["Hair__mt_Hair", "Second"] and all(ltdkit.same_mesh(m, square) for m in again.values()), "OBJ: shapes come back the same, two in one file too")
    plain = bfres.from_obj("v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf -4 -3 -2 -1\n")[""]
    check(len(plain[3]) == 2 and plain[2] is None and plain[1] == [(0.0, 0.0, 1.0)] * 4, "OBJ: a face with 4 corners, points counted from the end and no normals")
    check(refused(bfres.from_obj, "v 0 0 0\nf 1 2 3\n") and refused(bfres.from_obj, "v 0 0\nv x 1 2\n"), "OBJ: a damaged file is refused")
    check(bfres.tangents(*square) == [(1.0, 0.0, 0.0, 1.0)] * 4 or bfres.tangents(*square) == [(1.0, 0.0, 0.0, -1.0)] * 4, "tangents run along the picture")
    m = [[0.0, -2.0, 0.0, 3.0], [2.0, 0.0, 0.0, 4.0], [0.0, 0.0, 2.0, 5.0]]
    back = bfres.move(bfres.inverse(m), bfres.move(m, (0.25, -1.5, 7.0)))
    check(max(abs(x - y) for x, y in zip(back, (0.25, -1.5, 7.0))) < 1e-9, "a bone's place can be undone")
    points = [((i * 7919 % 101) / 101, (i * 104729 % 97) / 97, (i * 1299709 % 89) / 89) for i in range(300)]
    ask = [(x * 1.4 - 0.2, y * 1.4 - 0.2, z * 1.4 - 0.2) for z, x, y in points[:60]]
    check(all(abs(math.dist(points[n], q) - min(math.dist(o, q) for o in points)) < 1e-12 for n, q in zip(bfres.nearest(points, ask), ask)), "the nearest point is found, outside the shape too")


def textures(romfs, tmp):
    """tex build with another size and another format, for the game's own textures; the small versions; merging."""
    from PIL import Image
    run = lambda *a: ltdkit.main(["--romfs", romfs, *map(str, a)])
    read = lambda root, rel: {t.name: t for t in bntx.Bntx.parse(zs.read(Path(root) / rel)).textures}
    name = "DrinkingFountain_Body_Alb.00"
    rel, lo = "Tex/%s.bntx.zs" % name, "Tex/Lo/DrinkingFountain.00.bntx.zs"
    was = read(romfs, rel)[name]
    art = tmp / "tx"
    png = art / rel / (name + ".png")
    png.parent.mkdir(parents=True)

    def picture(w, h):
        im = Image.new("RGBA", (w, h), (40, 90, 200, 255))
        im.paste((220, 200, 30, 255), (0, 0, w // 2, h // 2))
        im.save(png)
        return im
    picture(was.width // 2, was.height // 2)
    try:
        run("tex", "build", art, "--mod", tmp / "tx0")
        check(False, "another size for one of the game's textures needs --resize")
    except SystemExit as e:
        check("--resize" in str(e) and not (tmp / "tx0" / "romfs").exists(), "another size for one of the game's textures needs --resize")
    run("tex", "build", art, "--mod", tmp / "tx1", "--resize", "--id", "TestTexOne")
    t = read(tmp / "tx1" / "romfs", rel)[name]
    px = t.image().getpixel((3, 3))
    check((t.width, t.height, t.gfx) == (was.width // 2, was.height // 2, was.gfx) and abs(px[0] - 220) < 8 and abs(px[2] - 30) < 8, "tex build --resize: the game's texture gets the size of the PNG")
    s, g = read(tmp / "tx1" / "romfs", lo)[name], read(romfs, lo)[name]
    px = s.image().getpixel((s.width - 2, s.height - 2))
    check((s.width, s.height) == (g.width, g.height) and abs(px[2] - 200) < 10, "the small version of one of the game's own textures is painted, too")
    im = picture(was.width, was.height)
    run("tex", "build", art, "--mod", tmp / "tx2", "--format", "RGBA8", "--id", "TestTexTwo")
    t = read(tmp / "tx2" / "romfs", rel)[name]
    check(bntx.gfx_name(t.gfx) == "RGBA8_SRGB" and t.image().tobytes() == im.tobytes(), "tex build --format RGBA8: every dot reads back as it was painted")
    one = next(((c, n, x) for c in sorted((Path(romfs) / "Layout").glob("*.blarc.zs"))[:60] for n, b in ltdkit.open_textures(romfs, "Layout/" + c.name)[0] for x in b.textures
                if x.supported() and x.gfx >> 8 == 0x1D and x.channels[0] == bntx.ONE and x.width >= 32), None)
    check(one is not None, "a one-colour picture in the menus to try")
    c, inner, x = one
    x.reformat("ASTC_4x4")
    flag = Image.new("RGBA", (x.width, x.height), (200, 40, 40, 255))
    x.replace(flag)
    px = x.image().getpixel((5, 5))
    check(abs(px[0] - 200) < 6 and abs(px[1] - 40) < 6 and x.channels == (2, 3, 4, 5), "a one-colour picture (BC4) can hold all colours in another format")
    b = bntx.Bntx.parse(zs.read(Path(romfs) / rel))
    b.textures[0].resize(16, 8)
    b.textures[0].replace(Image.new("RGBA", (16, 8), (9, 200, 9, 255)))
    t = bntx.Bntx.parse(b.build()).textures[0]
    check((t.width, t.height, t.mips) == (16, 8, 5) and t.image().getpixel((8, 4))[1] > 190 and t._layout() is not None, "a tiny size keeps only the mips that fit")
    try:
        b.textures[0].resize(100, 8)
        check(False, "a size that is not a power of two is refused")
    except ValueError:
        check(True, "a size that is not a power of two is refused")
    base, own = zs.read(Path(romfs) / rel), zs.read(tmp / "tx1" / "romfs" / rel)
    t = bntx.Bntx.parse(ltdkit.merge_textures(base, [own, base], ["One", "Two"], rel)).textures[0]
    check(t.width == was.width // 2 and t.blob == bntx.Bntx.parse(own).textures[0].blob, "merging keeps a texture's new size")


def sounds(romfs, tmp):
    """The six archives of short sounds, replaced sounds, the beginnings of streams, two mods in one archive, packing."""
    import array
    import math
    import wave
    root = Path(romfs) / "Sound" / "Resource"
    same = heads = total = 0
    where = {}
    for rel in ltdkit.sound_archives(romfs):
        data = zs.read(Path(romfs) / rel)
        b = bars.Bars.parse(data)
        same += b.build() == data
        for s in b.sounds:
            where[s.name] = rel
            old = b.wave(s.name)
            if bars.is_head(old):
                total += 1
                new = bars.head_of((root / "Stream" / (s.name + ".bwav")).read_bytes(), old)
                heads += old[:len(new)] == new and not old[len(new):].strip(b"\0")
    check(same == 6 and len(where) == 2003, "short sounds: the six .bars archives build again byte for byte")
    check(heads == total == 946, "the beginning of a stream that an archive holds is made from the stream byte for byte")

    def tone(path, seconds, hz, rate=44100, channels=1):
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(channels); w.setsampwidth(2); w.setframerate(rate)
            w.writeframes(array.array("h", (int(9000 * math.sin(2 * math.pi * hz * i / rate)) for i in range(int(seconds * rate)) for _ in range(channels))).tobytes())
    run = lambda *a: ltdkit.main(["--romfs", romfs, *map(str, a)])
    system = "Sound/Resource/System_Static.Product.100.bars.zs"
    one, two = tmp / "s1", tmp / "s2"
    run("sound", "export", "SE_UI_Undo", "--out", one / "wav")
    undo = one / "wav" / system / "SE_UI_Undo.bwav.wav"
    check(undo.is_file() and run("sound", "build", one / "wav", "--mod", tmp / "none") == 1 and not (tmp / "none").exists(), "sound export writes a short sound; unchanged, it makes no mod")
    tone(undo, 1.5, 660)
    run("sound", "build", one / "wav", "--mod", one / "mod", "--id", "TestSoundsOne")
    game, mine = (bars.Bars.parse(zs.read(Path(r) / system)) for r in (romfs, one / "mod" / "romfs"))
    b = bwav.Bwav.parse(mine.wave("SE_UI_Undo"))
    check(b.samples == 72000 and b.rate == 48000 and not b.channels[0].loops and all(mine.wave(s.name).rstrip(b"\0") == game.wave(s.name).rstrip(b"\0") for s in game.sounds if s.name != "SE_UI_Undo"),
          "a short sound gets another length and does not start to loop; the others stay")
    meta = mine.get("SE_UI_Undo").meta
    at = int.from_bytes(meta[0x10:0x14], "little")
    n = int.from_bytes(meta[at + 0x14:at + 0x16], "little")
    peak, last = struct.unpack_from("<f", meta, at + 4)[0], struct.unpack_from("<If", meta, at + 0x1C + 8 * (n - 1))
    check(abs(peak - 9000 / 32768) < 0.001 and last == (72000, 0.0) and len(meta) == len(game.get("SE_UI_Undo").meta), "its loudness data tell the new length and peak")
    table = restbl.Restbl.parse(zs.read(one / "mod" / "romfs" / ltdkit.RESTBL_PATH))
    old = restbl.Restbl.parse(zs.read(os.path.join(romfs, ltdkit.RESTBL_PATH)))
    check(table.get(system) > old.get(system), "the grown sound archive gets a larger size-table entry")

    stream = "BGM_Demo_Propose_Intro_01"                       # does not loop
    tone(two / "wav" / system / "SE_UI_Redo.bwav.wav", 0.3, 880)
    tone(two / "wav" / "Sound/Resource/Stream" / (stream + ".bwav.wav"), 2, 330, 48000, 2)
    run("sound", "build", two / "wav", "--mod", two / "mod", "--id", "TestSoundsTwo")
    full = (two / "mod" / "romfs" / "Sound/Resource/Stream" / (stream + ".bwav")).read_bytes()
    head = bars.Bars.parse(zs.read(two / "mod" / "romfs" / where[stream])).wave(stream)
    f, h = bwav.Bwav.parse(full), bwav.Bwav.parse(head)
    check(bars.is_head(head) and h.samples == f.samples and not f.channels[0].loops and head[0xC0:0x2C0] == full[0xC0:0x2C0], "a replaced stream brings its own beginning, and one that does not loop still does not")
    stage = tmp / "sstage"
    for name, src in (("A", one), ("B", two)):
        shutil.copytree(src / "mod" / "romfs", stage / name / "romfs")
    run("merge-stage", stage)
    both = bars.Bars.parse(zs.read(stage / "A" / "romfs" / system))
    check(bwav.Bwav.parse(both.wave("SE_UI_Undo")).samples == 72000 and bwav.Bwav.parse(both.wave("SE_UI_Redo")).samples == 14400 and not (stage / "B" / "romfs" / system).exists(),
          "two mods that replace different short sounds are combined")
    try:
        other = bars.Bars.parse(zs.read(Path(romfs) / system))
        other.replace("SE_UI_Undo", two_waves := both.wave("SE_UI_Redo"))
        ltdkit.merge_file(romfs, system, [zs.store(mine.build()), zs.store(other.build())], ["One", "Two"])
        check(False, "two mods with the same short sound clash")
    except ltdkit.MergeClash as e:
        check("SE_UI_Undo" in str(e) and two_waves, "two mods with the same short sound clash")
    small = tmp / "small"
    run("sound", "pack", two / "wav", "--out", small, "--loop", 0.5, 1.5)
    packed = small / "Sound/Resource/Stream" / (stream + ".bwav.opus")
    check(packed.stat().st_size < 60000 and (small / system / "SE_UI_Redo.bwav.wav").read_bytes() == (two / "wav" / system / "SE_UI_Redo.bwav.wav").read_bytes(), "sound pack makes music small and leaves the short sounds as they are")
    run("sound", "build", small, "--mod", tmp / "smallmod", "--id", "TestSoundsSmall")
    p = bwav.Bwav.parse((tmp / "smallmod" / "romfs" / "Sound/Resource/Stream" / (stream + ".bwav")).read_bytes())
    check(p.samples == f.samples and p.rate == f.rate and p.channels[0].loops and (p.channels[0].loop_start, p.channels[0].loop_end) == (24000, 72000), "a song built from its packed copy has the length and the loop of the WAV")
    shutil.copy(two / "wav" / "Sound/Resource/Stream" / (stream + ".bwav.wav"), packed.parent)
    try:
        run("sound", "build", small, "--mod", tmp / "smallmod2", "--id", "TestSoundsBoth")
        check(False, "a WAV and a packed copy of one song are refused")
    except SystemExit as e:
        check("same sound" in str(e), "a WAV and a packed copy of one song are refused")
    pkg = tmp / "spkg"
    shutil.copytree(one / "wav", pkg / "sound")
    run("sound", "export", "SE_UI_Redo", "--out", pkg / "sound")
    (pkg / "mod.json").write_text(json.dumps({"id": "TestSoundPack", "name": "Test", "version": "1.0", "gameVersion": "1.0.0", "kind": "romfs"}))
    run("pack", pkg, "--out", tmp / "s.ltdlmod")
    names = zipfile.ZipFile(tmp / "s.ltdlmod").namelist()
    check(any("SE_UI_Undo" in n for n in names) and not any("SE_UI_Redo" in n for n in names), "a pack leaves out a sound that was exported and not changed (it is the game's)")
    (packed.parent / (stream + ".bwav.wav")).unlink()
    (pkg / "sound" / "Sound/Resource/Stream").mkdir(parents=True, exist_ok=True)
    shutil.copy(packed, pkg / "sound" / "Sound/Resource/Stream")
    run("pack", pkg, "--out", tmp / "o.ltdlmod")
    z = zipfile.ZipFile(tmp / "o.ltdlmod")
    check(any(n.endswith(".bwav.opus") for n in z.namelist()) and "Needs LTDSDK 0.3.2" in json.loads(z.read("mod.json"))["description"], "a mod with packed music says that it needs LTDSDK 0.3.2")


def layouts(romfs, tmp):
    """layout clone: one more button in the Mii editor's list, twice in the same mod."""
    rel = ltdkit.layout_file(romfs, "MiiEditor_Global")
    menu = lambda root: ltdkit.open_layout(root, None, rel)
    for f in sorted((Path(romfs) / "Layout").glob("*.blarc.zs"))[::40]:
        archive, _, layout = ltdkit.open_layout(romfs, None, "Layout/" + f.name)
        check(archive.build() == zs.read(f) and layout.build() == archive.get(next(n for n in archive.names() if n.endswith(".bflyt"))), "%s built again without a change is the same file" % f.name.split(".")[0])
    mod = tmp / "lay"
    for src, new in (("L_BtnGlobal_02", "L_BtnGlobal_03"), ("L_BtnGlobal_03", "L_BtnGlobal_04")):
        ltdkit.main(["--romfs", romfs, "layout", "clone", src, "--layout", "MiiEditor_Global", "--as", new, "--hidden", "--mod", str(mod), "--id", "TestLayout"])
    ltdkit.main(["--romfs", romfs, "layout", "clone", "L_BtnXGender_01", "--layout", "MiiEditor_Gender_00", "--as", "L_BtnXGender_20", "--code-text", "--mod", str(mod)])
    genders = ltdkit.open_layout(mod / "romfs", None, ltdkit.layout_file(romfs, "MiiEditor_Gender_00"))[2]
    check(b"@\0" in genders.pane("L_BtnXGender_20").data and b"=../" not in genders.pane("L_BtnXGender_20").data and b"=../L_BtnXGender_00/T_Text_00" in genders.pane("L_BtnXGender_01").data, "a copied button can have its text filled in by code; the original keeps its own")
    old, new = (menu(root)[2].panes() for root in (romfs, mod / "romfs"))
    check([p.name for p in new if p.visible or p.kind == "ali1"] == [p.name for p in old if p.visible or p.kind == "ali1"] and [p.name for p in new if not p.visible][-2:] == ["L_BtnGlobal_03", "L_BtnGlobal_04"]
          and [p.data for p in new if p.name in {o.name for o in old}] == [p.data for p in old], "new buttons are added after the game's own, which stay as they are")
    for name in ("NoSuchMenu", "MiiEditor_Global"):
        try:
            ltdkit.main(["--romfs", romfs, "layout", "clone", "NoSuchPiece", "--layout", name, "--as", "X", "--mod", str(mod)])
            check(False, "a piece or menu that is not there is refused")
        except SystemExit as e:
            check(isinstance(e.code, str), "a piece or menu that is not there is refused")


def new_things(romfs, tmp):
    """0.3.0: walls and door, own fonts, words on a button, new foods (of two mods, too), what swings, a flat sign."""
    from PIL import Image
    run = lambda *a: ltdkit.main(["--romfs", romfs, *map(str, a)])
    a, b = tmp / "stage" / "ModA", tmp / "stage" / "ModB"
    # walls and door
    run("place", "clone", "FacilitySupermarket", "--as", "FacilityTestHut", "--mod", a, "--id", "ModA")
    before = zs.read(Path(romfs) / "Pack/Actor/FacilitySupermarket.pack.zs")
    run("place", "walls", "FacilityTestHut", "--mod", a, "--fit", "--door", "-2", "3.5")
    pack = sarc.Sarc.parse(zs.read(a / "romfs/Pack/Actor/FacilityTestHut.pack.zs"))
    bodies = ltdkit.place_shapes(pack, "FacilityTestHut")
    shape = lambda n: walls.boxes_of(byml.Document.parse(pack.get(bodies[n])).root)
    whole = [min(x[i] for x in shape("Body")) for i in range(3)] + [max(x[i + 3] for x in shape("Body")) for i in range(3)]
    check(all(abs(x - y) < .4 for x, y in zip(whole, (-3.9, 0, -3.9, 3.9, 8.7, 3.9))) and shape("Entrance") == [(-4.2, 0, 1.9, .2, .4, 4.5)], "walls made from the supermarket's model are about as big as the game's own, and the door is where it was asked for")
    check(all("TestHut" in f for f in bodies.values()) and not any("ShapeParam/FacilitySupermarket" in n for n in pack.names()), "a copy's shapes have names of their own")
    grid = byml.Document.parse((a / "romfs/WalkingGrid/FacilityTestHut.byml").read_bytes()).root
    row = next(r for r in byml.Document.parse(zs.read(a / "romfs" / ltdkit.PASSABLE_TABLE)).root if "FacilityTestHut" in str(r.get("WalkingGrid")))
    check(row["WalkingGrid"].endswith("WalkingGrid/FacilityTestHut.byml") and (grid["XGoal"], grid["ZGoal"]) in ((0, 3), (-1, 3)) and before == zs.read(Path(romfs) / "Pack/Actor/FacilitySupermarket.pack.zs"), "Miis walk to the new door")
    run("place", "walls", "FacilityTestHut", "--mod", a, "--box", "0", "0", "0", "3", "3", "3", "--box", "-3", "0", "-3", "0", "5", "0")
    check(len(walls.boxes_of(byml.Document.parse(sarc.Sarc.parse(zs.read(a / "romfs/Pack/Actor/FacilityTestHut.pack.zs")).get(bodies["Body"])).root)) == 2, "walls can be given as boxes")
    # words
    run("layout", "clone", "L_Key_01", "--layout", "Common_Footer_00", "--as", "L_Mine_00", "--text", "Hi there", "--mod", a)
    piece = ltdkit.open_layout(a / "romfs", None, ltdkit.layout_file(romfs, "Common_Footer_00"))[2].pane("L_Mine_00").data
    at = struct.unpack_from("<I", piece, 0x7C)[0]
    inner = piece[at:at + struct.unpack_from("<I", piece, at + 4)[0]]
    check(inner[:4] == b"txt1" and inner[struct.unpack_from("<I", inner, 0x64)[0]:].startswith("Hi there\0".encode("utf-16-le")), "a copied button has its own words")
    # fonts: one of the game's own stands in for a modder's
    fonts = sarc.Sarc.parse(zs.read(next((Path(romfs) / "Font").glob("Font.*.bfarc.zs"))))
    (tmp / "font").mkdir()
    (tmp / "font" / "Mine.otf").write_bytes(bfont.decode(fonts.get("scft/ninP_TsukuMin-HV_003.bfotf")))
    run("font", "build", tmp / "font", "--mod", a, "--where", "talk")
    built = sarc.Sarc.parse(zs.read(next((a / "romfs/Font").glob("Font.*.bfarc.zs"))))
    chain = lambda n: [x[0] for x in bfont.Chain(built.get("fcpx/%s.bfcpx" % n)).fonts]
    check(chain("Nomal_00")[-2].startswith("ModMine") and chain("Nomal_00")[-2] in [n[5:] for n in built.names()] and not any(x.startswith("Mod") for x in chain("System_00")), "an own font is used for talking only, in front of the game's")
    # foods of two mods
    run("food", "clone", "Apple pie", "--as", "TestPie", "--mod", a, "--title", "Test pie", "--price", "650", "--taste", "Salty")
    run("food", "clone", "Bacon", "--as", "TestBacon", "--mod", a)
    run("food", "clone", "Anpan", "--as", "OtherBun", "--mod", b, "--id", "ModB", "--title", "Other bun")
    foods = lambda m: {r["Name"]: r for r in byml.Document.parse(zs.read(m / "romfs" / ltdkit.FOOD_TABLE)).root}
    pie, count = foods(a)["TestPie"], len(foods(Path(romfs).parent / "none") if False else byml.Document.parse(zs.read(Path(romfs) / ltdkit.FOOD_TABLE)).root)
    check(pie["Price"] == 650 and pie["TasteSalty"] and not pie["TasteSweet"] and (a / "romfs" / ltdkit.food_picture(pie)).is_file() and int(pie["TemporaryId"]) == count, "a new food has its own price, taste and picture, and the next number")
    run("merge-stage", tmp / "stage")
    both = foods(a)
    check(sorted(int(both[n]["TemporaryId"]) for n in ("TestPie", "TestBacon", "OtherBun")) == [count, count + 1, count + 2] and not (b / "romfs" / ltdkit.FOOD_TABLE).exists(), "the foods of two mods are numbered through")
    said = msbt.Msbt.parse(ltdkit.load_archive(a / "romfs", "USen").get("ReplaceMsg/Food_Name.msbt"))
    check(all(n in said.labels.values() for n in ("TestPie", "OtherBun")), "and both have their names")
    # goods: a guitar of its own, and a painting set with its own words; made twice, they are still one each
    c = tmp / "goods"
    run("place", "clone", "ItemGuitar", "--as", "ItemTestGuitar", "--mod", c, "--id", "Goods")
    for _ in range(2):
        run("goods", "clone", "Guitar", "--as", "TestGuitar", "--mod", c, "--title", "test guitar", "--item", "ItemGuitar=ItemTestGuitar", "--say", "La la la", "Lo lo lo")
    run("goods", "clone", "painting set", "--as", "TestPaint", "--mod", c, "--say", "I see blue")
    rows = lambda x, m=None: byml.Document.parse(zs.read((m / "romfs" if m else Path(romfs)) / ltdkit.rsdb_rel(x))).root
    mine = lambda x, key: [r for r in rows(x, c) if Path(r["__RowId"]).name.startswith(key + "_")]
    good = [r for r in rows("GoodsParam", c) if r["Name"] == "TestGuitar"]
    number = ltdkit.murmur3_32(b"TestGuitar")
    check(len(good) == 1 and int(good[0]["AIGoodsType"]) == number and good[0]["IconName"] == "ItemTestGuitar" and len(rows("GoodsParam", c)) == len(rows("GoodsParam")) + 2, "a new good is one row, with its own number and picture")
    does, asks = mine("AIDefine", "TestGuitar"), mine("ExecutionCondition", "TestGuitar")
    ids = {r["__RowId"] for x in ("ExecutionCondition", "PhaseSetting") for r in rows(x, c)}
    check(len(does) == 24 and all(v in ids for d in does for n, v in d["ComponentsKey"].items() if n in ("ExecutionCondition", "PhaseSetting") and v), "Miis can do 24 things with it, and every one has its rows")
    check(all(int(r["GoodsType"]) == number and int(r["NessessaryGoods"]["KeyForGoodsHash"]) == number and r["NessessaryGoods"]["KeyForGoods"] == good[0]["__RowId"] for r in asks), "and only those who own it do them")
    held = [r for x in ("HoldStyle", "PutStyle") for r in mine(x, "TestGuitar")]
    named = str(mine("PhaseSetting", "TestGuitar"))
    check(held and all("ItemTestGuitar" in r["ActorKey"] for r in held) and all(r["__RowId"] in named for r in held), "they hold the new item")
    ai = sarc.Sarc.parse(zs.read(c / "romfs" / ltdkit.AI_PACK))
    stock = sarc.Sarc.parse(zs.read(Path(romfs) / ltdkit.AI_PACK))
    new = [n for n in ai.names() if n not in stock.names()]
    labels = lambda n: {v for _, x, v in ainb.Ainb(ai.get(n)).string_params() if x == "MessageLabel"}
    texts = msbt.Msbt.parse(ltdkit.load_archive(c / "romfs", "USen").get(ltdkit.AI_TEXTS))
    words = lambda x: texts.texts[texts.index_of(x)]
    check(new == ["AI/TestGuitar_PlayGuitar.root.ainb", "AI/TestPaint_Painting.root.ainb"] and labels(new[0]) == {"TestGuitarWait"} and words("TestGuitarWait").endswith("La la la") and words("TestGuitarWait_V000").endswith("Lo lo lo"), "they sing the new words, from a behaviour of its own")
    said = {(r["AinParamDic"].get("MessageLabel") or {}).get("StringValue") for r in mine("AinParam", "TestPaint")} - {None, ""}
    check(said == {"TestPaintWait"} and words("TestPaintWait").endswith("I see blue"), "words that stand in a table are changed there")
    old = lambda x: {r["__RowId"]: r for r in rows(x)}
    check(all({r["__RowId"]: r for r in rows(x, c)}[i] == r for x in ("GoodsParam", "AIDefine", "ExecutionCondition", "PhaseSetting", "AinParam") for i, r in old(x).items()), "nothing of the game's own changed")
    together = [mine(x, "TestGuitar") for x in (ltdkit.GROUPS, ltdkit.GROUP_ACTIONS, ltdkit.DIRECTORS)]
    names = [{r["__RowId"] for r in x} for x in together]
    check(all(names) and all(r["MasterModule"] in names[2] for r in together[1]) and all(r["GoodsCondition"]["Goods"]["KeyForGoods"] == good[0]["__RowId"] for r in together[2]), "what several Miis do with a guitar, they do with the new one")
    stem = lambda x: Path(x).name
    own = {stem(x)[len("TestGuitar_"):] for x in names[0] | names[1]}
    leads = lambda r: [stem(e[y]) for x, y in (("GroupList", ltdkit.GROUPS), ("List", "GroupAction")) for e in r[x]]
    copied = {stem(x) for x in names[0]}                       # (a list with nothing but guitar scenes has a copy of its own)
    lists = [leads(r) for r in rows(ltdkit.GROUPS, c) if r["__RowId"] not in names[0] and "TestGuitar_" + stem(r["__RowId"]) not in copied]
    check(any(x in own for r in lists for x in r) and all("TestGuitar_" + x in r for r in lists for x in r if x in own), "wherever the game picks a guitar scene, the new one can come up, too")
    # what swings
    unit = lambda key: next(r for r in ltdkit.load_rsdb(romfs, "ClothModelParam").root if r["ModelUnit"]["ModelResName"] == key)["ModelUnit"]
    check(ltdkit.swinging(romfs, unit("ClothAccessoryWaistCat")) == ["Accessory_Waist", "Accessory_Waist_1", "Accessory_Waist_2"], "the cat tail swings on three bones")
    # a flat sign
    (tmp / "sign").mkdir()
    im = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
    im.paste((255, 0, 0, 255), (20, 20, 180, 80))
    im.save(tmp / "sign" / "sign.png")
    run("cloth", "sign", tmp / "sign", "--as", "ClothHeadwearTestSign", "--mod", tmp / "signmod", "--width", "1", "--title", "Test sign")
    look = ltdkit.cloth_look(ltdkit.SIGN, "ClothHeadwearTestSign")
    (part,) = ltdkit.open_model(romfs, tmp / "signmod", "Model/%s.bfres.zs" % look).shapes()
    p = part.placed()[0]
    check(len(p) == 8 and abs(max(x[0] for x in p) - .5) < 1e-3 and abs(max(x[1] for x in p) - min(x[1] for x in p) - .5) < 1e-3, "a sign has the picture's shape")
    cut = bntx.Bntx.parse(zs.read(tmp / "signmod/romfs/Tex" / (look + "_Body_Msk.bntx.zs"))).textures[0].image().convert("RGBA")
    check(cut.getpixel((2, 2))[0] < 20 and cut.getpixel((cut.width // 2, cut.height // 2))[0] > 235, "and is cut out where the picture is see-through")


def quirks(romfs, tmp):
    """0.3.0: little quirks of a modder's own: looks from several, talking on the way, accents; of two mods, too."""
    run = lambda *a: ltdkit.main(["--romfs", romfs, *map(str, a)])
    a, b = tmp / "stage" / "ModA", tmp / "stage" / "ModB"
    rows = lambda m=None: {r["Name"]: r for r in byml.Document.parse(zs.read((Path(m) / "romfs" if m else Path(romfs)) / ltdkit.rsdb_rel("HabitParam"))).root}
    pack = lambda m=None: sarc.Sarc.parse(zs.read((Path(m) / "romfs" if m else Path(romfs)) / ltdkit.AI_PACK))
    talks = lambda m: [talktree.talkers(pack(m).get("AI/%s.ainb" % w)) for w in talktree.WALKS]

    def starts(m):
        """Every tree the mod changed starts at nodes that are there when it starts."""
        old, new = pack(), pack(m)
        for name in new.names():
            if name in old.names() and old.get(name) == new.get(name):
                continue
            doc = ainbtree.AinbDoc.parse(new.get(name))
            ainbtree.AinbTree.parse(new.get(name))
            if not doc.commands or not all(doc.nodes[struct.unpack_from("<H", c, 20)[0]][6] & ainbtree.START for c in doc.commands):
                return False
        return True

    def words(m, file, label):
        x = msbt.Msbt.parse(ltdkit.load_archive(Path(m) / "romfs", "USen").get(file), ltdkit.tag_names(ltdkit.load_archive(romfs, "USen")))
        return x.texts[x.index_of(label)]

    hero = ("quirk", "clone", "WalkFloat", "--as", "TestHero", "--mod", a, "--id", "ModA", "--title", "is a test", "--about", "Tests.", "--stand", "StandProudly", "--greet", "GreetingMacho")
    for _ in range(2):
        run(*hero, "--say", "Up and away!", "Never fear, {catchphrase}!", "--every", "5", "9")
    stock, mine = rows(), rows(a)
    new = mine["TestHero"]
    check(len(mine) == len(stock) + 1 and all(mine[n] == r for n, r in stock.items()), "a new little quirk is one row, and nothing of the game's changed")
    check(new["GrpWlkWalkType"] == stock["WalkFloat"]["GrpWlkWalkType"] and new["GrpStdStandType"] == stock["StandProudly"]["GrpStdStandType"] and new["GrpGrtGreetingType"] == stock["GreetingMacho"]["GrpGrtGreetingType"], "it walks, stands and greets like three of the game's")
    check(words(a, "ReplaceMsg/Habit_Name.msbt", "TestHero").endswith("is a test") and words(a, "ReplaceMsg/Habit_Caption.msbt", "Caption_TestHero").endswith("Tests."), "it has its name and text")
    check(words(a, ltdkit.AI_TEXTS, "TestHeroWalk") == "Up and away!" and words(a, ltdkit.AI_TEXTS, "TestHeroWalk_V000") == "Never fear, {{WordLong:0000}}!", "it says its lines, with the Mii's own catchphrase")

    def places(m=None):
        fields = {int(e["Hash"]): e for x in byml.Document.parse(zs.read((Path(m) / "romfs" if m else Path(romfs)) / ltdkit.SAVE_LAYOUT)).root["Data"].values() for e in x}
        return {int(y["Hash"]): int(y["Value"]) for y in fields[0x2166826B]["DefaultValue"]}

    number = lambda quirk: ltdkit.murmur3_32(quirk.encode())
    old, now = places(), places(a)
    check(set(now) - set(old) == {number("TestHero")} and all(now[x] == y for x, y in old.items()) and len(set(now.values())) == len(now), "a save has a place for it, and the game's own quirks keep theirs")
    check(talks(a) == [["Say_TestHero.module"]] * 2 and "AI/Say_TestHero.module.ainb" in pack(a).names() and starts(a), "both ways of walking somewhere run its talk")
    run("quirk", "clone", "WalkRhythm", "--as", "TestChat", "--mod", a, "--say", "La la la")
    check(talks(a) == [["Say_TestChat.module", "Say_TestHero.module"]] * 2 and starts(a), "two talking quirks stand side by side")
    run("quirk", "clone", "WalkRhythm", "--as", "OtherChat", "--mod", b, "--id", "ModB", "--say", "Hello")
    # accents
    source = a / "code/src/accents.c"
    run("quirk", "clone", "VoiceLoud", "--as", "TestBritish", "--mod", a, "--accent", "british")
    run("quirk", "clone", "VoiceLoud", "--as", "TestFrench", "--mod", a, "--accent", "french", "--voice", "VoiceSmall")
    mine, said = rows(a), source.read_text()
    check(int(mine["TestBritish"]["GrpVocVoiceType"]) == ltdkit.NOTHING and mine["TestFrench"]["GrpVocVoiceType"] == stock["VoiceSmall"]["GrpVocVoiceType"], "an accent alone changes nothing else of the voice")
    check('"TestBritish")) return LTD_BRITISH;' in said and '"TestFrench")) return LTD_FRENCH;' in said and (a / ltdkit.PLUGIN).is_file(), "two accents, one piece of code")
    run("quirk", "clone", "VoiceLoud", "--as", "TestFrench", "--mod", a)
    check("TestFrench" not in source.read_text() and "TestBritish" in source.read_text(), "an accent can be taken away again")
    # as a package
    src = tmp / "src"
    src.mkdir()
    (src / "mod.json").write_text(json.dumps({"id": "Accents", "name": "Accents", "version": "1.0.0", "author": "T", "description": "Test.", "gameVersion": "1.0.0"}))
    (src / "recipe.json").write_text(json.dumps({"steps": [
        {"do": "quirk clone", "source": "WalkFloat", "as": "PackHero", "say": ["Up!", "And away!"], "every": [5, 9], "title": "is packed"},
        {"do": "quirk clone", "source": "VoiceLoud", "as": "PackAccent", "accent": "german"}]}))
    run("pack", src, "--out", tmp / "p.ltdlmod")
    check("Needs LTDSDK 0.3.0" in json.loads(zipfile.ZipFile(tmp / "p.ltdlmod").read("mod.json"))["description"], "a package with a quirk says what it needs")
    run("compile", tmp / "p.ltdlmod", "--into", tmp / "ex")
    built = next(p.parent for p in (tmp / "ex").glob("*/mod.json"))
    check({"PackHero", "PackAccent"} <= set(rows(built)) and talks(built) == [["Say_PackHero.module"]] * 2 and starts(built) and (built / ltdkit.PLUGIN).is_file(), "and builds with its lines and its accent")
    # two mods
    run("merge-stage", tmp / "stage")
    check({"TestHero", "TestChat", "TestBritish", "OtherChat"} <= set(rows(a)) and talks(a) == [["Say_OtherChat.module", "Say_TestChat.module", "Say_TestHero.module"]] * 2 and starts(a), "the quirks of two mods work together")
    check(words(a, ltdkit.AI_TEXTS, "OtherChatWalk") == "Hello" and {number(x) for x in ("TestHero", "TestChat", "TestBritish", "OtherChat")} <= set(places(a)) and len(set(places(a).values())) == len(places(a)), "with their lines and their places in the save")
    alone = tmp / "alone"
    run(*[alone if x == a else x for x in hero], "--say", "One")
    run(*[alone if x == a else x for x in hero])
    check(talks(alone) == [[], []] and all(pack(alone).get("AI/%s.ainb" % w) == pack().get("AI/%s.ainb" % w) for w in talktree.WALKS) and "AI/Say_TestHero.module.ainb" not in pack(alone).names(), "without lines the game's walks are as they were")


def remembered(romfs, tmp):
    """0.3.0: pack puts the copies a mod was made with into the package, without a recipe.json."""
    def make(run, src):
        run("goods", "clone", "Guitar", "--as", "CatGuitar", "--mod", src, "--title", "wrong", "--about", "x")
        run("goods", "clone", "Guitar", "--as", "CatGuitar", "--mod", src, "--title", "cat guitar", "--about", "Purrs.", "--say", "Meow, meow!", "One more!")
        run("quirk", "clone", "WalkRhythm", "--as", "Chatterbox", "--mod", src, "--title", "talks", "--about", "Never stops.", "--say", "What a day!", "--every", "3", "7")
        run("quirk", "clone", "VoiceLoud", "--as", "British", "--mod", src, "--title", "has a British accent", "--about", "Tea?", "--accent", "british")
        run("food", "clone", "Apple pie", "--as", "MoonPie", "--mod", src, "--title", "Moon pie", "--about", "Far.", "--price", "650")
    src, steps = packed_same(romfs, tmp, make, ["goods clone", "quirk clone", "quirk clone", "food clone", "code build"])
    check(steps[0].get("title") == "cat guitar" and steps[0].get("say") == ["Meow, meow!", "One more!"], "with the options of the last time")
    (src / "recipe.json").write_text(json.dumps({"steps": [{"do": "code build"}]}))
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        ltdkit.main(["--romfs", romfs, "pack", str(src), "--out", str(tmp / "q.ltdlmod")])
    check("NOT in the package" in said.getvalue() and "goods clone CatGuitar" in said.getvalue(), "a recipe that leaves something out is told so")


def remembered_place(romfs, tmp):
    """The same with a building that got a look of its own."""
    def make(run, src):
        run("place", "clone", "ObjDrinkingFountain", "--as", "ObjMine", "--mod", src, "--price", "300")
        run("place", "look", "ObjMine", "--mod", src)
    packed_same(romfs, tmp, make, ["place clone", "place look"])


def packed_same(romfs, tmp, make, want):
    """Makes a mod with commands, packs it, builds the package: the same files as the mod has. The mod's folder and its steps."""
    run = lambda *a: ltdkit.main(["--romfs", romfs, *map(str, a)])
    src = tmp / "src"
    src.mkdir()
    (src / "mod.json").write_text(json.dumps({"id": "Mine", "name": "Mine", "version": "1.0.0", "author": "T", "description": "Test.", "gameVersion": "1.0.0"}))
    make(run, src)
    steps = ltdkit.read_recipe(src)["steps"]
    check([s["do"] for s in steps] == want, "every copy is noted, one made again only once: %s" % [s["do"] for s in steps])
    run("pack", src, "--out", tmp / "p.ltdlmod")
    run("compile", tmp / "p.ltdlmod", "--into", tmp / "ex")
    built = next(p.parent for p in (tmp / "ex").glob("*/mod.json"))
    files = lambda m: {p.relative_to(m / "romfs").as_posix(): p.read_bytes() for p in (m / "romfs").rglob("*") if p.is_file()}
    mine, theirs = files(src), files(built)
    check(sorted(mine) == sorted(theirs), "the package builds the same files (%d and %d)" % (len(mine), len(theirs)))
    def inside(raw):
        raw = zs.decompress(raw) if raw[:4] == b"\x28\xb5\x2f\xfd" else raw
        s = sarc.Sarc.parse(raw) if raw[:4] == b"SARC" else None
        return {n: s.get(n) for n in s.names()} if s else {"": raw}
    differ = []
    for k in mine:
        if k in theirs and mine[k] != theirs[k] and k != ltdkit.RESTBL_PATH:      # (an archive's files can lie in another order: a few bytes more or less)
            x, y = inside(mine[k]), inside(theirs[k])
            differ += ["%s %s" % (k, n) for n in sorted(set(x) | set(y)) if x.get(n) != y.get(n)]
    check(not differ, "with the same things inside: %s" % differ[:6])
    ltdkit.sync_restbl(built, romfs)
    check(files(built) == theirs, "and a size table that fits its own files")
    check((built / "plugin.dll").is_file() == (src / "plugin.dll").is_file(), "and its code, if it has any")
    return src, steps


def holes(romfs, tmp):
    """0.3.0: see-through parts of a shirt's picture are cut out of the shirt."""
    from PIL import Image
    run = lambda *a: ltdkit.main(["--romfs", romfs, *map(str, a)])
    src = tmp / "src"
    src.mkdir()
    (src / "mod.json").write_text(json.dumps({"id": "Holes", "name": "Holes", "version": "1.0.0", "author": "T", "description": "Test.", "gameVersion": "1.0.0"}))
    run("cloth", "clone", "ClothTopsTshirtHalfSimple", "--as", "ClothTopsHoley", "--mod", src, "--colors", "1")
    name = next((src / "romfs/Tex").glob("*_Alb.00.bntx.zs")).name[:-len(".bntx.zs")]
    base = name[:-len("_Alb.00")]
    mask = lambda m: bntx.Bntx.parse(zs.read(m / "romfs/Tex" / (base + "_Msk.bntx.zs"))).textures[0].image().convert("RGBA").getchannel("R")
    whole = mask(src)
    png = src / "tex/Tex" / (name + ".bntx.zs") / (name + ".png")
    png.parent.mkdir(parents=True)

    def paint(*spots):
        im = Image.new("RGBA", whole.size, (200, 40, 40, 255))
        for x, y in spots:
            im.paste((0, 0, 0, 0), (x - 12, y - 12, x + 12, y + 12))
        im.save(png)
        run("tex", "build", src / "tex", "--mod", src)

    paint((100, 200), (300, 200))
    m = mask(src)
    check(m.getpixel((100, 200)) < 20 and m.getpixel((300, 200)) < 20 and m.getpixel((200, 200)) > 235, "see-through parts of the picture are cut out of the shirt")
    seen = bntx.Bntx.parse(zs.read(src / "romfs/Tex" / (name + ".bntx.zs"))).textures[0].image().convert("RGBA")
    check(seen.getextrema()[3] == (255, 255) and seen.getpixel((112, 200))[0] > 150, "and the colour goes on under the edge")
    paint((100, 200))
    m = mask(src)
    check(m.getpixel((100, 200)) < 20 and m.getpixel((300, 200)) > 235, "a hole that is gone from the picture is gone from the shirt")
    (src / "recipe.json").write_text(json.dumps({"steps": [{"do": "cloth clone", "source": "ClothTopsTshirtHalfSimple", "as": "ClothTopsHoley", "colors": 1}, {"do": "tex build", "dir": "tex"}]}))
    run("pack", src, "--out", tmp / "p.ltdlmod")
    check("Needs LTDSDK 0.3.0" in json.loads(zipfile.ZipFile(tmp / "p.ltdlmod").read("mod.json"))["description"], "a package with such a shirt says what it needs")
    run("compile", tmp / "p.ltdlmod", "--into", tmp / "ex")
    built = next(p.parent for p in (tmp / "ex").glob("*/mod.json"))
    check(mask(built).tobytes() == m.tobytes(), "and the shirt built from it has the same hole")
    paint()
    check(mask(src).tobytes() == whole.tobytes(), "without holes the shirt is whole again")


def thread_values(romfs, tmp):
    """0.3.0: __thread values of a code mod are the plugin's own, in every thread."""
    import threading
    (tmp / "code/src").mkdir(parents=True)
    (tmp / "mod.json").write_text(json.dumps({"id": "T", "name": "T", "version": "1.0.0", "author": "T", "gameVersion": "1.0.0"}))
    (tmp / "code/src/t.c").write_text("""#include "ltdmod.h"
static __thread int zero; static __thread int seven = 7;
LTD_EXPORT int look(void) { int r = zero * 1000 + seven; zero++; seven++; return r; }
LTD_EXPORT int tomo_mod_init(const LtdApi *api) { return 1; }
""")
    ltdkit.main(["--romfs", romfs, "code", "build", str(tmp)])
    code = """import ctypes, sys, threading
go, old, new, d = threading.Event(), [], [], None
def wait(): go.wait(20); old.append((d.look(), d.look()))
first = [threading.Thread(target=wait) for _ in range(6)]
[t.start() for t in first]; d = ctypes.CDLL(sys.argv[1]); go.set(); [t.join() for t in first]
later = [threading.Thread(target=lambda: new.append((d.look(), d.look()))) for _ in range(20)]
[t.start() for t in later]; [t.join() for t in later]
print(set(old) | set(new), d.look())"""
    said = subprocess.run([sys.executable, "-c", code, str(tmp / ltdkit.PLUGIN)], capture_output=True, text=True, timeout=60).stdout.strip()
    check(said == "{(7, 1008)} 7", "a plugin's values for each thread: " + said)


def models(romfs, tmp):
    """model export / build: a longer nose and a new hairstyle on copies, and a .ltdlmod that carries them with clothes and paint."""
    mod, out = tmp / "mm", tmp / "mm" / "model"
    run = lambda *a: ltdkit.main(["--romfs", romfs, *map(str, a)])
    read = lambda root, name: bfres.Bfres.parse(zs.read(Path(root) / "Model" / (name + ".bfres.zs")))
    for n in ("MiiHead00", "MiiNose03", "MiiHairAll010", "MiiGlass02", "ClothTopsYshirtLong"):
        f = read(romfs, n)
        check(f.shapes() and f.build() == f.data, "%s built again without a change is the same file" % n)
    head, hair = read(romfs, "MiiHead00"), read(romfs, "MiiHairAll010")
    top = lambda s: max(p[1] for p in s.placed()[0])
    check(abs(top(head.shapes()[0]) - max(p[1] for p in head.shapes()[0].near()[0])) > 0.1 and top(head.shapes()[0]) < top(hair.shapes()[0]), "a head and hair are exported in the same place")
    run("part", "clone", "Nose01", "--as", "NoseTestM", "--mod", mod, "--id", "TestModel")
    run("part", "clone", "HairAll009", "--as", "HairTestM", "--mod", mod)
    rows = lambda root: byml.Document.parse(zs.read(Path(root) / ltdkit.PARTS_TABLE)).root
    row = lambda root, name: next(r for r in rows(root) if r["FileName"] == name)
    look = lambda name, field="ModelUnit": row(mod / "romfs", name)[field]["Fmdb"].rsplit("/", 1)[-1][:-5]
    nose, hat = look("NoseTestM"), look("HairTestM", "ModelUnitForHat")
    check(row(mod / "romfs", "HairTestM")["ModelUnit"]["PhivePhcl"] == row(romfs, "HairAll009")["ModelUnit"]["PhivePhcl"] != "", "a copied hairstyle swings like the original")
    run("model", "export", nose, "--mod", mod, "--out", out)
    run("model", "export", look("HairTestM"), "--mod", mod, "--out", out)
    files = {f.stem: f for f in out.rglob("*.obj")}
    before = {f: f.read_bytes() for f in (mod / "romfs").rglob("*") if f.is_file()}
    check({nose, look("HairTestM"), hat} <= set(files) and run("model", "build", out, "--mod", mod) == 1 and all(f.read_bytes() == b for f, b in before.items()), "exported and built without a change: nothing is written")
    mesh = bfres.from_obj(files[nose].read_text(encoding="utf-8"))
    name = next(n for n in mesh if n.startswith("Nose__"))
    p, n, u, tri = mesh[name]
    mesh[name] = ([(x, y, z * 3) for x, y, z in p] + [(0.0, 0.0, 1.0), (0.1, 0.0, 1.0), (0.0, 0.1, 1.0)], n + [(0.0, 0.0, 1.0)] * 3, u + [(0.5, 0.5)] * 3, tri + [(len(p), len(p) + 1, len(p) + 2)])
    files[nose].write_text(bfres.to_obj(mesh), encoding="utf-8")
    hats = bfres.from_obj(files[hat].read_text(encoding="utf-8"))
    files[hat].write_text(bfres.to_obj({k: ([(x, y * 1.2, z) for x, y, z in m[0]], *m[1:]) for k, m in hats.items()}), encoding="utf-8")
    run("model", "build", out, "--mod", mod)
    new, old = read(mod / "romfs", nose), read(romfs, row(romfs, "Nose01")["ModelUnit"]["Fmdb"].rsplit("/", 1)[-1][:-5])
    a, b = {s.name: s for s in new.shapes()}, {s.name: s for s in old.shapes()}
    check(ltdkit.same_mesh(a[name].placed(), mesh[name]) and all(a[name].triangles(k) == a[name].triangles() for k in range(a[name].lods)) and new.build() == new.data, "the new shape is in the model, near and far")
    check(all(a[k].buffers == b[k].buffers and [m["raw"] for m in a[k].meshes] == [m["raw"] for m in b[k].meshes] for k in b if k != name), "the model's other shapes stay as they are")
    r = row(mod / "romfs", "HairTestM")
    check(r["ModelUnitForHat"]["PhivePhcl"] != "" and r["ModelUnit"]["PhivePhcl"] != "" and [x for x in rows(mod / "romfs") if x["FileName"] not in ("NoseTestM", "HairTestM")] == rows(romfs), "a new shape keeps swinging, and so does everything else")
    check(not any((Path(romfs) / "Model" / f.name).is_file() for f in (mod / "romfs/Model").iterdir()), "model build changes the copies, not the game's models")
    text = files[nose].read_text(encoding="utf-8")
    for bad, what in ((text.replace("o " + name, "o Something"), "an object that is no shape of the model"), (text.replace("o NoseLine", "o Nose__mt_Nose.001\no NoseLine") + "o %s.002\nf 1/1/1 2/2/2 3/3/3\n" % name, "two objects for one shape")):
        files[nose].write_text(bad, encoding="utf-8")
        try:
            run("model", "build", out, "--mod", mod)
            check(False, "model build refuses " + what)
        except SystemExit as e:
            check(isinstance(e.code, str), "model build refuses " + what)
    files[nose].write_text(text, encoding="utf-8")
    # the eyes and the mouth are on a sheet in front of the head: it follows a wider head
    run("part", "clone", "Faceline00", "--as", "FaceTestM", "--mod", mod)
    face = look("FaceTestM")
    run("model", "export", face, "--mod", mod, "--out", out)
    files[face] = next(out.rglob(face + ".obj"))
    heads = bfres.from_obj(files[face].read_text(encoding="utf-8"))
    skin, sheet = (next(n for n in heads if n.startswith(k)) for k in ("Head__", "Mask__"))
    wide = ([(x * 1.6, y, z) for x, y, z in heads[skin][0]], *heads[skin][1:])
    files[face].write_text(bfres.to_obj({skin: wide, sheet: heads[sheet]}), encoding="utf-8")
    run("model", "build", out, "--mod", mod)
    got = {s.name: s.placed() for s in read(mod / "romfs", face).shapes()}
    check(bfres.covered(heads[sheet], heads[skin]) == 0 < bfres.covered(heads[sheet], wide) and bfres.covered(got[sheet], got[skin]) == 0
          and all(abs(p[0] - q[0]) + abs(p[1] - q[1]) < 1e-5 for p, q in zip(got[sheet][0], heads[sheet][0])), "a wider head does not hide the eyes: their sheet moves to the front, and only that way")
    done = (mod / "romfs/Model" / (face + ".bfres.zs")).read_bytes()
    check(run("model", "build", out, "--mod", mod) == 1 and (mod / "romfs/Model" / (face + ".bfres.zs")).read_bytes() == done, "building again changes nothing")
    # the whole way a player gets it: pack, then compile against their own game
    from PIL import Image
    run("cloth", "clone", "cat-ear cap", "--as", "ClothTestCap", "--title", "Test cap", "--colors", 1, "--mod", mod, "--lang", "USen")
    run("part", "clone", "Eye009", "--as", "EyeTestM", "--mod", mod)
    run("tex", "export", ltdkit.PARTS_PACK, "--name", "EyeTestM", "--mod", mod, "--out", mod / "tex")
    png = next((mod / "tex").rglob("*.png"))
    im = Image.open(png).convert("RGBA")
    im.paste((255, 0, 0, 255), (0, 0, 64, 64))
    im.save(png)
    run("tex", "build", mod / "tex", "--mod", mod)
    (mod / "recipe.json").write_text(json.dumps({"steps": [
        {"do": "part clone", "source": "Nose01", "as": "NoseTestM"}, {"do": "part clone", "source": "HairAll009", "as": "HairTestM"},
        {"do": "cloth clone", "source": "cat-ear cap", "as": "ClothTestCap", "title": "Test cap", "colors": 1, "lang": "USen"},
        {"do": "part clone", "source": "Faceline00", "as": "FaceTestM"}, {"do": "part clone", "source": "Eye009", "as": "EyeTestM"}, {"do": "tex build", "dir": "tex"}, {"do": "model build", "dir": "model"}]}), encoding="utf-8")
    (mod / "miis").mkdir()
    (mod / "miis/a.ltd").write_bytes(made_up_mii().ltd())
    (mod / "miis/notes.txt").write_text("not a Mii", encoding="utf-8")
    run("pack", mod, "--out", tmp / "m.ltdlmod")
    with zipfile.ZipFile(tmp / "m.ltdlmod") as z:
        names = z.namelist()
        packed = {n: bfres.from_obj(z.read(n).decode("utf-8")) for n in names if n.endswith(".obj")}
    check(sorted(list(m) for m in packed.values()) == sorted([[name], list(hats), [skin]]) and len(names) == 7, "a .ltdlmod holds the changed shapes and pictures only")
    run("compile", tmp / "m.ltdlmod", "--into", tmp / "kit")
    built = tmp / "kit/TestModel"
    check((built / "miis/a.ltd").read_bytes() == (mod / "miis/a.ltd").read_bytes() and len(list((built / "miis").iterdir())) == 1, "and the Mii files a code mod reads")
    listing = lambda d: {f.relative_to(d).as_posix() for f in d.rglob("*") if f.is_file()}
    differs = [f for f in sorted(listing(mod / "romfs")) if f.endswith(".zs") and (built / "romfs" / f).is_file() and zs.read(mod / "romfs" / f) != zs.read(built / "romfs" / f)]
    alike = lambda f: all(s.name == o.name and s.strides == o.strides and ltdkit.same_mesh(s.near(), o.near()) for s, o in zip(*(bfres.Bfres.parse(zs.read(d / "romfs" / f)).shapes() for d in (mod, built))))
    differs = [f for f in differs if not (f.startswith("Model/") and alike(f)) and not f.startswith("System/")]   # numbers are rounded in an OBJ file
    check(listing(mod / "romfs") == listing(built / "romfs") and not differs, "and gives the same mod on the player's PC" + "".join(" " + f for f in differs))
    mine, theirs = (json.loads((d / "mod.json").read_text(encoding="utf-8")) for d in (mod, built))
    check(all(sorted(mine[k], key=str) == sorted(theirs[k], key=str) for k in ("clothes", "parts")), "with the same clothes and parts in its mod.json")


def rigs(romfs, tmp):
    """Bones and animations: a model and its .glb, and a Mii's walk with another arm."""
    run = lambda *a: ltdkit.main(["--romfs", romfs, *map(str, a)])
    raw = lambda name, root=romfs: zs.read(Path(root) / "Model" / (name + ".bfres.zs"))
    for n in ("Supermarket", "PhotoStudio", "BodySkeleton"):
        if not (Path(romfs) / "Model" / (n + ".bfres.zs")).is_file():
            continue
        data = raw(n)
        r = rig.Rig(data)
        check(r.build() == data and bfres.Bfres.parse(data).build() == data, "%s: read and built without a change is the same file" % n)
    data = raw("Supermarket")
    r, model = rig.Rig(data), rig.Rig(data).models()[0]
    old = r.bones(model)
    r.add_bones(model, [("TestArm", 0, (1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 1.0, 2.0, 3.0)), ("TestHand", len(old), (1.0, 1.0, 1.0, 0.0, 0.5, 0.0, 0.0, 1.0, 0.0))])
    turn = [(0, 0.0, 0.1), (30, 3.0, 0.1), (60, 6.0, 0.1)]
    r.set_animation("TestTurn", 60, True, {"TestArm": ((None,) * 3 + (0.0,) * 3 + (None,) * 3, {4: turn}, 0)})
    again = rig.Rig(r.build())
    check(again.bones(model)[:len(old)] == old and [b[:2] for b in again.bones(model)[len(old):]] == [("TestArm", 0), ("TestHand", len(old))], "new bones are behind the old ones")
    numbers, curves, _ = again.tracks("TestTurn")["TestArm"]
    check(again.animations()["TestTurn"][1:] == (60, True) and abs(rig.value(curves[4], 30) - 3) < 1e-3 and abs(rig.value(curves[4], 15) - 1.5) < 0.05, "a new animation moves a new bone")
    check([len(s.near()[0]) for s in bfres.Bfres.parse(r.build()).shapes()] == [len(s.near()[0]) for s in bfres.Bfres.parse(data).shapes()], "the shapes are still all there")
    out, mod = tmp / "rg", tmp / "rgmod"
    run("model", "export", "Supermarket", "--rig", "--out", out)
    glb = next(out.rglob("*.glb"))
    check(run("model", "build", out, "--mod", mod) == 1 and not (mod / "romfs").exists(), "a model exported with its bones and built without a change: nothing is written")
    glb.unlink()
    # a Mii's walk
    film = "Model/AnimationProduct.bfres.zs"
    for n in ("Walk", "WaitHandOnWaistH0W0"):
        run("model", "export", "AnimationProduct", "--rig", "--animation", n, "--out", out)
    check(sorted(p.stem for p in out.rglob("*.glb")) == ["WaitHandOnWaistH0W0", "Walk"] and run("model", "build", out, "--mod", mod) == 1 and not (mod / "romfs").exists(), "animations of the Miis: the same")
    walk = next(out.rglob("Walk.glb"))
    before = walk.read_bytes()

    def edited(blob, change):                                  # a .glb with another content
        size = struct.unpack_from("<I", blob, 12)[0]
        doc, body = json.loads(blob[20:20 + size]), bytearray(blob[28 + size:])
        change(doc, body)
        text = json.dumps(doc).encode()
        text += b" " * (-len(text) % 4)
        return struct.pack("<3I", 0x46546C67, 2, 28 + len(text) + len(body)) + struct.pack("<2I", len(text), 0x4E4F534A) + text + struct.pack("<2I", len(body), 0x004E4942) + body

    def lift(doc, body):                                       # the left arm keeps still, turned to another side
        node = next(k for k, x in enumerate(doc["nodes"]) if x["name"] == "Arm_1_L")
        moves = doc["animations"][0]
        for c in moves["channels"]:
            if c["target"] == {"node": node, "path": "rotation"}:
                a = doc["accessors"][moves["samplers"][c["sampler"]]["output"]]
                at = doc["bufferViews"][a["bufferView"]].get("byteOffset", 0) + a.get("byteOffset", 0)
                for k in range(a["count"]):
                    struct.pack_into("<4f", body, at + 16 * k, 0.0, 0.6, 0.0, 0.8)
    walk.write_bytes(edited(before, lift))
    run("model", "build", out, "--mod", mod)
    a, b = rig.Rig(raw("AnimationProduct")), rig.Rig(raw("AnimationProduct", mod / "romfs"))
    x, y = a.tracks("Walk"), b.tracks("Walk")
    rest = (1.0,) * 3 + (0.0,) * 6
    far = lambda p, q: max(abs(v - w) for f in range(33) for m, o in zip(rig.matrix(rig.pose(p, rest, f)), rig.matrix(rig.pose(q, rest, f))) for v, w in zip(m, o))
    check(list(x) == list(y) and [k for k in x if far(x[k], y[k]) > 1e-4] == ["Arm_1_L"] and not y["Arm_1_L"][1], "only the arm that was changed in the .glb is different")
    check(any(v[2] for v in y.values()) and all(x[k][2] == y[k][2] for k in x), "every bone keeps its own size flag (without it, tall and wide Miis lose their heads)")
    check(a.animations().keys() == b.animations().keys() and all(a.tracks(n) == b.tracks(n) for n in ("WalkAngry", "WaitHandOnWaistH0W0", "GreetHand") if n in a.animations()), "the other animations stay as they are")
    check(len(b.data) > len(a.data) and run("model", "build", out, "--mod", mod) == 1, "building again changes nothing")
    walk.rename(walk.with_name("WalkMine.glb"))
    run("model", "build", out, "--mod", mod)
    c = rig.Rig(raw("AnimationProduct", mod / "romfs"))
    check(set(c.animations()) - set(a.animations()) == {"WalkMine"} and c.animations()["WalkMine"][1] == a.animations()["Walk"][1], "a file with a new name adds an animation")

    def still(doc, body):                                      # a bone without a movement, as Blender leaves it out
        node = next(k for k, x in enumerate(doc["nodes"]) if x["name"] == "Waist")
        moves = doc["animations"][0]
        moves["channels"] = [c for c in moves["channels"] if c["target"]["node"] != node]
    mine = walk.with_name("WalkMine.glb")
    mine.with_name("WalkStill.glb").write_bytes(edited(mine.read_bytes(), still))
    run("model", "build", out, "--mod", mod)
    full = rig.Rig(raw("AnimationProduct", mod / "romfs"))
    check(set(full.tracks("WalkStill")) == set(x) and not full.tracks("WalkStill")["Waist"][1], "a new animation names every bone, also the ones that keep still (or they stay as the animation before left them)")
    check(run("model", "build", out, "--mod", mod) == 1, "and building it again changes nothing")
    mine.with_name("WalkStill.glb").unlink()

    def more(doc, body):
        doc["nodes"].append({"name": "Tail"})
        next(n for n in doc["nodes"] if n["name"] == "Arm_1_L").setdefault("children", []).append(len(doc["nodes"]) - 1)
        for s in doc["skins"]:
            s["joints"].append(len(doc["nodes"]) - 1)
            s.pop("inverseBindMatrices", None)
    walk.write_bytes(edited(before, more))
    try:
        run("model", "build", out, "--mod", mod)
        check(False, "a new bone for a Mii is refused")
    except SystemExit as e:
        check("Tail" in str(e.code), "a new bone for a Mii is refused")


def buildings(romfs, tmp):
    """The example own-buildings: packed from its sources, compiled as on a player's PC."""
    run = lambda *a: ltdkit.main(["--romfs", romfs, *map(str, a)])
    src, name = tmp / "own", "OwnBuildings"
    shutil.copytree(HERE / "examples" / "own-buildings", src, ignore=shutil.ignore_patterns("*.dll", "*.so", "romfs"))
    run("pack", src, "--out", tmp / "own.ltdlmod")
    with zipfile.ZipFile(tmp / "own.ltdlmod") as z:
        inside = z.namelist()
        glb = next(z.read(n) for n in inside if n.endswith(".glb"))
        says, recipe = json.loads(z.read("mod.json"))["description"], json.loads(z.read("recipe.json"))
        later = dict(recipe, sdk="99.0.0", steps=[{"do": "dance build", "dir": "dance"}])
        rest = {n: z.read(n) for n in inside if n != "recipe.json"}
    needs = ltdkit.NEEDS % "0.2.1"
    check(says.endswith(needs) and recipe["sdk"] == ltdkit.VERSION, "the package says which LTDSDK it needs")
    for step in ("dance build", "place clone"):                # a step, and an option, that this LTDSDK does not know
        later["steps"] = [{"do": step, "source": "FacilitySupermarket", "as": "FacilityX", "dance": "yes"}]
        with zipfile.ZipFile(tmp / "later.ltdlmod", "w") as z:
            for n, raw in {**rest, "recipe.json": json.dumps(later).encode()}.items():
                z.writestr(n, raw)
        try:
            run("compile", tmp / "later.ltdlmod", "--into", tmp / "later")
            check(False, "a mod of a later LTDSDK is refused")
        except SystemExit as e:
            check("made with LTDSDK 99.0.0" in str(e.code).splitlines()[-1], "a mod of a later LTDSDK: the last line says what to do (%s)" % step)
    check(not any(n.endswith((".zs", ".dll", ".so", ".bgyml")) for n in inside) and "settings.txt" in " ".join(inside), "the example's package holds sources only: " + ", ".join(sorted(Path(n).name for n in inside)))
    check(sorted(p.name for p in gltf.Scene(glb).parts) == sorted(p.name for p in gltf.Scene(next(src.rglob("*.glb")).read_bytes()).parts), "and only the example's own objects of the model")
    run("compile", tmp / "own.ltdlmod", "--into", tmp / "kit")
    mod = tmp / "kit" / name
    root = mod / "romfs"
    check(json.loads((mod / "mod.json").read_text(encoding="utf-8"))["description"] == says[:-len(needs)].strip(), "which is not in the list of mods any more")
    pack = lambda key: sarc.Sarc.parse(zs.read(root / ("Pack/Actor/%s.pack.zs" % key)))
    rows = {r["Key"]: r for r in byml.Document.parse(zs.read(root / "RSDB/Actor.Product.100.rstbl.byml.zs")).root}
    info = next(m for m in byml.Document.parse(zs.read(root / "RSDB/ModelInfo.Product.100.rstbl.byml.zs")).root if m["__RowId"] == rows["FacilityCornerCafe"]["ComponentsKey"]["ModelInfoRef"])
    look = info["Fmdb"].split("/")[-3]
    new, old = rig.Rig(zs.read(root / "Model" / (look + ".bfres.zs"))), rig.Rig(zs.read(Path(romfs) / "Model/Supermarket.bfres.zs"))
    a, b = ([x[0] for x in r.bones(r.models()[0])] for r in (old, new))
    shapes = lambda r: [s.name for s in bfres.Bfres.parse(r.build()).shapes()]
    check(look != "Supermarket" and b[:len(a)] == a and sorted(b[len(a):]) == ["Cup", "Spoon"] and sorted(set(shapes(new)) - set(shapes(old))) == ["Coffee", "Coffee__Cup"] and set(shapes(old)) < set(shapes(new)) and "Auto" in new.animations(), "the cafe has a model of its own with new bones, shapes and an animation")
    cafe = pack("FacilityCornerCafe")
    lamps = [byml.Document.parse(cafe.get(n)).root for n in cafe.names() if n.startswith("Component/SwitchOnOffSetting/")]
    play = byml.Document.parse(cafe.get(ltdkit.ANIMATION_SETTING % "FacilityCornerCafe")).root
    check(all(x["ASSlot"] == 1 for x in lamps) and play["AnimInfo"]["Auto"]["Array"][0]["SkeletalAnim"] == "Auto", "it plays the animation, and its lamps leave it alone")
    text = {lang: ltdkit.load_archive(root, lang) for lang in ltdkit.LANGS}
    names = {lang: msbt.Msbt.parse(s.get("ReplaceMsg/MapObjectFacility_Name.msbt")) for lang, s in text.items()}
    check(all({"OwnBuildings_CornerCafe", "OwnBuildings_JudgmentBay"} <= set(m.labels.values()) for m in names.values()), "both have a name in all %d languages" % len(names))
    signs = {x.name[len(look):]: (x.width, x.height, bntx.gfx_name(x.gfx)) for p in (root / "Tex").glob(look + "*Sign*.bntx.zs") for x in bntx.Bntx.parse(zs.read(p)).textures}
    check(signs["_FloorSignDeco_Alb"] == (2048, 2048, "ASTC_4x4_SRGB") and signs["_FloorSignDeco_Nrm"][2] == "BC5_SNORM", "the sign has the size and the format of the recipe, its relief keeps the game's")
    listed = {u["key"] for u in json.loads((mod / "mod.json").read_text(encoding="utf-8")).get("unlocks", [])}
    check({"FacilityCornerCafe", "FacilityJudgmentBay"} <= set(rows) and listed == {"FacilityCornerCafe", "FacilityJudgmentBay"}, "and the launcher knows what to unlock")
    check((mod / ltdkit.PLUGIN).is_file() and (mod / "settings.txt").is_file(), "the code is built, with its settings next to it")


def examples(romfs, tmp):
    """Every example packs with everything it needs, and builds from its package."""
    run = lambda *a: ltdkit.main(["--romfs", romfs, *map(str, a)])
    for src in sorted(p.parent for p in (HERE / "examples").glob("*/mod.json")):
        if src.name == "own-buildings":                        # (has a part of its own)
            continue
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            run("pack", src, "--out", tmp / (src.name + ".ltdlmod"))
        with zipfile.ZipFile(tmp / (src.name + ".ltdlmod")) as z:
            inside = set(z.namelist())
        check({p.relative_to(src).as_posix() for p in (src / "code/src").rglob("*") if p.is_file()} <= inside and "NOT in the package" not in said.getvalue(), "%s: all of its code is in the package" % src.name)
        with contextlib.redirect_stdout(said):
            run("compile", tmp / (src.name + ".ltdlmod"), "--into", tmp / "ex")
        built = next(p.parent for p in (tmp / "ex").glob("*/mod.json") if json.loads(p.read_text(encoding="utf-8"))["compiledFrom"]["file"] == src.name + ".ltdlmod")
        check((built / ltdkit.PLUGIN).is_file() or not (src / "code").is_dir(), "%s: builds from its package" % src.name)
        check(("Needs LTDSDK" in json.loads(zipfile.ZipFile(tmp / (src.name + ".ltdlmod")).read("mod.json"))["description"]) == (src.name in ("free-mii-parts", "code-probe", "own-accessories", "own-gifts", "own-dreams", "own-page", "questions-and-events")), "%s: says what it needs" % src.name)


def refused(fn, *a):
    try:
        fn(*a)
    except ValueError:
        return True
    return False


def made_up_mii():
    details = [struct.pack("<i", v) for v in (3, 1, 8, 5, 2, 28, 25, 0, 28, 5)] + [struct.pack("<I", h) for h in (1, 2, 3, 4)] + [struct.pack("<i", v) for v in (1999, 29, 0, 2)]
    paint = (miifile.ZSTD + b"canvas" * 9, miifile.ZSTD + b"texture" * 9)
    return miifile.Mii(miifile.new_id() + bytes(range(136)), miifile.to_raw("Zo\u00eb \u30df\u30fc", 64), miifile.to_raw("", 128), details, [1, 0, 1], paint)


def mii_files():
    """A made-up Mii through .ltd and .ltdmii, and the files that must be refused (replacing a resident needs a real save: see the launcher)."""
    check(gamedata.name_hash("Player.Money") == 0x365FAB1F and gamedata.name_hash("Mii.Name.Name") == 0x2499BFDA, "save fields are found by name")
    check(miifile.PERSONAL[:2] == (0x43CD364F, 0xCD8DBAF8) and miifile.PAINT[:3] == (0x4C9819E4, 0xDECC8954, 0x23135BC5), "the Mii file's fields are ShareMii's")
    ids = {miifile.new_id() for _ in range(200)}
    check(len(ids) == 200 and all(i[8] & 0xC0 == 0x80 for i in ids), "new Mii ids carry the mark the game checks")
    m = made_up_mii()
    same = lambda a, b: (a.look, a.names, a.calls, a.details, a.love, a.paint) == (b.look, b.names, b.calls, b.details, b.love, b.paint)
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "a.ltd").write_bytes(m.ltd())
        check(same(miifile.Mii.read(d / "a.ltd"), m) and miifile.Mii.read(d / "a.ltd").name == "Zo\u00eb \u30df\u30fc", "a .ltd file comes back the same, face paint included")
        fields = {miifile.APPEARANCE: m.look, miifile.NAME: m.names, miifile.CALL: m.calls, **dict(zip(miifile.PERSONAL, m.details))}
        (d / "a.ltdmii").write_bytes(m.ltdmii(fields))
        check(same(miifile.Mii.read(d / "a.ltdmii"), m), "a .ltdmii file comes back the same")
        good, bad = miifile.Mii(m.look, m.names, m.calls, m.details, m.love).ltd(), 0
        for data in (b"", b"{", b"[]", good[:200], b"\x09" + good[1:], good[:160] + struct.pack("<i", 9) + good[164:], good[:8] + bytes(16) + good[24:],
                     good[:232] + bytes(64) + good[296:], b"\x03\x01\x01" + good[3:], b'{"format": "ltdsdk-mii", "fields": 3}'):
            (d / "x.ltd").write_bytes(data)
            bad += refused(miifile.Mii.read, d / "x.ltd")
        check(bad == 10, "damaged Mii files are refused")


def mii_look():
    """A Mii's look and what goes beyond the editor's limits (miilook.py). The numbers in front of the lines were made by the example mod in the game."""
    for number, words in ((0x0C8540EA, "eyes.left.colour=#00FF66"), (0x35946777, "eyes.left.colour=#00FF66 eyes.left.height=-5"),
                          (0x11A55B32, "eyebrows.size=5 eyebrows.rotation=22 eyebrows.spacing=11 ears.spacing=-4 ears.height=-16"),
                          (0xCEF72EBE, "eyes.left.colour=#00FF66 eyes.left.size=2 eyes.left.stretch=2 eyes.rotation=8 eyes.left.rotation=2 eyes.left.spacing=2 eyes.left.height=-4")):
        extras = miilook.read_words(words)
        check(miilook.number_of(extras) == number and miilook.words_of(extras) == words, "an extras line gets the same number as in the game: %08x" % number)
    look = bytearray(miifile.new_id() + "no name".encode("utf-16-le").ljust(22, b"\0") + bytes(114))
    for f in miilook.FIELDS.values():
        look[f["offset"]] = f["min"]
    look = bytes(look)
    new, more = miilook.change(look, {}, {"eye_height": "-5", "left_eye_colour": "#FF0000", "eyebrow_size": "8", "hair_colour": "#F00C0A", "mouth_spacing": "3", "right_eye_size": "4"})
    check(miilook.get(new)["eye_height"] == 0 and miilook.get(new)["eyebrow_size"] == 8 and miilook.get(new)["hair_colour"] == 20, "the look keeps the nearest numbers the game knows")
    check(miilook.words_of(more) == "hair.colour=#F00C0A eyes.left.colour=#FF0000 eyes.right.size=4 eyes.height=-5 mouth.spacing=3", "and the extras hold the rest")
    check(miilook.show_extras(more) == {"hair_colour": "#F00C0A", "left_eye_colour": "#FF0000", "right_eye_size": "+4", "eye_height": "-5", "mouth_spacing": "+3"}, "with the names of mii set")
    again, less = miilook.change(new, more, {"eye_height": "7", "left_eye_colour": "off", "right_eye_size": "0", "hair_colour": "4", "mouth_spacing": "0"})
    check(miilook.get(again)["eye_height"] == 7 and miilook.get(again)["hair_colour"] == 4 and less == {}, "normal numbers take the extras away again")
    bad = sum(refused(miilook.change, look, {}, {k: v}) for k, v in (("eye_height", "-61"), ("eye_colour", "#12345"), ("eye_colour", "100"), ("left_nose_size", "2"), ("eyes_up", "1"), ("eye_size", "big"),
                                                                     ("beard_size", "2"), ("mole_colour", "#112233"), ("eye_height", "off")))
    check(bad == 9, "wrong names, colours and numbers are refused")
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / miilook.EXTRAS_FILE
        number = miilook.add_line(f, more)
        check(miilook.add_line(f, more) == number and len(f.read_text().splitlines()) == 1 and miilook.read_lines(f) == {number: more}, "the same extras are written once")
        f.write_text("%08x eyes.height=9\n" % number)
        check(miilook.add_line(f, more) == number + 1 and len(miilook.read_lines(f)) == 2, "a number that is taken by other extras is not used")
    named = miilook.with_ticket(new, number)
    check(miilook.ticket(named) == number and named[16:38].decode("utf-16-le") == "FM%08x\0" % number and miilook.with_ticket(named, 0) == new, "the look's inner name holds the number, and gets its old words back")
    check(miilook.ticket(new) == 0 and miilook.with_ticket(new, 0) == new, "a look without extras stays as it is")
    check(miilook.read_words("eyes.left.colour=#FF0000 nose.left.size=3 eyes.size=99 rm.x=1 hair.size=2 eyes.colour=red mole.spacing=-4") == {("eyes", "colour", "left"): 0xFF0000, ("mole", "spacing", ""): -4},
          "what is no extra is left out of somebody else's file")
    check(len(miilook.COMMON) == 100 and miilook.nearest(0xFFFFFF) == 99 and miilook.nearest(0x010101) == 8, "the game's 100 colours")


def synthetic_library():
    """ltdsdk.py without a game: what it writes for the commands, and what it refuses."""
    import ltdsdk
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        mod = ltdsdk.Mod("My mod", author="Me", folder=tmp)
        mod.food("Pizza", "PizzaRoll", title="pizza roll", price=450)
        mod.setting("loud", "toggle", "Loud", default=True)
        mod.when("marry", say='{mii} and {other}: "love"?\nYes', money=5000)
        mod.when("new day", ask="Motto?", examples=["a", "b"], keep="motto", once=True, say="[[motto]]")
        src = tmp / "src"
        src.mkdir()
        mod._write(src)
        steps = json.loads((src / "recipe.json").read_text(encoding="utf-8"))["steps"]
        check(steps == [{"do": "food clone", "source": "Pizza", "as": "PizzaRoll", "title": "pizza roll", "price": 450}, {"do": "code build"}], "library: the same recipe as the commands")
        c = (src / "code" / "src" / "ltdsdk_events.c").read_text(encoding="utf-8")
        check(r'{mii} and {other}: \"love\"\077\nYes' in c and "ltd_on(LTD_MARRY, event0)" in c and "!*answer && ltd_type(" in c, "library: events as C code")
        check(json.loads((src / "settings.json").read_text(encoding="utf-8"))["settings"][0]["id"] == "loud", "library: settings")
        mod.dream("Nap", [{"seconds": 2, "do": [{"mii": "others", "say": {"en": "Shh", "de": "Pst"}, "size": 2}]}], miis=3, prize="PizzaRoll")
        (tmp / "src2").mkdir()
        mod._write(tmp / "src2")
        do = [s["do"] for s in json.loads((tmp / "src2/recipe.json").read_text(encoding="utf-8"))["steps"]]
        check(do == ["food clone", "dream build", "code build"] and json.loads((tmp / "src2/dreams/Nap.json").read_text(encoding="utf-8"))["miis"] == 3, "library: a dream, after its prize")
        page = mod.page("Weather", keys="zl + R")
        page.tab("Sky")
        page.switch("Rain", keep="rain", on=True)
        page.choice("Season", keep="season", answers=["Spring", 'The "best"'], first='The "best"')
        page.tab("Now")
        page.text("Name", keep="storm", first="Sunny")
        page.button("Report", "Show", say="[[storm]]?", money=-100)
        page.tab("Empty")
        mod.when("new day", say="Rain!", only_if={"rain": "on"})
        (tmp / "src3").mkdir()
        mod._write(tmp / "src3")
        steps = json.loads((tmp / "src3/recipe.json").read_text(encoding="utf-8"))["steps"]
        c = (tmp / "src3/code/src/ltdsdk_events.c").read_text(encoding="utf-8")
        check(steps[-2:] == [{"do": "page add", "page": "MymodPage"}, {"do": "code build"}] and ltdkit.pages.NAME.match("MymodPage"), "library: a page is a step of its own")
        check('ltd_on_keys(LTD_KEY_ZL | LTD_KEY_R, page0, 0)' in c and c.count("ltd_page_tab(") == 3 and 'ltd_remembered(0, key, "The \\"best\\"")' in c
              and "if (what == v3) { ltd_say(" in c and 'if (strcmp(kept("rain"), "on") != 0) return;' in c, "library: a page as C code")
        faces = ltdkit.dreams.FACES
        check(len(faces) == len(set(faces)) == 75 and faces[4] == "Smile", "dreams: the faces")
        ltdkit.dreams.check({"dream": "Short", "chance": 100000, "scenes": [{"do": [{"mii": 0, "say": "Hi"}]}]})      # what the guide says for trying a dream
        check(True, "dreams: a very big chance")
        for wrong in (lambda: mod.when("mary", say="x"), lambda: mod.when("new day", say="{mii}"), lambda: mod.when("birthday", say="{other}"), lambda: mod.when("birthday", ask="x"),
                      lambda: mod.dream("Two words", [{}]), lambda: mod.dream("Short", []), lambda: mod.dream("Short", [{"do": [{"mii": 1, "say": "no such Mii"}]}]),
                      lambda: mod.dream("Short", [{"do": [{"face": "Happy"}]}]), lambda: mod.dream("Short", [{"do": [{"turn": 90}]}]), lambda: mod.dream("Short", [{"seconds": "two"}]),
                      lambda: mod.step("text build", "x"), lambda: mod.code("no.c"), lambda: mod.page("X", keys="L+Q"),
                      lambda: page.switch("Again", keep="rain"), lambda: page.switch("X", keep="two words"), lambda: page.button("X", "X"), lambda: page.choice("X", keep="x", answers=range(13)),
                      lambda: mod.page("X").choice("X", keep="x", answers=["a"], first="b"), lambda: [page.switch("X", keep="k%d" % i) for i in range(7)], lambda: mod.sign("no.png", "ClothHeadwearNo"), lambda: ltdsdk.Mod("!")):
            try:
                wrong()
            except ltdsdk.ModError:
                continue
            raise Failed("FAIL: library: it took something wrong")
        check(True, "library: mistakes are refused")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--romfs")
    ap.add_argument("--synthetic-only", action="store_true")
    ap.add_argument("--part", help="only one part of the tests with the game's files: clothes, mii_parts, textures, sounds, layouts, new_things, quirks, remembered, remembered_place, holes, thread_values, models, trees, rigs, buildings, examples")
    a = ap.parse_args()
    if a.part:
        with tempfile.TemporaryDirectory() as tmp:
            globals()[a.part](str(ltdkit.find_romfs(a.romfs)), Path(tmp))
        print("%d checks passed (only %s)" % (PASSED, a.part))
        return
    synthetic()
    ltdlmod_patches()
    merge_checks()
    mod_settings_checks()
    synthetic_data()
    synthetic_textures()
    synthetic_sound()
    synthetic_opus()
    synthetic_layout()
    synthetic_walls()
    synthetic_fonts()
    synthetic_models()
    synthetic_library()
    mii_files()
    mii_look()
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
    try:
        main()
    except Failed as e:
        sys.exit(str(e))
