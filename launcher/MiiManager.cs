using System.Diagnostics;
using System.IO;
using System.Text.Json;

namespace LTDLauncher;

public sealed record MiiEntry(int Slot, string Name, string Id);
public sealed record MiiSave(string Label, string Profile);

/// <summary>One value of a save as ltdkit describes it ("save show --json", "mii details --json").</summary>
public sealed record SaveValue(string Key, string Label, string Kind, string Hint, string Value, int Min, int Max, IReadOnlyList<(string Key, string Label)> Choices)
{
    public int Step { get; init; } = 1;
    public static IReadOnlyList<SaveValue> Parse(string json)
    {
        using var doc = JsonDocument.Parse(json);
        return doc.RootElement.GetProperty("values").EnumerateArray().Select(v => new SaveValue(
            v.GetProperty("key").GetString()!, v.GetProperty("label").GetString()!, v.GetProperty("kind").GetString()!, v.GetProperty("hint").GetString() ?? "",
            v.GetProperty("value").ToString(), v.TryGetProperty("min", out var min) ? min.GetInt32() : 0, v.TryGetProperty("max", out var max) ? max.GetInt32() : 0,
            v.TryGetProperty("choices", out var c) ? c.EnumerateArray().Select(x => (x[0].GetString()!, x[1].GetString()!)).ToArray() : [])).ToArray();
    }
}

/// <summary>
/// v0.7: the Miis of an island save, through LTDSDK's ltdkit ("mii list / export / import / duplicate"), which reads and
/// writes Mii.sav with the game's own field list. Every change is refused while the game runs and is preceded by a
/// backup in the profile's save-backups folder.
/// </summary>
public sealed class MiiManager(NativeProject native)
{
    /// <summary>Import and duplicate stay off until a copied Mii is proven to load (a full copy crashed the game, 18 Dec 2026).</summary>
    public static bool WritesEnabled { get; set; } = false;

    public IReadOnlyList<MiiSave> Saves()
    {
        var profiles = new Profiles(native);
        var active = profiles.Active;
        var list = new List<MiiSave>();
        foreach (var name in profiles.Names().OrderBy(n => n == active ? 0 : 1))
            if (File.Exists(Path.Combine(profiles.PathOf(name), "save", "Mii.sav")))
                list.Add(new(name == active ? $"{name} (chosen profile)" : name, profiles.PathOf(name)));
        if (list.Count == 0 && File.Exists(Path.Combine(native.Profile, "save", "Mii.sav"))) list.Add(new("Your island", native.Profile));
        return list;
    }

    public (int Code, string Output) Run(params string[] args) => RunFor(120000, args);

