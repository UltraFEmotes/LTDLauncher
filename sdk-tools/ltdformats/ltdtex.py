"""The port's own texture library (native-test/upstream/runtime/tex_decode.c: Tegra block-linear layout, BC1-7 and ASTC
decoders, the same code the renderer uses), compiled on first use into a small DLL with the project's bundled clang and
called through ctypes. The DLL is a local build product (sdk-tools/.build/), never shipped."""
import ctypes
import os
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent.parent
UPSTREAM = HERE.parent / "native-test" / "upstream"
SOURCE = UPSTREAM / "runtime" / "tex_decode.c"
WINDOWS = os.name == "nt"
LIB_EXT = ".dll" if WINDOWS else ".so"
DLL = HERE / ".build" / ("ltdtex" + LIB_EXT)
EXPORTS = ["tex_format", "tex_layout", "tex_deswizzle_level", "tex_swizzle_level", "tex_decode_rgba8", "tex_convert_rgba8"]
MAX_LEVELS = 16
TARGET_2D = 1

_i16 = ctypes.c_int * MAX_LEVELS
_z16 = ctypes.c_size_t * MAX_LEVELS


class TexLayout(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int) for n in ("target", "format", "width", "height", "depth", "levels", "layers", "samples", "flags",
                                             "bpb", "bw", "bh", "linear")] + [
        ("stride", ctypes.c_size_t), ("is3d", ctypes.c_int), ("bh_log2", ctypes.c_int), ("bd_log2", ctypes.c_int),
        ("lvl_w", _i16), ("lvl_h", _i16), ("lvl_d", _i16), ("lvl_wb", _i16), ("lvl_hb", _i16), ("lvl_bh_log2", _i16), ("lvl_bd_log2", _i16),
        ("lvl_offset", _z16), ("lvl_size", _z16), ("lvl_linear_size", _z16),
        ("layer_size", ctypes.c_size_t), ("layer_stride", ctypes.c_size_t), ("size", ctypes.c_size_t),
        ("data_size", ctypes.c_size_t), ("alignment", ctypes.c_size_t)]


class TexFormat(ctypes.Structure):
    _fields_ = [("nvn", ctypes.c_uint16), ("name", ctypes.c_char_p), ("gl_internal", ctypes.c_uint16), ("gl_format", ctypes.c_uint16),
                ("gl_type", ctypes.c_uint16), ("gl_sw_internal", ctypes.c_uint16), ("bpb", ctypes.c_uint8), ("bw", ctypes.c_uint8),
                ("bh", ctypes.c_uint8), ("compressed", ctypes.c_uint8), ("codec", ctypes.c_uint8), ("sw_decode", ctypes.c_uint8),
                ("srgb", ctypes.c_uint8), ("kind", ctypes.c_uint8), ("snorm", ctypes.c_uint8), ("is_float", ctypes.c_uint8),
                ("is_int", ctypes.c_uint8), ("ncomp", ctypes.c_uint8), ("swz", ctypes.c_uint8 * 4), ("game_uses", ctypes.c_uint8)]


_lib = None


def _clang():
    env = os.environ.get("RECOMP_CLANG")
    llvm = os.environ.get("LTD_LLVM")                          # the folder code mods are built with (see codemod)
    for c in ([Path(env)] if env else []) + ([Path(llvm) / "clang.exe"] if llvm else []) + [UPSTREAM / "deps" / "llvm" / "bin" / "clang.exe"]:
        if c.is_file():
            return c
    if not WINDOWS:
        found = shutil.which("clang")
        if found:
            return Path(found)
        raise SystemExit("clang is missing: install it with your package manager (LTDLauncher's linux/install.sh does).")
    raise SystemExit("Textures need the project's clang (native-test/upstream/deps/llvm) to build the texture library once.")


def shared_flags():
    """What a shared library needs on Linux and not on Windows (__declspec is accepted, everything is exported)."""
    return [] if WINDOWS else ["-fPIC", "-fdeclspec"]


def shared_libs():
    return [] if WINDOWS else ["-lm"]


