using System.IO;
using System.Text.Json;

namespace LTDLauncher;

/// <summary>One mod in the marketplace, as its list says it. Pictures are paths inside the list's own folder.</summary>
public sealed record MarketMod(string Id, string Name, string Author, string Category, string Version, string Short, string About,
    string[] Pictures, long Size, long Downloads, DateOnly? Updated, bool Code, string File = "", string Sha256 = "", long Likes = 0, bool Ai = false);

/// <summary>What the marketplace shows: a list (catalogue.json) with pictures next to it. It is not open yet: only a list in the
/// folder LTD_MARKET names is read, and without one the page says "Coming soon".</summary>
public sealed record Market(string Folder, bool Preview, string[] Featured, IReadOnlyList<MarketMod> Mods)
{
    public const string All = "All";
    /// <summary>What in the game a mod changes. "Whole game" is for the big ones that change a bit of everything.</summary>
    public static readonly string[] Categories = ["Miis", "Clothes", "Items", "Island", "Buildings", "Gameplay", "Sounds", "Menus & text", "Whole game"];
    public const string Other = "Other";
    public static readonly string[] Orders = ["Newest", "Most downloaded", "Name"];
    const long LargestList = 8 << 20, LargestPicture = 8 << 20;

    public static Market? FromEnvironment() =>
        Environment.GetEnvironmentVariable("LTD_MARKET") is { Length: > 0 } folder ? Load(folder) : null;

    /// <summary>Null when there is no list that can be read. A mod without a proper id or name is left out, the others stay.</summary>
    public static Market? Load(string folder)
    {
        try
        {
            var file = new FileInfo(Path.Combine(folder, "catalogue.json"));
            if (!file.Exists || file.Length > LargestList) return null;
            using var doc = JsonDocument.Parse(File.ReadAllText(file.FullName));
            var root = doc.RootElement;
            if (root.ValueKind != JsonValueKind.Object || Number(root, "format") != 1 || !root.TryGetProperty("mods", out var list) || list.ValueKind != JsonValueKind.Array) return null;
            var mods = new List<MarketMod>();
            foreach (var m in list.EnumerateArray())
            {
                if (m.ValueKind != JsonValueKind.Object) continue;
                string id = Line(m, "id", 80), name = Line(m, "name", 60), category = Line(m, "category", 30);
                if (!GoodId(id) || name.Length == 0 || mods.Any(x => x.Id.Equals(id, StringComparison.OrdinalIgnoreCase))) continue;
                mods.Add(new MarketMod(id, name, Line(m, "author", 60), Categories.FirstOrDefault(c => c.Equals(category, StringComparison.OrdinalIgnoreCase)) ?? Other,
                    Line(m, "version", 30), Line(m, "short", 140), Words(m, "about", 4000), Strings(m, "pictures").Where(GoodPicture).Take(8).ToArray(),
                    Math.Max(0, Number(m, "size")), Math.Max(0, Number(m, "downloads")),
                    DateOnly.TryParseExact(Line(m, "updated", 10), "yyyy-MM-dd", out var day) ? day : null,
                    m.TryGetProperty("code", out var code) && code.ValueKind == JsonValueKind.True,
                    Line(m, "file", 400), Line(m, "sha256", 64), Math.Max(0, Number(m, "likes")),
                    m.TryGetProperty("ai", out var ai) && ai.ValueKind == JsonValueKind.True));
            }
            return new Market(Path.GetFullPath(folder), root.TryGetProperty("preview", out var p) && p.ValueKind == JsonValueKind.True, Strings(root, "featured").ToArray(), mods);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or ArgumentException or NotSupportedException or InvalidOperationException) { return null; }
    }

    /// <summary>The categories that have mods, in their fixed order, with "All" in front.</summary>
    public string[] Shelves() => [All, .. Categories.Append(Other).Where(c => Mods.Any(m => m.Category == c))];

    public MarketMod? Window() => Featured.Select(id => Mods.FirstOrDefault(m => m.Id.Equals(id, StringComparison.OrdinalIgnoreCase))).FirstOrDefault(m => m is not null);

    /// <summary>Every word has to be somewhere in the mod's name, author, category or short text.</summary>
    public IReadOnlyList<MarketMod> Find(string category, string search, string order)
    {
        var words = search.Split(' ', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        var found = Mods.Where(m => (category == All || m.Category == category)
            && words.All(w => $"{m.Name}\n{m.Author}\n{m.Category}\n{m.Short}".Contains(w, StringComparison.CurrentCultureIgnoreCase)));
        return (order switch
        {
            "Most downloaded" => found.OrderByDescending(m => m.Downloads).ThenBy(m => m.Name, StringComparer.CurrentCultureIgnoreCase),
            "Name" => found.OrderBy(m => m.Name, StringComparer.CurrentCultureIgnoreCase),
            _ => found.OrderByDescending(m => m.Updated ?? DateOnly.MinValue).ThenBy(m => m.Name, StringComparer.CurrentCultureIgnoreCase)
        }).ToArray();
    }

    /// <summary>The picture's bytes, or null when it is missing, too big or a link to somewhere else.</summary>
    public byte[]? Picture(string name)
    {
        if (!GoodPicture(name)) return null;
        try
        {
            var file = new FileInfo(Path.Combine(Folder, name.Replace('/', Path.DirectorySeparatorChar)));
            return file.Exists && file.LinkTarget is null && file.Length <= LargestPicture ? File.ReadAllBytes(file.FullName) : null;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return null; }
    }

    public static string SizeText(long bytes) => bytes switch
    {
        <= 0 => "",
        < 1000 * 1000 => $"{Math.Max(1, bytes / 1000)} KB",
        < 10L * 1000 * 1000 => $"{bytes / 1e6:0.0} MB",
        _ => $"{bytes / 1e6:0} MB"
    };

    static bool GoodId(string id) => id.Length > 0 && id.All(c => char.IsAsciiLetterOrDigit(c) || c is '-' or '_' or '.');

    /// <summary>Only plain names inside the folder ("pictures/swim-1.jpg"): no drives, no way out, pictures only.</summary>
    public static bool GoodPicture(string name) => name.Length is > 0 and < 200
        && name.Split('/').All(part => part.Length > 0 && part[0] != '.' && part.All(c => char.IsAsciiLetterOrDigit(c) || c is '-' or '_' or '.'))
        && Path.GetExtension(name).ToLowerInvariant() is ".png" or ".jpg" or ".jpeg";

    static long Number(JsonElement of, string key) => of.TryGetProperty(key, out var v) && v.ValueKind == JsonValueKind.Number && v.TryGetInt64(out var n) ? n : 0;
    static IEnumerable<string> Strings(JsonElement of, string key) => of.TryGetProperty(key, out var v) && v.ValueKind == JsonValueKind.Array
        ? v.EnumerateArray().Where(x => x.ValueKind == JsonValueKind.String).Select(x => x.GetString()!) : [];
    static string Words(JsonElement of, string key, int longest)
    {
        var t = of.TryGetProperty(key, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString()! : "";
        t = new string(t.Where(c => c == '\n' || !char.IsControl(c)).ToArray()).Trim();
        return t.Length > longest ? t[..longest] : t;
    }
    static string Line(JsonElement of, string key, int longest) => Words(of, key, longest).Replace('\n', ' ');
}
