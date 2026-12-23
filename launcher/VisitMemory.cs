using System.IO;
using System.Text.Json;

namespace LTDLauncher;

/// <summary>A mod an island was visited with. Places: it adds buildings or objects, which the game takes off the island for good
/// when it saves without the mod. Parts: it adds Mii parts, which Miis lose for good the same way (seen in the game: the eyes
/// became a normal pair). Clothes: it adds clothes, which the save keeps; they only don't show without the mod.</summary>
public sealed record VisitedMod(string Id, string Name, bool Places, bool Clothes, bool Parts = false)
{
    public bool Adds => Places || Clothes || Parts;
}

/// <summary>Which mods an island was visited with (visited-with.json in the profile's folder, the same file on Linux), so the
/// launcher can ask before a visit without one of them: things a mod added are missing then.</summary>
public static class VisitMemory
{
    const string FileName = "visited-with.json";
    sealed record Memory(VisitedMod[]? Mods);
    static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase, WriteIndented = true, IgnoreReadOnlyProperties = true };
    static readonly StringComparer Same = StringComparer.OrdinalIgnoreCase;

    public static IReadOnlyList<VisitedMod> Read(string profileDir)
    {
        try
        {
            var f = Path.Combine(profileDir, FileName);
            if (!File.Exists(f) || new FileInfo(f).Length > 65536) return [];
            return (JsonSerializer.Deserialize<Memory>(File.ReadAllText(f), Json)?.Mods ?? [])
                .Where(m => m is { Id: { Length: > 0 and <= 64 }, Name: { Length: > 0 and <= 70 } } && !m.Name.Any(char.IsControl)).Take(64).ToArray();
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException) { return []; }
    }

    /// <summary>The installed mods whose buildings or objects stand on the island: found in Map.sav by the hash of their keys,
    /// so it also works for islands that were visited before this list existed, and for imported saves.</summary>
    public static IReadOnlyList<VisitedMod> OnIsland(string profileDir, IEnumerable<LocalMod> installed)
    {
        var withPlaces = installed.Where(m => m.Manifest.Unlocks is { Length: > 0 }).ToArray();
        var map = Path.Combine(profileDir, "save", "Map.sav");
        try
        {
            if (withPlaces.Length == 0 || !File.Exists(map) || new FileInfo(map).Length > 64L * 1024 * 1024) return [];
            var bytes = File.ReadAllBytes(map);
            var words = System.Runtime.InteropServices.MemoryMarshal.Cast<byte, uint>(bytes);
            var found = new List<VisitedMod>();
            foreach (var m in withPlaces)
                foreach (var u in m.Manifest.Unlocks!)
                    if (words.Contains(KeyHash(u.Key))) { found.Add(new(m.Manifest.Id, m.Manifest.Name, true, m.Manifest.Clothes is { Length: > 0 }, m.Manifest.Parts is { Length: > 0 })); break; }
            return found;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return []; }
    }

    /// <summary>The number the game's save uses for a key: MurmurHash3 (32 bit, seed 0) of its text.</summary>
    public static uint KeyHash(string key)
    {
        var d = System.Text.Encoding.UTF8.GetBytes(key);
        uint h = 0, k = 0;
        int i = 0;
        static uint Mix(uint k) => System.Numerics.BitOperations.RotateLeft(k * 0xcc9e2d51, 15) * 0x1b873593;
        for (; i + 4 <= d.Length; i += 4)
            h = System.Numerics.BitOperations.RotateLeft(h ^ Mix(BitConverter.ToUInt32(d, i)), 13) * 5 + 0xe6546b64;
        for (int j = d.Length - 1; j >= i; j--) k = k << 8 | d[j];
        h ^= Mix(k) ^ (uint)d.Length;
        h = (h ^ h >> 16) * 0x85ebca6b;
        h = (h ^ h >> 13) * 0xc2b2ae35;
        return h ^ h >> 16;
    }

    /// <summary>The mods of earlier visits that are not among the chosen ones.</summary>
    public static IReadOnlyList<VisitedMod> Missing(string profileDir, IEnumerable<string> chosen)
    {
        var now = chosen.ToHashSet(Same);
        return Read(profileDir).Where(m => !now.Contains(m.Id)).ToArray();
    }

    /// <summary>A visit starts: its mods, and the earlier ones that left something on the island.</summary>
    public static void Remember(string profileDir, IEnumerable<LocalMod> mods)
    {
        var now = mods.Select(m => new VisitedMod(m.Manifest.Id, m.Manifest.Name,
            m.Manifest.Unlocks is { Length: > 0 }, m.Manifest.Clothes is { Length: > 0 }, m.Manifest.Parts is { Length: > 0 })).ToArray();
        Write(profileDir, now.Concat(Missing(profileDir, now.Select(m => m.Id)).Where(m => m.Adds)));
    }

    /// <summary>What a visit without these mods does to the island.</summary>
    public static string Outcome(IReadOnlyCollection<VisitedMod> missing)
    {
        var said = new List<string>();
        if (missing.Any(m => m.Places)) said.Add("The game removes a mod's buildings and objects for good when it saves without the mod.");
        if (missing.Any(m => m.Parts)) said.Add("Miis with a mod's hair, eyes or other parts get normal ones for good when it saves without the mod.");
        if (missing.Any(m => m.Clothes)) said.Add("Clothes from a mod are hidden until it is on again.");
        said.Add(said.Count > 0 ? "Your save is backed up before the visit." : "The island plays like the normal game without them.");
        return string.Join(" ", said);
    }

    /// <summary>"Don't ask again": these are not asked about until the island is visited with them again.</summary>
    public static void Forget(string profileDir, IEnumerable<string> ids)
    {
        var gone = ids.ToHashSet(Same);
        Write(profileDir, Read(profileDir).Where(m => !gone.Contains(m.Id)));
    }

    static void Write(string profileDir, IEnumerable<VisitedMod> mods)
    {
        var all = mods.ToArray();
        var f = Path.Combine(profileDir, FileName);
        try
        {
            if (all.Length == 0) { File.Delete(f); return; }
            Directory.CreateDirectory(profileDir);
            File.WriteAllText(f, JsonSerializer.Serialize(new Memory(all), Json));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }      // only a reminder: never a reason to stop a visit
    }
}