def build_native(name, source):
    """Compiles one of the SDK's own C files (sdk-tools/native/<source>) into sdk-tools/.build/<name>.dll on first use (or
    when the source is newer) with the project's clang, and loads it."""
    src = HERE / "native" / source
    dll = HERE / ".build" / (name + LIB_EXT)
    if not dll.is_file() or dll.stat().st_mtime < src.stat().st_mtime:
        dll.parent.mkdir(parents=True, exist_ok=True)
        tmp = dll.with_name(name + "_new" + LIB_EXT)
        r = subprocess.run([str(_clang()), "-shared", "-O2"] + shared_flags() + [str(src), "-o", str(tmp), *shared_libs()], capture_output=True, text=True, errors="replace")
        if r.returncode:
            raise SystemExit("Could not build %s:\n%s" % (source, (r.stdout + r.stderr)[-2000:]))
        os.replace(tmp, dll)
        for extra in (name + "_new.lib", name + "_new.exp"):
            try:
                (dll.parent / extra).unlink()
            except OSError:
                pass
    return ctypes.CDLL(str(dll))


def lib():
    global _lib
    if _lib is not None:
        return _lib
    if not SOURCE.is_file():
        raise SystemExit("The port's texture library is missing: %s" % SOURCE)
    if not DLL.is_file() or DLL.stat().st_mtime < SOURCE.stat().st_mtime:
        DLL.parent.mkdir(parents=True, exist_ok=True)
        tmp = DLL.with_name("ltdtex_new" + LIB_EXT)
        exports = ["-Wl,/EXPORT:" + e for e in EXPORTS] if WINDOWS else shared_libs()
        r = subprocess.run([str(_clang()), "-shared", "-O2", "-w"] + shared_flags() + [str(SOURCE), "-o", str(tmp)] + exports,
                           capture_output=True, text=True, errors="replace")
        if r.returncode:
            raise SystemExit("Could not build the texture library:\n" + (r.stdout + r.stderr)[-2000:])
        os.replace(tmp, DLL)
        for extra in ("ltdtex_new.lib", "ltdtex_new.exp"):
            try:
                (DLL.parent / extra).unlink()
            except OSError:
                pass
    L = ctypes.CDLL(str(DLL))
    L.tex_format.restype = ctypes.POINTER(TexFormat)
    L.tex_format.argtypes = [ctypes.c_int]
    L.tex_layout.argtypes = [ctypes.POINTER(TexLayout), ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_size_t, ctypes.c_int]
    for f in (L.tex_deswizzle_level, L.tex_swizzle_level):
        f.argtypes = [ctypes.POINTER(TexLayout), ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
        f.restype = None
    for f in (L.tex_decode_rgba8, L.tex_convert_rgba8):
        f.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
    _lib = L
    return L


def fmt(nvn):
    p = lib().tex_format(nvn)
    if not p:
        raise ValueError("unknown NVN format 0x%x" % nvn)
    return p.contents


def layout(nvn, w, h, levels, bh_log2=-1):
    L = TexLayout()
    if lib().tex_layout(ctypes.byref(L), TARGET_2D, nvn, w, h, 1, levels, 0, 0, bh_log2):
        raise ValueError("unknown NVN format 0x%x" % nvn)
    return L


def deswizzle(L, level, data: bytes) -> bytes:
    src = ctypes.create_string_buffer(bytes(data), max(len(data), L.lvl_size[level]))
    dst = ctypes.create_string_buffer(L.lvl_linear_size[level])
    lib().tex_deswizzle_level(ctypes.byref(L), level, src, dst)
    return dst.raw


def swizzle(L, level, linear: bytes) -> bytes:
    src = ctypes.create_string_buffer(bytes(linear), max(len(linear), L.lvl_linear_size[level]))
    dst = ctypes.create_string_buffer(L.lvl_size[level])
    lib().tex_swizzle_level(ctypes.byref(L), level, src, dst)
    return dst.raw


def to_rgba8(nvn, linear: bytes, w, h) -> bytes:
    f = fmt(nvn)
    dst = ctypes.create_string_buffer(w * h * 4)
    src = ctypes.create_string_buffer(bytes(linear), len(linear))
    r = (lib().tex_decode_rgba8 if f.codec else lib().tex_convert_rgba8)(nvn, src, w, h, dst)
    if r:
        raise ValueError("no decoder for %s" % f.name.decode())
    return dst.raw
