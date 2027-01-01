using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace LTDLauncher;

public sealed record ModManifest(string Id, string Name, string Version,
    string GameVersion, string Kind, string EntryPoint, ModUnlock[]? Unlocks = null, ModCloth[]? Clothes = null, ModPart[]? Parts = null,
    JsonElement? Author = null, JsonElement? Description = null)
{
    /// <summary>v0.3.3: who made it and what it does, for its card; anything that is not a text counts as missing.</summary>
    public string AuthorText => Line(Author, 60);
    public string DescriptionText => Line(Description, 400);
    private static string Line(JsonElement? value, int most)
    {
        if (value is not { ValueKind: JsonValueKind.String } v) return "";
        var text = new string(v.GetString()!.Select(c => char.IsControl(c) ? ' ' : c).ToArray()).Trim();
        return text.Length <= most ? text : text[..(char.IsHighSurrogate(text[most - 1]) ? most - 1 : most)].TrimEnd() + "...";
    }
}
/// <summary>v0.9: a place or object the mod adds (Key, its actor key) that the island's unlock list must hold for the game's
/// menus to offer it, in the state of an original the island has unlocked already (Like). The launcher applies these to the
/// chosen profile before a visit with the mod (ltdkit place unlock), after backing the save up.</summary>
public sealed record ModUnlock(string Key, string Like);
/// <summary>A piece of clothing the mod adds: its slot in the save, its colours, and how many of each the island's wardrobe
/// gets at the first visit (ltdkit cloth clone writes it, ltdkit cloth unlock reads it from the mod's folder).</summary>
public sealed record ModCloth(string Key, int Index, int Colors, int Give = 1);
/// <summary>A Mii part the mod adds: its type (Eye, Hair, ...) and its number in that type (ltdkit part clone writes it).</summary>
public sealed record ModPart(string Key, string Type, int Index);
public sealed record LocalMod(ModManifest Manifest, string Folder)
{
    public bool HasCode => Manifest.Kind is "native" or "mixed";
    public bool HasAssets => Manifest.Kind is "romfs" or "mixed";
}
public sealed record ModRejection(string Package, string Issue);
public sealed record ModCatalog(IReadOnlyList<LocalMod> Available, IReadOnlyList<ModRejection> Issues)
{
    public int Rejected => Issues.Count;
}
public sealed class ModStage(string root, string mods, string save, IReadOnlyList<LocalMod> packages) : IDisposable
{
    public string Mods => mods;
    public string Save => save;
    public IReadOnlyList<LocalMod> Packages => packages;
    public IReadOnlyList<string> NativeTitles => Packages.Where(m => m.HasCode).Select(m => m.Manifest.Name).ToArray();
    public void Dispose() => ProjectMods.CleanStage(root, mods);
}

