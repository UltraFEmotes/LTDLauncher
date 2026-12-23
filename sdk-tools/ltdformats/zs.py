"""zstd-compressed game files (.zs). The game's frames are plain zstd (no dictionary id); written back with the content size
in the frame header, as the originals are."""
try:
    import zstandard
except ImportError as e:                       # the system Python may lack it; the project's bundled one has it
    raise SystemExit("The zstandard module is missing. Run the SDK tools with the project's bundled Python: "
                     r"native-test\upstream\deps\python\python.exe (Linux: native-test/upstream/deps/venv/bin/python)") from e

MAX_OUTPUT = 1 << 30


def decompress(data: bytes) -> bytes:
    params = zstandard.get_frame_parameters(data)
    if params.dict_id:
        raise ValueError("this .zs frame needs a zstd dictionary (dict id %d), which this game does not use" % params.dict_id)
    return zstandard.ZstdDecompressor().decompress(data, max_output_size=MAX_OUTPUT)


def compress(data: bytes, level: int = 16) -> bytes:
    return zstandard.ZstdCompressor(level=level, write_content_size=True, write_checksum=False).compress(data)


def store(data: bytes) -> bytes:
    """A valid zstd frame holding data uncompressed (raw blocks): readable by the game and by tools with no zstd decoder,
    such as the launcher, which merges the mods' size tables."""
    out = bytearray(b"\x28\xb5\x2f\xfd")
    if len(data) < 1 << 32:
        out += bytes([0xA0]) + len(data).to_bytes(4, "little")     # single segment, 4-byte content size
    else:
        out += bytes([0xE0]) + len(data).to_bytes(8, "little")
    block = 1 << 17
    chunks = [data[i:i + block] for i in range(0, len(data), block)] or [b""]
    for i, c in enumerate(chunks):
        out += ((len(c) << 3) | (1 if i == len(chunks) - 1 else 0)).to_bytes(3, "little") + c
    return bytes(out)


def read(path) -> bytes:
    with open(path, "rb") as f:
        raw = f.read()
    return decompress(raw) if str(path).endswith(".zs") else raw


def write(path, data: bytes, level: int = 16) -> None:
    payload = compress(data, level) if str(path).endswith(".zs") else data
    tmp = str(path) + ".tmp"
    with open(tmp, "wb") as f:
        f.write(payload)
    import os
    os.replace(tmp, path)