    /// <summary>ltdkit with a longer limit (v0.11: building a .ltdlmod can compile code and copy models).</summary>
    public (int Code, string Output) RunFor(int milliseconds, params string[] args)
    {
        var kit = Path.Combine(native.ProjectRoot, "sdk-tools", "ltdkit.py");
        var start = new ProcessStartInfo(native.Interpreter) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true,
            RedirectStandardError = true, WorkingDirectory = native.ProjectRoot, StandardOutputEncoding = System.Text.Encoding.UTF8, StandardErrorEncoding = System.Text.Encoding.UTF8 };
        foreach (var a in new[] { "-I", "-X", "utf8", kit }) start.ArgumentList.Add(a);      // (-I ignores PYTHONIOENCODING: names with accents came back broken)
        foreach (var a in args) start.ArgumentList.Add(a);
        using var p = Process.Start(start) ?? throw new InvalidOperationException("Python did not start.");
        var err = p.StandardError.ReadToEndAsync();
        var output = p.StandardOutput.ReadToEnd();
        if (!p.WaitForExit(milliseconds)) { try { p.Kill(); } catch (InvalidOperationException) { } throw new InvalidOperationException("ltdkit took too long."); }
        return (p.ExitCode, (output + err.Result).Trim());
    }

    public IReadOnlyList<MiiEntry> List(string profile)
    {
        var (code, output) = Run("mii", "list", "--profile", profile, "--json");
        if (code != 0) throw new InvalidOperationException(output);
        using var doc = JsonDocument.Parse(output.Split('\n').Last(l => l.TrimStart().StartsWith('{')));
        return doc.RootElement.GetProperty("miis").EnumerateArray()
            .Select(m => new MiiEntry(m.GetProperty("slot").GetInt32(), m.GetProperty("name").GetString() ?? "", m.GetProperty("id").GetString() ?? ""))
            .ToArray();
    }

    // ---- v0.10: the Mii editor (ltdkit mii editor-data / look / set)

    /// <summary>The editor's part lists and icons, made once from the game's files into launcher\local-theme\mii-editor
    /// (kept on this PC, like the font and pointer).</summary>
    public string EditorFolder => Path.Combine(native.ProjectRoot, "launcher", "local-theme", "mii-editor");

    public JsonDocument EditorData()
    {
        var json = Path.Combine(EditorFolder, "mii-editor.json");
        if (!File.Exists(json)) Check(Run("mii", "editor-data", "--out", EditorFolder));
        return JsonDocument.Parse(File.ReadAllText(json));
    }

    public Dictionary<string, int> Look(string profile, int slot)
    {
        var (code, output) = Run("mii", "look", slot.ToString(), "--profile", profile, "--json");
        if (code != 0) throw new InvalidOperationException(output);
        using var doc = JsonDocument.Parse(output.Split('\n').Last(l => l.TrimStart().StartsWith('{')));
        return doc.RootElement.GetProperty("look").EnumerateObject().ToDictionary(p => p.Name, p => p.Value.GetInt32());
    }

    public string SetLook(string profile, int slot, IReadOnlyDictionary<string, int> changes)
    {
        var args = new List<string> { "mii", "set", slot.ToString() };
        args.AddRange(changes.Select(kv => kv.Key + "=" + kv.Value));
        args.Add("--profile"); args.Add(profile);
        return Check(Run(args.ToArray()));
    }

    public string Export(string profile, int slot, string file) => Check(Run("mii", "export", slot.ToString(), "--profile", profile, "--out", file));
    public string Import(string profile, string file) => Check(Run("mii", "import", file, "--profile", profile));
    public string Duplicate(string profile, int slot) => Check(Run("mii", "duplicate", slot.ToString(), "--profile", profile));

    // ---- v0.2: Mii files over a resident, and the save editor (ltdkit mii replace / details / edit, save show / set)
    public string Replace(string profile, int slot, string file) => Check(Run("mii", "replace", slot.ToString(), file, "--profile", profile));
    public IReadOnlyList<SaveValue> Details(string profile, int slot) => SaveValue.Parse(LastJson(Check(Run("mii", "details", slot.ToString(), "--profile", profile, "--json"))));
    public string Edit(string profile, int slot, IReadOnlyDictionary<string, string> changes) =>
        Check(Run(["mii", "edit", slot.ToString(), .. changes.Select(c => c.Key + "=" + c.Value), "--profile", profile]));
    public IReadOnlyList<SaveValue> SaveValues(string profile) => SaveValue.Parse(LastJson(Check(Run("save", "show", "--profile", profile, "--json"))));
    public string EditSave(string profile, IReadOnlyDictionary<string, string> changes) =>
        Check(Run(["save", "set", .. changes.Select(c => c.Key + "=" + c.Value), "--profile", profile]));

    /// <summary>What a Mii file holds: the name, and whether it is more than a look.</summary>
    public (string Name, bool Details, bool FacePaint) Info(string file)
    {
        using var doc = JsonDocument.Parse(LastJson(Check(Run("mii", "info", file, "--json"))));
        var r = doc.RootElement;
        return (r.GetProperty("name").GetString() ?? "", r.GetProperty("details").GetBoolean(), r.GetProperty("face_paint").GetBoolean());
    }

    private static string LastJson(string output) => output.Split('\n').LastOrDefault(l => l.TrimStart().StartsWith('{')) ?? throw new InvalidOperationException("ltdkit gave no answer.");
    private static string Check((int Code, string Output) r) => r.Code == 0 ? r.Output : throw new InvalidOperationException(r.Output);
}
