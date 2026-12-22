"""AINB AI node trees (magic "AIB ", version 0x408 in this game; the format of Tears of the Kingdom's 0x407 with the same
header). Only what the SDK needs to give a copied behaviour other words and animations: the string pool and the input
parameters whose value is a string.

Layout used (checked on game 1.0.0's AI/*.root.ainb, 19 Dec 2026):
    +0x08 the file's own name (an offset into the string pool)
    +0x24 the string pool: NUL-terminated UTF-8 strings to the end of the file; every name and string value is an offset
          into it, so strings appended at the end move nothing
    +0x34 the input/output parameter section, up to the next section (+0x30 in these files). A string input parameter is
          16 bytes: {u32 name, u32 0x0000ffff (no source node: the value is the default), u32 flags, u32 value}
Examples: DrinkFountain.root's {ASName = AI_DrinkingFountain_Drink}, {MessageLabel = DrinkFoutainAfter} (the game's own
spelling); the message labels are in ProgramMsg/Ai/Ain.msbt (base label + _V000, _V001, ... variants).
"""
import struct

MAGIC = b"AIB "
OFF_NAME, OFF_POOL, OFF_IO, OFF_IO_END = 0x08, 0x24, 0x34, 0x30


class Ainb:
    def __init__(self, data: bytes):
        if data[:4] != MAGIC:
            raise ValueError("not an AINB file")
        self.data = bytearray(data)
        self.version = struct.unpack_from("<I", data, 4)[0]
        self.pool = struct.unpack_from("<I", data, OFF_POOL)[0]
        if not 0x74 <= self.pool <= len(data):
            raise ValueError("AINB string pool outside the file")
        self.strings = {}                       # pool offset -> text
        o = self.pool
        while o < len(data):
            e = data.find(b"\0", o)
            if e < 0:
                e = len(data)
            self.strings[o - self.pool] = data[o:e].decode("utf-8", "replace")
            o = e + 1
        self._index = {v: k for k, v in self.strings.items()}

    @classmethod
    def parse(cls, data: bytes) -> "Ainb":
        return cls(data)

    @property
    def name(self) -> str:
        return self.strings.get(struct.unpack_from("<I", self.data, OFF_NAME)[0], "")

    def _io_range(self):
        start = struct.unpack_from("<I", self.data, OFF_IO)[0]
        end = struct.unpack_from("<I", self.data, OFF_IO_END)[0]
        if not (0x74 <= start <= self.pool and start <= end <= self.pool):
            end = self.pool
        return start, end

    def string_params(self):
        """[(file offset of the entry, parameter name, value)] for string inputs given a value in the tree itself."""
        out = []
        start, end = self._io_range()
        for a in range(start, end - 15, 4):
            name, src, flags, value = struct.unpack_from("<4I", self.data, a)
            if src == 0x0000FFFF and name in self.strings and value in self.strings and self.strings[name] and (flags & 0xFFFF) == 0:
                out.append((a, self.strings[name], self.strings[value]))
        return out

    def _string(self, text: str) -> int:
        """The pool offset of text, appended to the pool if it is not there yet."""
        if text in self._index:
            return self._index[text]
        off = len(self.data) - self.pool
        self.data += text.encode("utf-8") + b"\0"
        self.strings[off] = text
        self._index[text] = off
        return off

    def set_param_values(self, param: str, old: str, new: str) -> int:
        """Every string input `param` whose value is `old` gets `new`. Returns how many changed."""
        n = 0
        for a, name, value in self.string_params():
            if name == param and value == old:
                struct.pack_into("<I", self.data, a + 12, self._string(new))
                n += 1
        return n

    def rename(self, new_name: str) -> None:
        struct.pack_into("<I", self.data, OFF_NAME, self._string(new_name))

    def build(self) -> bytes:
        return bytes(self.data)
