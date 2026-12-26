"""Makes the Linux and the macOS download: make_package.py <version> <output folder>  ->  LTDLauncher-linux-v<version>.tar.gz
and LTDLauncher-macos-v<version>.tar.gz (the same for Apple and Intel chips; the Mac's launcher is the one in linux/)

Only this repository's own files go in. It stops if it meets anything that could be the game, keys, a save or a built program."""
import gzip
import hashlib
import io
from pathlib import Path
import sys
import tarfile

ROOT = Path(__file__).resolve().parent.parent
TOP = ["LICENSE", "README.md", "assets", "docs", "linux", "native-test/upstream", "renderer", "sdk-tools"]
SKIP_DIRS = {"deps", "build", "build-linux", "build-macos", "obj", "bin", ".build", "__pycache__", "local-data", ".git"}
NEVER = {".nsp", ".nsz", ".xci", ".nca", ".keys", ".sav", ".bntx", ".zs", ".elf", ".nso", ".ltdlmod", ".exe", ".dll", ".so", ".dylib", ".pdb", ".log", ".o", ".ltd", ".ltdmii"}
MIIS = "sdk-tools/examples/starter-miis/miis/"          # the only Miis that go in: made up for the example


def main():
    version, out = sys.argv[1], Path(sys.argv[2])
    make("LTDLauncher-linux-v" + version, TOP, out)
    make("LTDLauncher-macos-v" + version, TOP + ["mac"], out)


def make(name, tops, out):
    files = []
    for top in tops:
        base = ROOT / top
        found = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file())
        if not found:
            raise SystemExit("missing: " + top)
        for p in found:
            rel = p.relative_to(ROOT)
            if SKIP_DIRS & set(rel.parts[:-1]):
                continue
            if p.is_symlink() or p.suffix.lower() in NEVER and not (p.suffix == ".ltdmii" and rel.as_posix().startswith(MIIS)):
                raise SystemExit("STOPPED, this must not be in a release: %s" % rel)
            files.append((p, rel.as_posix()))
    out.mkdir(parents=True, exist_ok=True)
    target = out / (name + ".tar.gz")
    with open(target, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as z, tarfile.open(fileobj=z, mode="w") as t:
        for p, rel in files:
            data = p.read_bytes()
            script = p.suffix == ".sh"
            if script:
                data = data.replace(b"\r\n", b"\n")                  # a checkout on Windows may have changed them
            info = tarfile.TarInfo(name + "/" + rel)
            info.size, info.mode, info.mtime = len(data), 0o755 if script else 0o644, 1767225600
            t.addfile(info, io.BytesIO(data))
    print("%s: %d files, %.1f MB, sha256 %s" % (target, len(files), target.stat().st_size / 1e6, hashlib.sha256(target.read_bytes()).hexdigest()))


if __name__ == "__main__":
    main()
