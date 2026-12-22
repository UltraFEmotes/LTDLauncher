using System.IO;
using System.Text.RegularExpressions;

namespace LTDLauncher;

/// <summary>v0.8: named save profiles. Each profile is one island save, native-test\profiles\&lt;Name&gt;\save\{Map,Mii,Player}.sav
/// (+ Ugc, PhotoStudio), the game's userdata folder. The chosen profile is used by every visit, with or without mods (before
/// v0.8 each set of mods had its own hidden save, local-data\mod-saves\&lt;hash&gt;). A visit with mods first backs up the
/// profile's save (profiles\&lt;Name&gt;\save-backups\before-mods-*, the last 5 kept).</summary>
public sealed class Profiles(string nativeRoot, string dataFolder)
{
    static readonly string[] Required = ["Map.sav", "Mii.sav", "Player.sav"];
    static readonly Regex NamePattern = new(@"^[A-Za-z0-9][A-Za-z0-9 _.\-]{0,31}$");
    const int KeepBackups = 5;

    public Profiles(NativeProject native) : this(native.Root, Path.Combine(native.ProjectRoot, "launcher", "local-data")) { }

    public string Root => Path.Combine(nativeRoot, "profiles");
    public string Legacy => Path.Combine(nativeRoot, "launcher-play-profile");
    string ActiveFile => Path.Combine(dataFolder, "active-profile.txt");

    public string PathOf(string name) => Path.Combine(Root, name);

    public IReadOnlyList<string> Names() => Directory.Exists(Root)
        ? Directory.EnumerateDirectories(Root).Select(Path.GetFileName).OfType<string>()
            .Where(n => NamePattern.IsMatch(n)).Order(StringComparer.OrdinalIgnoreCase).ToArray()
        : [];

    public string? Active
    {
        get
        {
            var names = Names();
            if (names.Count == 0) return null;
            try
            {
                var saved = File.Exists(ActiveFile) ? File.ReadAllText(ActiveFile).Trim() : "";
                var match = names.FirstOrDefault(n => string.Equals(n, saved, StringComparison.OrdinalIgnoreCase));
                if (match is not null) return match;
            }
            catch (IOException) { }
            return names[0];
        }
    }

    /// <summary>The game's userdata folder for the chosen profile (the pre-profile folder while no profile exists).</summary>
    public string ActivePath => Active is { } name ? PathOf(name) : Legacy;

    public void SetActive(string name)
    {
        if (!Names().Contains(name, StringComparer.OrdinalIgnoreCase)) throw new InvalidOperationException($"There is no profile \"{name}\".");
        Directory.CreateDirectory(dataFolder);
        File.WriteAllText(ActiveFile, name);
    }

    public static string? CheckName(string name) =>
        !NamePattern.IsMatch(name) ? "Use 1-32 letters, digits, spaces, _ . or - (starting with a letter or digit)."
        : name.TrimEnd() != name || name.EndsWith('.') ? "A name can't end with a space or a dot."
        : null;

    /// <summary>A new, empty profile: the game starts a new island in it.</summary>
    public string Create(string name)
    {
        var dir = NewFolder(name);
        Directory.CreateDirectory(Path.Combine(dir, "save"));
        return dir;
    }

    /// <summary>A new profile holding a copy of the save in <paramref name="chosen"/> (the folder with the three .sav files,
    /// or one with a "save" folder inside).</summary>
    public string Import(string name, string chosen)
    {
        var source = FindSave(chosen) ?? throw new InvalidOperationException(
            "That folder has no Map.sav, Mii.sav and Player.sav (directly or in a \"save\" folder inside it).");
        var dir = NewFolder(name);
        try { CopyTree(source, Path.Combine(dir, "save")); }
        catch { Directory.Delete(dir, true); throw; }
        return dir;
    }

    /// <summary>First start of v0.8: the pre-profile island (launcher-play-profile) becomes the profile "Island", copied.</summary>
    public void EnsureOne()
    {
        if (Names().Count > 0) return;
        var old = Path.Combine(Legacy, "save");
        if (IsSave(old)) { CopyTree(old, Path.Combine(NewFolder("Island"), "save")); SetActive("Island"); }
    }

    /// <summary>Before a visit with mods: a copy of the profile's save; the last few are kept.</summary>
    public string? BackupBeforeMods(string profileDir)
    {
        var save = Path.Combine(profileDir, "save");
        if (!IsSave(save)) return null;
        var backups = Path.Combine(profileDir, "save-backups");
        var dest = Path.Combine(backups, "before-mods-" + DateTime.Now.ToString("yyyyMMdd-HHmmss"));
        if (Directory.Exists(dest)) return dest;
        CopyTree(save, dest);
        foreach (var stale in Directory.EnumerateDirectories(backups, "before-mods-*").Order(StringComparer.Ordinal).Reverse().Skip(KeepBackups))
            Directory.Delete(stale, true);
        return dest;
    }

