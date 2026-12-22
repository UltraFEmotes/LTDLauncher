using System.Buffers.Binary;
using System.IO;
using System.Text;

namespace LTDLauncher;

/// <summary>
/// The game's resource size table (RESTBL). The game refuses a file bigger than its entry, so a mod whose file grew carries
/// the whole table with that entry raised (ltdkit writes it). Several such mods cannot each win the same path, so the
/// launcher merges their tables: every entry takes the largest size any selected mod asks for. Tables must be stored as
/// uncompressed zstd frames (raw blocks), which is how ltdkit writes them; a compressed one is refused with a hint.
/// </summary>
public static class SizeTable
{
    public const string RomfsPath = @"System\Resource\ResourceSizeTable.Product.100.Nin_NX_NVN.rsizetable.zs";
    private const int MaxSize = 64 * 1024 * 1024;

    public static bool IsTablePath(string romfsKey) =>
        string.Equals(romfsKey.Replace('/', '\\'), RomfsPath, StringComparison.OrdinalIgnoreCase);

    public static byte[] Merge(IReadOnlyList<byte[]> storedTables)
    {
        if (storedTables.Count == 0) throw new ArgumentException("No tables to merge.");
        var crcs = new Dictionary<uint, uint>();
        var names = new Dictionary<string, uint>(StringComparer.Ordinal);
        uint version = 0, nameLength = 0;
        foreach (var stored in storedTables)
        {
            var t = ReadRawZstd(stored);
            if (t.Length < 22 || Encoding.ASCII.GetString(t, 0, 6) != "RESTBL")
                throw new InvalidDataException("A mod's resource size table is not a RESTBL file.");
            uint v = BinaryPrimitives.ReadUInt32LittleEndian(t.AsSpan(6)), nl = BinaryPrimitives.ReadUInt32LittleEndian(t.AsSpan(10));
            uint nc = BinaryPrimitives.ReadUInt32LittleEndian(t.AsSpan(14)), nn = BinaryPrimitives.ReadUInt32LittleEndian(t.AsSpan(18));
            if (version == 0) { version = v; nameLength = nl; }
            else if (v != version || nl != nameLength) throw new InvalidDataException("The mods' resource size tables have different formats.");
            if (nl is 0 or > 1024 || 22L + 8L * nc + (nl + 4L) * nn != t.Length)
                throw new InvalidDataException("A mod's resource size table is damaged.");
            int pos = 22;
            for (uint i = 0; i < nc; i++, pos += 8)
            {
                uint crc = BinaryPrimitives.ReadUInt32LittleEndian(t.AsSpan(pos)), size = BinaryPrimitives.ReadUInt32LittleEndian(t.AsSpan(pos + 4));
                crcs[crc] = crcs.TryGetValue(crc, out var had) ? Math.Max(had, size) : size;
            }
            for (uint i = 0; i < nn; i++, pos += (int)nl + 4)
            {
                var raw = t.AsSpan(pos, (int)nl);
                int end = raw.IndexOf((byte)0);
                string name = Encoding.UTF8.GetString(end < 0 ? raw : raw[..end]);
                uint size = BinaryPrimitives.ReadUInt32LittleEndian(t.AsSpan(pos + (int)nl));
                names[name] = names.TryGetValue(name, out var had) ? Math.Max(had, size) : size;
            }
        }
        var output = new MemoryStream();
        var w = new BinaryWriter(output);
        w.Write(Encoding.ASCII.GetBytes("RESTBL"));
        w.Write(version); w.Write(nameLength); w.Write((uint)crcs.Count); w.Write((uint)names.Count);
        foreach (var crc in crcs.Keys.Order()) { w.Write(crc); w.Write(crcs[crc]); }
        foreach (var name in names.Keys.OrderBy(n => Encoding.UTF8.GetBytes(n), ByteOrder.Instance))
        {
            var field = new byte[nameLength];
            var bytes = Encoding.UTF8.GetBytes(name);
            if (bytes.Length >= field.Length) throw new InvalidDataException("A size table name is too long.");
            bytes.CopyTo(field, 0);
            w.Write(field); w.Write(names[name]);
        }
        w.Flush();
        return WriteRawZstd(output.ToArray());
    }

    /// <summary>Contents of a zstd frame made only of raw or RLE blocks (no decompression needed).</summary>
    public static byte[] ReadRawZstd(byte[] frame)
    {
        if (frame.Length < 6 || BinaryPrimitives.ReadUInt32LittleEndian(frame) != 0xFD2FB528)
            throw new InvalidDataException("A mod's resource size table is not a zstd file.");
        int fhd = frame[4], pos = 5;
        bool single = (fhd & 0x20) != 0, checksum = (fhd & 0x04) != 0;
        if (!single) pos++;                                     // window descriptor
        pos += (fhd & 3) switch { 0 => 0, 1 => 1, 2 => 2, _ => 4 };
        pos += (fhd >> 6) switch { 0 => single ? 1 : 0, 1 => 2, 2 => 4, _ => 8 };
        var output = new MemoryStream();
        while (true)
        {
            if (pos + 3 > frame.Length) throw new InvalidDataException("A mod's resource size table is cut short.");
            int header = frame[pos] | frame[pos + 1] << 8 | frame[pos + 2] << 16;
            pos += 3;
            bool last = (header & 1) != 0;
            int type = (header >> 1) & 3, size = header >> 3;
            if (type == 0)
            {
                if (pos + size > frame.Length) throw new InvalidDataException("A mod's resource size table is cut short.");
                output.Write(frame, pos, size);
                pos += size;
            }
            else if (type == 1)
            {
                if (pos >= frame.Length) throw new InvalidDataException("A mod's resource size table is cut short.");
                for (int i = 0; i < size; i++) output.WriteByte(frame[pos]);
                pos += 1;
            }
            else throw new InvalidDataException("A mod's resource size table is compressed. Rebuild that mod with ltdkit, which stores it uncompressed so it can be merged.");
            if (output.Length > MaxSize) throw new InvalidDataException("A mod's resource size table is too large.");
            if (last) break;
        }
        if (checksum) pos += 4;
        return output.ToArray();
    }

    public static byte[] WriteRawZstd(byte[] data)
    {
        var output = new MemoryStream();
        output.Write([0x28, 0xB5, 0x2F, 0xFD, 0xA0]);           // single segment, 4-byte content size
        Span<byte> four = stackalloc byte[4];
        BinaryPrimitives.WriteUInt32LittleEndian(four, (uint)data.Length);
        output.Write(four);
        const int Block = 1 << 17;
        int offset = 0;
        do
        {
            int size = Math.Min(Block, data.Length - offset);
            int header = size << 3 | (offset + size >= data.Length ? 1 : 0);
            output.Write([(byte)header, (byte)(header >> 8), (byte)(header >> 16)]);
            output.Write(data, offset, size);
            offset += size;
        } while (offset < data.Length);
        return output.ToArray();
    }

    private sealed class ByteOrder : IComparer<byte[]>
    {
        public static readonly ByteOrder Instance = new();
        public int Compare(byte[]? a, byte[]? b) => a!.AsSpan().SequenceCompareTo(b);
    }
}
