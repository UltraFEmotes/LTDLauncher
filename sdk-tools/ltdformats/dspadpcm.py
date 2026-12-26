"""DSP-ADPCM encoding through sdk-tools/native/ltdaudio.c, compiled on first use with the project's clang into
sdk-tools/.build/ltdaudio.dll (a local build product, like the texture library)."""
import array
import ctypes

from . import ltdtex

_lib = None


def lib():
    global _lib
    if _lib is not None:
        return _lib
    L = ltdtex.build_native("ltdaudio", "ltdaudio.c")
    L.dsp_encode.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    L.dsp_encode.restype = ctypes.c_int
    L.dsp_decode.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
    L.dsp_decode.restype = ctypes.c_int
    L.pcm_squares.argtypes, L.pcm_squares.restype = [ctypes.c_void_p, ctypes.c_int], ctypes.c_int64
    L.pcm_peak.argtypes, L.pcm_peak.restype = [ctypes.c_void_p, ctypes.c_int], ctypes.c_int
    _lib = L
    return L


def decode(frames, n, coefs, h1, h2):
    """n samples (array('h')) out of a channel's frames."""
    out = array.array("h", bytes(2 * n))
    if n:
        lib().dsp_decode(frames, len(frames), n, (ctypes.c_int16 * 16)(*coefs), h1, h2, (ctypes.c_int16 * n).from_buffer(out))
    return out


def squares(samples, start, end):
    """The sum of the squares of samples[start:end]."""
    part = array.array("h", samples[start:end])
    return lib().pcm_squares((ctypes.c_int16 * len(part)).from_buffer(part), len(part)) if part else 0


def peak(samples):
    part = array.array("h", samples)
    return lib().pcm_peak((ctypes.c_int16 * len(part)).from_buffer(part), len(part)) if part else 0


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
