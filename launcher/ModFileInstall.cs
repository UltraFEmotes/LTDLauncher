using System.IO;
using System.IO.Compression;
using System.Text.Json;
using Microsoft.Win32;

namespace LTDLauncher;

/// <summary>v0.11: a .ltdlmod file, LTDSDK's one-file mod. It holds the mod's SOURCE (mod.json, recipe.json and the mod's own
/// changes), never the game's files; installing builds it against this PC's game dump with ltdkit compile, into mod-kit.</summary>
public sealed record ModFileInfo(string Id, string Name, string Version, string GameVersion, string Author, string Description,
    bool HasCode, IReadOnlyList<string> Steps, int Files);

public static class ModFileInstall
{
    public const string Extension = ".ltdlmod";
    private const long ManifestLimit = 16384;

    /// <summary>What a .ltdlmod says about itself (read without unpacking it).</summary>
    public static ModFileInfo Read(string path)
    {
        using var zip = ZipFile.OpenRead(path);
        string Text(string name)
        {
            var e = zip.GetEntry(name) ?? throw new InvalidOperationException($"This is not a mod file: it has no {name}.");
            if (e.Length > ManifestLimit) throw new InvalidOperationException($"{name} is too large.");
            using var r = new StreamReader(e.Open());
            return r.ReadToEnd();
        }
        using var manifest = JsonDocument.Parse(Text("mod.json"));
        var m = manifest.RootElement;
        string S(string key) => m.TryGetProperty(key, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString()! : "";
        if (!m.TryGetProperty("ltdlmod", out var format) || format.ValueKind != JsonValueKind.Number || format.GetInt32() != 1)
            throw new InvalidOperationException("This .ltdlmod is made for another LTDSDK version (format 1 is supported).");
        var steps = new List<string>();
        using (var recipe = JsonDocument.Parse(Text("recipe.json")))
            if (recipe.RootElement.TryGetProperty("steps", out var list) && list.ValueKind == JsonValueKind.Array)
                foreach (var s in list.EnumerateArray())
                    if (s.TryGetProperty("do", out var d) && d.ValueKind == JsonValueKind.String) steps.Add(d.GetString()!);
        bool code = steps.Contains("code build") || zip.Entries.Any(e => e.FullName.Equals("plugin.dll", StringComparison.OrdinalIgnoreCase)
            || e.FullName.StartsWith("code/", StringComparison.OrdinalIgnoreCase));
        return new ModFileInfo(S("id"), S("name"), S("version"), S("gameVersion"), S("author"), S("description"), code, steps, zip.Entries.Count);
    }

    public static string Describe(ModFileInfo info)
    {
        var lines = new List<string> { $"{info.Name}  (v{info.Version}, game {info.GameVersion})" };
        if (info.Author.Length > 0) lines.Add("By " + info.Author);
        if (info.Description.Length > 0) lines.Add(info.Description);
        lines.Add("");
        lines.Add("What it does: " + string.Join(", ", info.Steps.Distinct()));
        if (info.HasCode)
        {
            lines.Add("");
            lines.Add("THIS MOD CONTAINS CODE. Code runs on your PC with the same rights as the game. Install it only if you trust the person who made it.");
        }
        lines.Add("");
        lines.Add("Installing builds it from your own game files into the Mods list. Install it?");
        return string.Join(Environment.NewLine, lines);
    }

    /// <summary>Builds the mod into the project's mod-kit folder (ltdkit compile). Returns ltdkit's report.</summary>
    public static string Install(NativeProject project, string path)
    {
        var into = Path.Combine(project.ProjectRoot, "mod-kit");
        var (code, output) = new MiiManager(project).RunFor(15 * 60 * 1000, "compile", path, "--into", into);
        if (code != 0) throw new InvalidOperationException(output.Split('\n').LastOrDefault(l => l.Trim().Length > 0)?.Trim() ?? "The mod could not be built.");
        return output;
    }

    private const string ProgId = "LTDLauncher.ltdlmod";
    public static bool Associated(string exe)
    {
        using var cmd = Registry.CurrentUser.OpenSubKey($@"Software\Classes\{ProgId}\shell\open\command");
        using var ext = Registry.CurrentUser.OpenSubKey($@"Software\Classes\{Extension}");
        return cmd?.GetValue(null) is string c && c.Contains(exe, StringComparison.OrdinalIgnoreCase) && ext?.GetValue(null) as string == ProgId;
    }

    /// <summary>Double-clicking a .ltdlmod opens LTDLauncher, which offers to install it (this Windows user only).</summary>
    public static void Associate(string exe)
    {
        using (var ext = Registry.CurrentUser.CreateSubKey($@"Software\Classes\{Extension}")) ext.SetValue(null, ProgId);
        using (var prog = Registry.CurrentUser.CreateSubKey($@"Software\Classes\{ProgId}")) prog.SetValue(null, "LTDLauncher mod");
        using (var icon = Registry.CurrentUser.CreateSubKey($@"Software\Classes\{ProgId}\DefaultIcon")) icon.SetValue(null, $"\"{exe}\",0");
        using (var cmd = Registry.CurrentUser.CreateSubKey($@"Software\Classes\{ProgId}\shell\open\command")) cmd.SetValue(null, $"\"{exe}\" \"%1\"");
    }
}
