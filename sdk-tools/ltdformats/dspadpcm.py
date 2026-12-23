"""DSP-ADPCM encoding through sdk-tools/native/ltdaudio.c, compiled on first use with the project's clang into
sdk-tools/.build/ltdaudio.dll (a local build product, like the texture library)."""
import array
import ctypes
import os
from pathlib import Path
import subprocess

from . import ltdtex

HERE = Path(__file__).resolve().parent.parent
SOURCE = HERE / "native" / "ltdaudio.c"
DLL = HERE / ".build" / ("ltdaudio" + ltdtex.LIB_EXT)
_lib = None


def lib():
    global _lib
    if _lib is not None:
        return _lib
    if not DLL.is_file() or DLL.stat().st_mtime < SOURCE.stat().st_mtime:
        DLL.parent.mkdir(parents=True, exist_ok=True)
        tmp = DLL.with_name("ltdaudio_new" + ltdtex.LIB_EXT)
        r = subprocess.run([str(ltdtex._clang()), "-shared", "-O2"] + ltdtex.shared_flags() + [str(SOURCE), "-o", str(tmp), *ltdtex.shared_libs()], capture_output=True, text=True, errors="replace")
        if r.returncode:
            raise SystemExit("Could not build the audio encoder:\n" + (r.stdout + r.stderr)[-2000:])
        os.replace(tmp, DLL)
        for extra in ("ltdaudio_new.lib", "ltdaudio_new.exp"):
            try:
                (DLL.parent / extra).unlink()
            except OSError:
                pass
    L = ctypes.CDLL(str(DLL))
    L.dsp_encode.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    L.dsp_encode.restype = ctypes.c_int
    _lib = L
    return L


def encode(samples):
    """samples: array('h') of one channel -> (frame bytes, 16 coefficients, decoded samples as array('h'))."""
    n = len(samples)
    src = (ctypes.c_int16 * max(n, 1)).from_buffer_copy(array.array("h", samples).tobytes() or b"\0\0")
    coefs = (ctypes.c_int16 * 16)()
    out = ctypes.create_string_buffer((n + 13) // 14 * 8 + 8)
    dec = (ctypes.c_int16 * max(n, 1))()
    size = lib().dsp_encode(src, n, coefs, out, dec)
    if size < 0:
        raise MemoryError("the audio encoder ran out of memory")
    decoded = array.array("h")
    decoded.frombytes(bytes(dec)[:2 * n])
    return out.raw[:size], list(coefs), decoded
