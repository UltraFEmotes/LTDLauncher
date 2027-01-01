using System.Globalization;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace LTDLauncher;

/// <summary>v0.3.3: one setting a mod offers (settings.json, written by its author; sdk-tools/ltdformats/modsettings.py explains
/// it and has the same rules). Every value is a text: on/off, the option, options with | between them, a whole number, the text,
/// or #RRGGBB.</summary>
public sealed record ModSetting(string Id, string Type, string Name, string Hint, string Default, IReadOnlyList<string> Options, int Min, int Max, int Step)
{
    private static readonly Regex Number = new(@"^-?[0-9]{1,9}\z", RegexOptions.CultureInvariant), Colour = new(@"^#[0-9A-Fa-f]{6}\z", RegexOptions.CultureInvariant);

    internal static string Line(string text) => new string(text.Select(c => c < 32 || c == 127 ? ' ' : c).ToArray()).Trim();

    /// <summary>The value as the mod gets it; the default for anything that does not fit.</summary>
    public string Clean(string? value)
    {
        if (value is null) return Default;
        switch (Type)
        {
            case "toggle": return value is "on" or "off" ? value : Default;
            case "choice": return Options.Contains(value) ? value : Default;
            case "multi":
                var picked = value.Length == 0 ? [] : value.Split('|');
                return picked.All(p => Options.Contains(p)) ? string.Join('|', Options.Where(o => picked.Contains(o))) : Default;
            case "slider":
                if (!Number.IsMatch(value)) return Default;
                long v = Math.Clamp(long.Parse(value, CultureInfo.InvariantCulture), Min, Max) - Min;
                return Math.Min(Min + (v + Step / 2) / Step * Step, Max).ToString(CultureInfo.InvariantCulture);
            case "color": return Colour.IsMatch(value) ? value.ToUpperInvariant() : Default;
            default:
                var text = Line(value);
                if (text.Length > Max) text = text[..(char.IsHighSurrogate(text[Max - 1]) ? Max - 1 : Max)];
                return text;
        }
    }
}

/// <summary>v0.3.3: a mod's settings and what the player chose (launcher\local-data\mod-settings\ID.json: outside the mod's folder,
/// so an update of the mod does not lose it).</summary>
public static class ModSettings
{
    public const string File = "settings.json", Values = "ltd-settings.txt";
    private static readonly Regex Id = new(@"^[A-Za-z][A-Za-z0-9_]{0,31}\z", RegexOptions.CultureInvariant);

    /// <summary>The settings of a mod's folder; none without the file, or when it is not valid (ltdkit tells its author what is wrong).</summary>
    public static IReadOnlyList<ModSetting> Of(string folder)
    {
        try
        {
            var file = new FileInfo(Path.Combine(folder, File));
            return file.Exists && file.LinkTarget is null && file.Length <= 65536 ? Parse(System.IO.File.ReadAllText(file.FullName)) ?? [] : [];
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return []; }
    }

    public static IReadOnlyList<ModSetting>? Parse(string json)
    {
        try
        {
            using var doc = JsonDocument.Parse(json);
            if (doc.RootElement.ValueKind != JsonValueKind.Object || !doc.RootElement.TryGetProperty("settings", out var rows)
                || rows.ValueKind != JsonValueKind.Array || rows.GetArrayLength() is 0 or > 40) return null;
            var all = rows.EnumerateArray().Select(One).ToArray();
            return all.Any(x => x is null) || all.Select(x => x!.Id).Distinct(StringComparer.OrdinalIgnoreCase).Count() != all.Length ? null : all.Select(x => x!).ToArray();
        }
        catch (Exception e) when (e is JsonException or InvalidOperationException) { return null; }
    }

