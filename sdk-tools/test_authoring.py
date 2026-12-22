"""Black-box tests for the local LTDSDK authoring commands."""
from pathlib import Path
import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile

CLI = Path(__file__).with_name("ltdmod.py")
EXAMPLE = CLI.parent / "examples" / "prototype-content.json"


def synthetic_pe(initializer=b"tomo_mod_init\0"):
    """Minimal parser fixture; not a runnable mod."""
    data = bytearray(1024)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HH", data, 0x84, 0x8664, 1)
    struct.pack_into("<HH", data, 0x94, 120, 0x2000)
    opt = 0x98
    struct.pack_into("<H", data, opt, 0x20B)
    struct.pack_into("<III", data, opt+108, 1, 0x1000, 100)
    off = opt + 120
    struct.pack_into("<III", data, off+12, 0x1000, 512, 512)
    struct.pack_into("<5I", data, 512+20, 1, 1, 0x1040, 0x1044, 0x1048)
    struct.pack_into("<IIH", data, 576, 0x1100, 0x1050, 0)
    data[592:592+len(initializer)] = initializer
    return bytes(data)


class Authoring(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ltdsdk-tools-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def run_cli(self, *args, ok=True):
        r = subprocess.run([sys.executable, "-B", str(CLI), *map(str, args)],
                           cwd=self.root, capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(r.returncode, 0 if ok else 1, r.stdout + r.stderr)
        return r

    def make(self, uid, kind="romfs", game="1.0.0", name="hello.txt"):
        out = self.root / f"work-{len(list(self.root.iterdir()))}"
        self.run_cli("new", uid, f"Mod {uid}", "--kind", kind, "--game", game, "--out", out)
        if kind != "native":
            target = out / "mod" / "romfs" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("Original synthetic asset.", encoding="utf-8")
        if kind != "romfs":
            (out / "mod" / "plugin.dll").write_bytes(synthetic_pe())
        return out

    def test_scaffold_native_stays_separate(self):
        p = self.make("Pip.Native", "native")
        self.assertIn("expected game 1.0.0", (p / "plugin.cpp").read_text())
        self.assertFalse((p / "mod" / "prototype-content.json").exists())
        self.run_cli("validate", p / "mod")
        self.run_cli("check-prototype", p / "prototype-content.json")
        self.assertIn("already exists", self.run_cli("new", "NoReplace", "NM", "--out", p, ok=False)
                      .stderr.lower())

    def test_mixed_package_and_zip_bytes(self):
        p = self.make("Pip.Mixed", "mixed", "1.0.4")
        paths = [self.root / "one.zip", self.root / "two.zip"]
        for o in paths:
            self.run_cli("pack", p / "mod", "--out", o, "--original-assets")
        self.assertEqual(hashlib.sha256(paths[0].read_bytes()).digest(),
                         hashlib.sha256(paths[1].read_bytes()).digest())
        with zipfile.ZipFile(paths[0]) as z:
            self.assertEqual(z.namelist(), ["Pip.Mixed/mod.json", "Pip.Mixed/plugin.dll",
                                           "Pip.Mixed/romfs/hello.txt"])
        self.run_cli("pack", p / "mod", "--out", paths[0], "--original-assets", ok=False)
        self.run_cli("pack", p / "mod", "--out", self.root / "not-authorized.zip", ok=False)
        self.assertFalse((self.root / "not-authorized.zip").exists())

    def test_block_unsafe_romfs_payload(self):
        p = self.make("Pip.Key", name="prod.keys")
        self.assertIn("Blocked asset type", self.run_cli("validate", p / "mod", ok=False).stderr)

    def test_duplicate_and_conflicting_enabled_set(self):
        a = self.make("Pip.A", name="Textures/hello.txt")
        b = self.make("pip.a", name="Textures/world.txt")
        self.assertIn("duplicate mod ID", self.run_cli("validate", a/"mod", b/"mod", ok=False).stderr)
        c = self.make("Pip.C", name="textures/HELLO.txt")
        self.assertIn("collision", self.run_cli("validate", a/"mod", c/"mod", ok=False).stderr)

    def test_cross_package_file_directory_conflict(self):
        a = self.make("Pip.File", name="Textures/hello.txt")
        b = self.make("Pip.Dir", name="textures/HELLO.TXT/x.txt")
        self.assertIn("file/directory collision",
                      self.run_cli("validate", a/"mod", b/"mod", ok=False).stderr)
        self.assertIn("file/directory collision",
                      self.run_cli("validate", b/"mod", a/"mod", ok=False).stderr)

    def test_version_mismatch_and_case_only_valid_set(self):
        a = self.make("Pip.A", name="a.txt")
        b = self.make("Pip.B", name="b.txt", game="1.0.4")
        c = self.make("Pip.C", name="c.txt")
        self.assertIn("same game version", self.run_cli("validate", a/"mod", b/"mod", ok=False).stderr)
        self.run_cli("validate", a/"mod", c/"mod")

    def test_extras_and_manifest_validation(self):
        p = self.make("Pip.Extra", "native")
        stray = p / "mod" / "something.txt"
        stray.write_text("not part of a native mod", encoding="utf-8")
        self.assertIn("exactly", self.run_cli("validate", p/"mod", ok=False).stderr)
        stray.unlink()
        m = p / "mod" / "mod.json"
        m.write_text(m.read_text().replace('"id":', '"id": "dupe", "id":'), encoding="utf-8")
        self.assertIn("Duplicate JSON key", self.run_cli("validate", p/"mod", ok=False).stderr)

    def test_windows_device_names_and_traversal(self):
        for uid in ("NUL", "CON.any", "../escape", "hello."):
            self.run_cli("new", uid, "unsafe", "--out", self.root / "bad", ok=False)
        self.assertFalse((self.root / "bad").exists())

    def test_missing_or_wrong_exports(self):
        p = self.make("Pip.Broken", "native")
        dll = p / "mod" / "plugin.dll"
        dll.write_bytes(synthetic_pe(b"other_init\0"))
        self.assertIn("does not export", self.run_cli("validate", p/"mod", ok=False).stderr)
        dll.write_bytes(b"MZ")
        self.assertIn("Truncated", self.run_cli("validate", p/"mod", ok=False).stderr)
        bad = bytearray(synthetic_pe())
        struct.pack_into("<H", bad, 0x84, 0x14C)
        dll.write_bytes(bad)
        self.assertIn("not a Windows x64", self.run_cli("validate", p/"mod", ok=False).stderr)

    def test_block_hardlink(self):
        p = self.make("Pip.Links")
        source = self.root/"source.txt"
        source.write_text("test", encoding="utf-8")
        link = p/"mod"/"romfs"/"link.txt"
        try:
            link.hardlink_to(source)
        except OSError as exc:
            self.skipTest(f"filesystem doesn't support hardlinks: {exc}")
        self.assertIn("reparse", self.run_cli("validate", p/"mod", ok=False).stderr)

    def test_prototypes_validate_then_fail_wrong_hours(self):
        self.run_cli("check-prototype", EXAMPLE)
        q = json.loads(EXAMPLE.read_text())
        q["dialogue"][0]["startHour"] = True
        f = self.root / "bad.json"
        f.write_text(json.dumps(q), encoding="utf-8")
        self.assertIn("integer", self.run_cli("check-prototype", f, ok=False).stderr)

    def test_empty_romfs_is_not_a_payload(self):
        out = self.root/"empty"
        self.run_cli("new", "NoFiles", "No files", "--kind", "romfs", "--out", out)
        self.assertIn("has no files", self.run_cli("validate", out/"mod", ok=False).stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