public sealed class ProjectMods(string projectRoot)
{
    private static readonly JsonSerializerOptions Json = new() { PropertyNameCaseInsensitive = true, WriteIndented = true };
    private static readonly Regex IdPattern = new(@"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$", RegexOptions.CultureInvariant);
    private static readonly Regex VersionPattern = new(@"^\d+(?:\.\d+){1,3}(?:[-+][A-Za-z0-9.-]{1,24})?$", RegexOptions.CultureInvariant);
    private static readonly Regex DevicePattern = new(@"^(CON|PRN|AUX|NUL|COM[0-91-3]|LPT[0-91-3])$", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
    private static readonly StringComparer IgnoreCase = StringComparer.OrdinalIgnoreCase;
    private static readonly Regex UnlockKey = new(@"^[A-Za-z][A-Za-z0-9_]{0,47}$", RegexOptions.CultureInvariant);

    /// <summary>The unlocks of a set of mods; two mods naming one key are refused (they would fight over it).</summary>
    public static IReadOnlyList<ModUnlock> UnlocksOf(IEnumerable<LocalMod> mods)
    {
        var all = mods.SelectMany(m => (m.Manifest.Unlocks ?? []).Select(u => (Mod: m.Manifest.Name, Unlock: u))).ToArray();
        var clash = all.GroupBy(x => x.Unlock.Key, IgnoreCase).FirstOrDefault(g => g.Select(x => x.Mod).Distinct().Count() > 1);
        if (clash is not null)
            throw new InvalidOperationException($"Two mods both add \"{clash.Key}\" ({string.Join(", ", clash.Select(x => x.Mod).Distinct())}). Untick one of them.");
        return all.Select(x => x.Unlock).ToArray();
    }

    /// <summary>The folders of the mods that add clothes; two pieces in one slot of the save are refused.</summary>
    public static IReadOnlyList<string> ClothesOf(IEnumerable<LocalMod> mods)
    {
        var with = mods.Where(m => m.Manifest.Clothes is { Length: > 0 }).ToArray();
        var clash = with.SelectMany(m => m.Manifest.Clothes!.Select(c => (Mod: m.Manifest.Name, Cloth: c)))
            .GroupBy(x => x.Cloth.Index).FirstOrDefault(g => g.Select(x => x.Cloth.Key).Distinct().Count() > 1);
        if (clash is not null)
            throw new InvalidOperationException($"Two mods add clothes in the same slot ({string.Join(" and ", clash.Select(x => $"{x.Cloth.Key} from {x.Mod}"))}). Untick one of them.");
        return with.Select(m => m.Folder).ToArray();
    }

    /// <summary>Two mods' Mii parts of one type with one number are refused: a Mii could not tell them apart.</summary>
    public static void CheckParts(IEnumerable<LocalMod> mods)
    {
        var clash = mods.SelectMany(m => (m.Manifest.Parts ?? []).Select(p => (Mod: m.Manifest.Name, Part: p)))
            .GroupBy(x => (x.Part.Type, x.Part.Index)).FirstOrDefault(g => g.Select(x => x.Part.Key).Distinct().Count() > 1);
        if (clash is not null)
            throw new InvalidOperationException($"Two mods add a Mii part with the same number ({string.Join(" and ", clash.Select(x => $"{x.Part.Key} from {x.Mod}"))}). Untick one of them.");
    }
    private const long ByteLimit = 512L * 1024 * 1024;
    public string Source => Path.Combine(projectRoot, "mod-kit");
    public string Data => Path.Combine(projectRoot, "launcher", "local-data");
    public string Selection => Path.Combine(Data, "project-mods.json");

    public ModCatalog Scan()
    {
        var entries = new List<LocalMod>();
        var rejected = new List<ModRejection>();
        bool hasSource = Directory.Exists(Source);
        if (hasSource) CheckRegular(Source);
        foreach (var folder in hasSource ? Directory.EnumerateDirectories(Source) : Enumerable.Empty<string>())
        {
            try
            {
                CheckRegular(folder);
                if (File.Exists(Path.Combine(folder, "mod.json")))
                {
                    var package = ReadOne(folder);
                    if (NativeBridgeGate.IsReservedId(package.Manifest.Id))
                        throw new InvalidOperationException("This ID is reserved for the reviewed SDK package.");
                    entries.Add(package);
                }
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException)
            {
                rejected.Add(new ModRejection(DisplayFolder(folder), e switch
                {
                    JsonException => "mod.json is not valid JSON.",
                    InvalidOperationException => e.Message,
                    _ => "Could not read this package."
                }));
            }
        }
        // Only the exact built-in reviewed location is considered; no SDK directories are scanned.
        foreach (var id in NativeBridgeGate.PackageIds)
        { var hookFolder = NativeBridgeGate.PackageDirectory(projectRoot, id);
        if (Directory.Exists(hookFolder))
        {
            try
            {
                CheckRegular(Path.Combine(projectRoot, "sdk-native"));
                CheckRegular(Path.Combine(projectRoot, "sdk-native", "dist"));
                CheckRegular(hookFolder);
                var hook = ReadOne(hookFolder);
                if (hook.Manifest.Id != id || hook.Manifest.Kind != "native")
                    throw new InvalidOperationException("The SDK package manifest ID is not the reviewed plugin.");
                entries.Add(hook);
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException)
            {
                rejected.Add(new ModRejection(id,
                    e is InvalidOperationException ? e.Message : "Could not read the optional SDK package."));
            }
        }
        }
        var unique = entries.GroupBy(m => m.Manifest.Id, IgnoreCase).ToArray();
        foreach (var mod in unique.Where(g => g.Count() != 1).SelectMany(g => g))
            rejected.Add(new ModRejection(DisplayFolder(mod.Folder), "Two or more packages use this mod ID."));
        return new(unique.Where(g => g.Count() == 1).Select(g => g.Single())
            .OrderBy(m => m.Manifest.Name, IgnoreCase).ToArray(), rejected);
    }

    private static string DisplayFolder(string folder) => new(
        Path.GetFileName(folder).Where(ch => !char.IsControl(ch)).Take(90).ToArray());

    private static LocalMod ReadOne(string folder)
    {
        var manifestPath = Path.Combine(folder, "mod.json");
        CheckRegular(manifestPath);
        if (new FileInfo(manifestPath).Length > 16384) throw new InvalidOperationException("Mod manifest is too large.");
        var m = JsonSerializer.Deserialize<ModManifest>(File.ReadAllText(manifestPath), Json);
        if (m is null || m.Id is null || !IdPattern.IsMatch(m.Id) || !ValidPart(m.Id)
            || string.IsNullOrWhiteSpace(m.Name) || m.Name.Length > 70 || m.Name.Any(char.IsControl)
            || m.Version is null || !VersionPattern.IsMatch(m.Version)
            || m.GameVersion is not ("1.0.0" or "1.0.4")
            || m.Kind is not ("native" or "romfs" or "mixed")
            || m.EntryPoint != (m.Kind == "romfs" ? "romfs" : "plugin.dll"))
            throw new InvalidOperationException("Unsupported launcher mod manifest.");
        if (m.Unlocks is { } unlocks && (unlocks.Length > 64 || unlocks.Any(u => u is null || !UnlockKey.IsMatch(u.Key ?? "") || !UnlockKey.IsMatch(u.Like ?? ""))
            || unlocks.Select(u => u.Key).Distinct(IgnoreCase).Count() != unlocks.Length))
            throw new InvalidOperationException("mod.json \"unlocks\": up to 64 entries {\"key\": ..., \"like\": ...} of actor keys (letters, digits, _), each key once.");
        if (m.Clothes is { } clothes && (clothes.Length > 122 || clothes.Any(c => c is null || !UnlockKey.IsMatch(c.Key ?? "") || c.Index is < 0 or >= 1200
            || c.Colors is < 1 or > 16 || c.Give is < 0 or > 999) || clothes.Select(c => c.Index).Distinct().Count() != clothes.Length))
            throw new InvalidOperationException("mod.json \"clothes\" is not valid (ltdkit cloth clone writes it).");
        if (m.Parts is { } parts && (parts.Length > 256 || parts.Any(p => p is null || !UnlockKey.IsMatch(p.Key ?? "") || !UnlockKey.IsMatch(p.Type ?? "") || p.Index is < 0 or > 65535)
            || parts.Select(p => (p.Type, p.Index)).Distinct().Count() != parts.Length))
            throw new InvalidOperationException("mod.json \"parts\" is not valid (ltdkit part clone writes it).");
        var mod = new LocalMod(m, folder);
        var plugin = Path.Combine(folder, "plugin.dll");
        var assets = Path.Combine(folder, "romfs");
        if (mod.HasCode && !File.Exists(plugin) || mod.HasAssets && !Directory.Exists(assets))
            throw new InvalidOperationException("Declared mod entry point is missing.");
        if (mod.HasCode)
        {
            CheckRegular(plugin);
            if (new FileInfo(plugin).Length == 0) throw new InvalidOperationException("plugin.dll is empty.");
        }
        if (mod.HasAssets) CheckRegular(assets);
        return mod;
    }

    public string[] ReadSelection()
    {
        if (!Directory.Exists(Data)) return [];
        CheckRegular(Data);
        if (!File.Exists(Selection)) return [];
        CheckRegular(Selection);
        if (new FileInfo(Selection).Length > 16384) throw new InvalidOperationException("Saved mod selection is too large.");
        var ids = JsonSerializer.Deserialize<string[]>(File.ReadAllText(Selection), Json) ?? [];
        return ids.Where(x => x is not null && IdPattern.IsMatch(x) && ValidPart(x)).Distinct(IgnoreCase).Take(32).ToArray();
    }

    public (string[] Ids, bool Unreadable) RestoreSelection()
    {
        try { return (ReadSelection(), false); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException)
        { return (Array.Empty<string>(), true); }
    }

    public void WriteSelection(IEnumerable<string> ids)
    {
        CheckRegular(Path.Combine(projectRoot, "launcher"));
        MakeSafeDirectory(Data);
        if (File.Exists(Selection)) CheckRegular(Selection);
        string[] ready = ids.Distinct(IgnoreCase).Order(IgnoreCase).ToArray();
        if (ready.Length > 32 || ready.Any(id => !IdPattern.IsMatch(id) || !ValidPart(id)))
            throw new InvalidOperationException("Select up to 32 valid mod postcards.");
        var temp = Selection + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            File.WriteAllText(temp, JsonSerializer.Serialize(ready, Json));
            File.Move(temp, Selection, overwrite: true);
        }
        finally { if (File.Exists(temp)) File.Delete(temp); }
    }