    // ---- v0.9: "no mods on this profile", and the backups of a profile with Restore

    const string NoModsMarker = "no-mods.txt";
    public static bool NoMods(string profileDir) => File.Exists(Path.Combine(profileDir, NoModsMarker));
    public static void SetNoMods(string profileDir, bool on)
    {
        var f = Path.Combine(profileDir, NoModsMarker);
        if (on) File.WriteAllText(f, "LTDLauncher: visits with mods are refused for this profile (Profile > Manage).");
        else if (File.Exists(f)) File.Delete(f);
    }

    /// <summary>A backup: a whole save (a folder: before-mods-*, before-restore-*) or one file (Player.sav.&lt;time&gt;, written
    /// by the SDK's save edits, e.g. place unlock or a Mii change).</summary>
    public sealed record Backup(string Path, string Label, DateTime Time, bool WholeSave);

    public static IReadOnlyList<Backup> Backups(string profileDir)
    {
        var dir = Path.Combine(profileDir, "save-backups");
        if (!Directory.Exists(dir)) return [];
        var list = new List<Backup>();
        foreach (var d in Directory.EnumerateDirectories(dir))
            if (IsSave(d))
            {
                var n = Path.GetFileName(d);
                var kind = n.StartsWith("before-mods-") ? "before a visit with mods" : n.StartsWith("before-restore-") ? "before a restore" : n;
                list.Add(new(d, kind + " (whole save)", Directory.GetLastWriteTime(d), true));
            }
        foreach (var f in Directory.EnumerateFiles(dir))
        {
            var n = Path.GetFileName(f);
            var dot = n.IndexOf(".sav.", StringComparison.OrdinalIgnoreCase);
            if (dot > 0 && Required.Contains(n[..(dot + 4)], StringComparer.OrdinalIgnoreCase))
                list.Add(new(f, n[..(dot + 4)] + " only, before an SDK change", File.GetLastWriteTime(f), false));
        }
        return list.OrderByDescending(b => b.Time).ToArray();
    }

    /// <summary>Puts a backup back. The current save is kept first as save-backups\before-restore-&lt;time&gt;.</summary>
    public string Restore(string profileDir, Backup b)
    {
        var save = Path.Combine(profileDir, "save");
        var keep = Path.Combine(profileDir, "save-backups", "before-restore-" + DateTime.Now.ToString("yyyyMMdd-HHmmss"));
        if (IsSave(save) && !Directory.Exists(keep)) CopyTree(save, keep);
        if (b.WholeSave)
        {
            var temp = save + ".restoring";
            if (Directory.Exists(temp)) Directory.Delete(temp, true);
            CopyTree(b.Path, temp);
            if (Directory.Exists(save)) Directory.Delete(save, true);
            Directory.Move(temp, save);
        }
        else
        {
            var name = Path.GetFileName(b.Path);
            File.Copy(b.Path, Path.Combine(save, name[..(name.IndexOf(".sav.", StringComparison.OrdinalIgnoreCase) + 4)]), overwrite: true);
        }
        return keep;
    }

    public static string? FindSave(string chosen)
    {
        if (IsSave(chosen)) return chosen;
        var sub = Path.Combine(chosen, "save");
        return IsSave(sub) ? sub : null;
    }

    public static bool HasIsland(string profileDir) => IsSave(Path.Combine(profileDir, "save"));

    static bool IsSave(string dir) => Directory.Exists(dir) && Required.All(f => File.Exists(Path.Combine(dir, f)));

    string NewFolder(string name)
    {
        if (CheckName(name) is { } problem) throw new InvalidOperationException(problem);
        if (Names().Contains(name, StringComparer.OrdinalIgnoreCase)) throw new InvalidOperationException($"A profile \"{name}\" exists already.");
        var dir = PathOf(name);
        Directory.CreateDirectory(dir);
        return dir;
    }

    static void CopyTree(string from, string to)
    {
        Directory.CreateDirectory(to);
        foreach (var dir in Directory.EnumerateDirectories(from, "*", SearchOption.AllDirectories))
        {
            if (new DirectoryInfo(dir).LinkTarget is not null) throw new InvalidOperationException("The save contains a linked folder.");
            Directory.CreateDirectory(Path.Combine(to, Path.GetRelativePath(from, dir)));
        }
        foreach (var file in Directory.EnumerateFiles(from, "*", SearchOption.AllDirectories))
        {
            if (new FileInfo(file).LinkTarget is not null) throw new InvalidOperationException("The save contains a linked file.");
            File.Copy(file, Path.Combine(to, Path.GetRelativePath(from, file)), overwrite: false);
        }
    }
}