    private static ModSetting? One(JsonElement r)
    {
        if (r.ValueKind != JsonValueKind.Object) return null;
        JsonElement? Get(string key) => r.TryGetProperty(key, out var v) && v.ValueKind != JsonValueKind.Null ? v : null;
        string? Text(string key, string otherwise, int most) => Get(key) is not { } v ? otherwise
            : v.ValueKind == JsonValueKind.String && v.GetString()!.Length <= most ? ModSetting.Line(v.GetString()!) : null;
        int? Whole(string key, int otherwise) => Get(key) is not { } v ? otherwise : v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out int n) && Math.Abs((long)n) < 1_000_000_000 ? n : null;
        if (Text("id", "", 32) is not { } id || !Id.IsMatch(id) || Text("type", "", 10) is not { } type || Text("name", id, 60) is not { Length: > 0 } name || Text("hint", "", 200) is not { } hint) return null;
        string[] options = [];
        int min = 0, max = 0, step = 1;
        if (type is "choice" or "multi")
        {
            if (Get("options") is not { ValueKind: JsonValueKind.Array } o || o.EnumerateArray().Any(x => x.ValueKind != JsonValueKind.String)) return null;
            options = o.EnumerateArray().Select(x => x.GetString()!).ToArray();
            if (options.Length < (type == "choice" ? 2 : 1) || options.Length > 24 || options.Distinct().Count() != options.Length
                || options.Any(x => x.Length is 0 or > 40 || x != ModSetting.Line(x) || x.Contains('|'))) return null;
        }
        else if (type == "slider")
        {
            if (Whole("min", 0) is not { } lo || Whole("max", 10) is not { } hi || Whole("step", 1) is not { } by || lo >= hi || by < 1 || by > hi - lo) return null;
            (min, max, step) = (lo, hi, by);
        }
        else if (type == "text") { if (Whole("max", 60) is not { } most || most is < 1 or > 200) return null; max = most; }
        else if (type is not ("toggle" or "color")) return null;
        string? wanted = Get("default") is not { } d
            ? type switch { "toggle" => "off", "choice" => options[0], "slider" => min.ToString(CultureInfo.InvariantCulture), "color" => "#FFFFFF", _ => "" }
            : (type, d.ValueKind) switch
            {
                ("toggle", JsonValueKind.True) => "on", ("toggle", JsonValueKind.False) => "off",
                ("multi", JsonValueKind.Array) when d.EnumerateArray().All(x => x.ValueKind == JsonValueKind.String && options.Contains(x.GetString()!))
                    => string.Join('|', options.Where(o => d.EnumerateArray().Any(x => x.GetString() == o))),
                ("slider", JsonValueKind.Number) when d.TryGetInt32(out int n) => n.ToString(CultureInfo.InvariantCulture),
                ("choice" or "text" or "color", JsonValueKind.String) => d.GetString(),
                _ => null
            };
        if (wanted is null) return null;
        var setting = new ModSetting(id, type, name, hint, "\0", options, min, max, step);
        var clean = setting.Clean(wanted);
        return clean == (type == "color" ? wanted.ToUpperInvariant() : wanted) ? setting with { Default = clean } : null;
    }

    private static string Place(string data, string mod) => Path.Combine(data, "mod-settings", mod + ".json");

    /// <summary>What the player chose for a mod, every setting with a value that fits.</summary>
    public static IReadOnlyDictionary<string, string> Read(string data, string mod, IReadOnlyList<ModSetting> settings)
    {
        Dictionary<string, JsonElement> chosen = [];
        try
        {
            var file = new FileInfo(Place(data, mod));
            if (file.Exists && file.LinkTarget is null && file.Length <= 262144)
                chosen = JsonSerializer.Deserialize<Dictionary<string, JsonElement>>(System.IO.File.ReadAllText(file.FullName)) ?? [];
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException) { }
        return settings.ToDictionary(s => s.Id, s => s.Clean(chosen.TryGetValue(s.Id, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : null));
    }

    public static void Write(string data, string mod, IReadOnlyList<ModSetting> settings, IReadOnlyDictionary<string, string> chosen)
    {
        var place = Place(data, mod);
        Directory.CreateDirectory(Path.GetDirectoryName(place)!);
        var temp = place + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            System.IO.File.WriteAllText(temp, JsonSerializer.Serialize(settings.ToDictionary(s => s.Id, s => s.Clean(chosen.GetValueOrDefault(s.Id))), new JsonSerializerOptions { WriteIndented = true }));
            System.IO.File.Move(temp, place, overwrite: true);
        }
        finally { if (System.IO.File.Exists(temp)) System.IO.File.Delete(temp); }
    }

    /// <summary>ltd-settings.txt in the mod's staged folder: ltdmod.h (ltd_setting ...) reads it.</summary>
    public static string ValuesText(IReadOnlyList<ModSetting> settings, IReadOnlyDictionary<string, string> chosen) =>
        string.Concat(settings.Select(s => $"{s.Id}={s.Clean(chosen.GetValueOrDefault(s.Id))}\n"));

    /// <summary>The settings as rows of the value window.</summary>
    public static IReadOnlyList<SaveValue> Rows(IReadOnlyList<ModSetting> settings, IReadOnlyDictionary<string, string> chosen) =>
        settings.Select(s => new SaveValue(s.Id, s.Name, s.Type switch { "choice" => "enum", _ => s.Type }, s.Hint, chosen[s.Id], s.Min, s.Max,
            s.Options.Select(o => (o, o)).ToArray()) { Step = s.Step }).ToArray();
}