    /// <summary>The save a set of mods plays on (ids in Stage's sorted order): one per game version and set of id@version.</summary>
    public string SaveFolder(string gameVersion, IEnumerable<LocalMod> picked)
    {
        var keyMaterial = gameVersion + "|" + string.Join("|",
            picked.OrderBy(x => x.Manifest.Id, IgnoreCase).Select(x => x.Manifest.Id.ToUpperInvariant() + "@" + x.Manifest.Version));
        var hash = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(keyMaterial)))[..32];
        return Path.Combine(Data, "mod-saves", hash);
    }

    /// <param name="merge">v0.11.1: combines mods that hold the same game file (ltdkit merge-stage on the staged folder; returns
    /// an error to show, or null). Without it two mods holding one file are refused, as before.</param>
    public ModStage Stage(IEnumerable<string> selected, string gameVersion, Func<string, string?>? merge = null)
    {
        var ids = selected.Order(IgnoreCase).ToArray();
        if (ids.Length is 0 or > 32 || ids.Distinct(IgnoreCase).Count() != ids.Length ||
            ids.Any(id => !IdPattern.IsMatch(id) || !ValidPart(id)))
            throw new InvalidOperationException("Select one to 32 valid, unique mods.");
        var catalog = Scan().Available.ToDictionary(m => m.Manifest.Id, IgnoreCase);
        var picked = ids.Select(id => catalog.TryGetValue(id, out var m) && m.Manifest.GameVersion == gameVersion
            ? m : throw new InvalidOperationException($"'{id}' is missing, rejected or incompatible with this game version.")).ToArray();
        var assets = new Dictionary<string, bool>(IgnoreCase);
        int shared = 0;                                   // files more than one mod holds
        var copies = new List<(string Source, string Destination)>();
        var tables = new List<string>();                  // staged copies of the resource size table, merged below
        long bytes = 0;
        foreach (var mod in picked)
        {
            var id = mod.Manifest.Id;
            if (mod.HasCode)
            {
                Plan(Path.Combine(mod.Folder, "plugin.dll"), Path.Combine(id, "plugin.dll"));
                // v0.11.2: a code mod's own settings files beside its plugin (clock.txt, minigame.txt, ...): the plugin reads them
                // from its staged folder (mod_dir). Small text files of the mod's top level only.
                foreach (var file in Directory.EnumerateFiles(mod.Folder))
                {
                    var name = Path.GetFileName(file);
                    var ext = Path.GetExtension(name).ToLowerInvariant();
                    if (ext is ".txt" or ".json" or ".ini" && !name.Equals("mod.json", StringComparison.OrdinalIgnoreCase)
                        && ValidPart(name) && new FileInfo(file).Length <= 65536)
                        Plan(file, Path.Combine(id, name));
                }
            }
            if (!mod.HasAssets) continue;
            int beforeAssetFiles = copies.Count;
            var stack = new Stack<(string Path, string Key, int Depth)>();
            stack.Push((Path.Combine(mod.Folder, "romfs"), "", 0));
            while (stack.Count > 0)
            {
                var (folder, parent, depth) = stack.Pop();
                CheckRegular(folder);
                if (depth > 24) throw new InvalidOperationException("Mod asset folders are nested too deeply.");
                foreach (var file in Directory.EnumerateFileSystemEntries(folder))
                {
                    if (!ValidPart(Path.GetFileName(file))) throw new InvalidOperationException("Invalid asset file name.");
                    var at = File.GetAttributes(file);
                    if ((at & FileAttributes.ReparsePoint) != 0) throw new InvalidOperationException("Linked mod files are not supported.");
                    var key = Path.Combine(parent, Path.GetFileName(file));
                    bool isDirectory = (at & FileAttributes.Directory) != 0;
                    if (!isDirectory && SizeTable.IsTablePath(key))
                    {
                        tables.Add(Path.Combine(id, "romfs", key));
                        Plan(file, Path.Combine(id, "romfs", key));
                        continue;
                    }
                    if (assets.TryGetValue(key, out var existing))
                    {
                        if (isDirectory != existing)
                            throw new InvalidOperationException("These mods have an incompatible folder layout (a file in one is a folder in another).");
                        if (!isDirectory)
                        {
                            if (merge is null) throw new InvalidOperationException("These mods override the same asset or have an incompatible folder layout.");
                            shared++;                     // each mod's copy is staged; merge combines them below
                        }
                    }
                    assets[key] = isDirectory;
                    if (assets.Count > 24_000) throw new InvalidOperationException("Selected mods contain too many assets.");
                    if (isDirectory) stack.Push((file, key, depth + 1));
                    else Plan(file, Path.Combine(id, "romfs", key));
                }
            }
            if (copies.Count == beforeAssetFiles)
                throw new InvalidOperationException($"'{id}' declares assets but contains no ROMFS files.");
        }
        void Plan(string src, string dest)
        {
            CheckRegular(src);
            bytes = checked(bytes + new FileInfo(src).Length);
            if (bytes > ByteLimit || copies.Count >= 20_000)
                throw new InvalidOperationException("Selected mods exceed the launcher session size limit.");
            copies.Add((src, dest));
        }

        var stageRoot = Path.Combine(Data, "staged-mods");
        CheckRegular(Path.Combine(projectRoot, "launcher"));
        MakeSafeDirectory(Data);
        MakeSafeDirectory(stageRoot);
        var stage = Path.Combine(stageRoot, Guid.NewGuid().ToString("N"));
        MakeSafeDirectory(stage);
        try
        {
            foreach (var (src, dest) in copies)
            {
                CheckRegular(src);
                var to = Path.Combine(stage, dest);
                Directory.CreateDirectory(Path.GetDirectoryName(to)!);
                File.Copy(src, to, overwrite: false);
            }
            foreach (var mod in picked.Where(m => m.HasCode))         // v0.3.3: what the player chose behind the mod's gear
                if (ModSettings.Of(mod.Folder) is { Count: > 0 } own)
                    File.WriteAllText(Path.Combine(stage, mod.Manifest.Id, ModSettings.Values), ModSettings.ValuesText(own, ModSettings.Read(Data, mod.Manifest.Id, own)));
            if (tables.Count > 1)
            {
                byte[] merged;
                try { merged = SizeTable.Merge(tables.Select(t => File.ReadAllBytes(Path.Combine(stage, t))).ToArray()); }
                catch (InvalidDataException e) { throw new InvalidOperationException(e.Message); }
                foreach (var t in tables) File.WriteAllBytes(Path.Combine(stage, t), merged);
            }
            if (shared > 0 && merge is not null && merge(stage) is { } clash)
                throw new InvalidOperationException(clash);
            var saveRoot = Path.Combine(Data, "mod-saves");
            if (Directory.Exists(saveRoot)) CheckRegular(saveRoot);
            var save = SaveFolder(gameVersion, picked);
            if (Directory.Exists(save)) CheckRegular(save);
            // The wrapper creates the new save only if the player confirms and starts.
            return new ModStage(stageRoot, stage, save, picked);
        }
        catch { CleanStage(stageRoot, stage); throw; }
    }

    internal static void CleanStage(string stageRoot, string stage)
    {
        try
        {
            var root = Path.GetFullPath(stageRoot);
            var path = Path.GetFullPath(stage);
            if (!IgnoreCase.Equals(root, Path.GetDirectoryName(path)) ||
                !Guid.TryParseExact(Path.GetFileName(path), "N", out _) || !Directory.Exists(path)) return;
            CheckRegular(Path.GetDirectoryName(root)!);
            CheckRegular(root);
            var check = new Stack<string>();
            check.Push(path);
            while (check.TryPop(out var next))
            {
                CheckRegular(next);
                if (Directory.Exists(next))
                    foreach (var entry in Directory.EnumerateFileSystemEntries(next)) check.Push(entry);
            }
            Directory.Delete(path, recursive: true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException) { }
    }

    private static bool ValidPart(string name) => !string.IsNullOrWhiteSpace(name) && name is not "." and not ".."
        && !name.EndsWith(' ') && !name.EndsWith('.') && !name.Contains('\\') && !name.Contains('/')
        && name.IndexOfAny(Path.GetInvalidFileNameChars()) < 0 && !DevicePattern.IsMatch(name.Split('.')[0]);
    private static void CheckRegular(string path)
    {
        var attr = File.GetAttributes(path);
        if ((attr & FileAttributes.ReparsePoint) != 0)
            throw new InvalidOperationException("Linked profiles, mod files and folders are not supported.");
    }
    private static void MakeSafeDirectory(string path)
    {
        if (Directory.Exists(path)) CheckRegular(path);
        else Directory.CreateDirectory(path);
    }
}
