"""Unpacks your own copy of the game for the build, or checks a folder you unpacked already. Prints the folder on the last line.

    prepare_game.py <game.nsp | .nsz | .xci | unpacked folder> [<prod.keys>] --out <folder>

Only game 1.0.0 is accepted. The keys file is read where it is: nothing copies or prints it. Nothing goes online.
"""
import argparse
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys

TOOLS = Path(__file__).resolve().parent.parent / "native-test" / "upstream" / "tools" / "extract"
TEXT_SIZE = {0x25ce6a0: "1.0.0", 0x256d250: "1.0.4"}


def stop(text):
    print("STOPPED: " + text, file=sys.stderr)
    sys.exit(1)


def version(dump):
    """The game's version, by the size of its code (exefs/main is an NSO: the text segment's size is at 0x18)."""
    with open(dump / "exefs" / "main", "rb") as f:
        head = f.read(0x1C)
    if head[:4] != b"NSO0":
        stop("%s is not the game's program file." % (dump / "exefs" / "main"))
    return TEXT_SIZE.get(struct.unpack_from("<I", head, 0x18)[0], "another version")


def complete(dump):
    return (dump / "exefs" / "main").is_file() and (dump / "romfs" / "Mals").is_dir()


def check(dump):
    v = version(dump)
    if v != "1.0.0":
        stop("these game files are %s. LTDLauncher needs game 1.0.0, without an update." % v)
    print("game files: 1.0.0, in %s" % dump)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("game", type=Path)
    p.add_argument("keys", type=Path, nargs="?")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    game = a.game.expanduser().absolute()
    if game.is_dir():
        found = next((d for d in (game, game / "dump") if complete(d)), None)
        if found is None:
            stop("%s has no exefs/main and romfs/Mals. Give your .nsp or .xci, or a folder holding exefs and romfs." % game)
        check(found)
        print(found)
        return
    if not game.is_file():
        stop("there is no file %s" % game)
    if game.suffix.lower() not in (".nsp", ".nsz", ".xci"):
        stop("%s is not a .nsp, .nsz or .xci file." % game.name)
    out = a.out.absolute()
    done = out / "complete.txt"
    if done.is_file() and complete(out):                             # an earlier run finished this
        check(out)
        print(out)
        return
    env = dict(os.environ)
    keys = a.keys.expanduser().absolute() if a.keys else Path.home() / ".switch" / "prod.keys"
    if not keys.is_file():
        stop("your prod.keys is needed too: %s %s <your prod.keys>" % ("bash mac/install.sh" if sys.platform == "darwin" else "linux/install.sh", game.name))
    env["SSBU_PROD_KEYS"] = str(keys)
    out.mkdir(parents=True, exist_ok=True)
    env["SSBU_TMP"] = str(out / "tmp")
    (out / "tmp").mkdir(exist_ok=True)
    free = shutil.disk_usage(out).free
    if free < 20 * 1024 ** 3:
        stop("only %.0f GB are free here; unpacking and building need about 20 GB." % (free / 1024 ** 3))
    run = [sys.executable, str(TOOLS / "dump_folder.py"), str(game)]
    print("Checking the game file")
    if subprocess.run(run + [str(out), "--exefs-only"], env=env, stdout=subprocess.DEVNULL).returncode:
        stop("the game file could not be read. Check that it is the game itself (not an update) and that prod.keys fits it.")
    check(out)                                                       # before the long part: the wrong version stops here
    print("Unpacking the game (a few minutes)")
    if subprocess.run(run + [str(out)], env=env, stdout=subprocess.DEVNULL).returncode or not complete(out):
        stop("the game file could not be unpacked.")
    shutil.rmtree(out / "tmp", ignore_errors=True)
    done.write_text("unpacked by linux/prepare_game.py\n", encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
