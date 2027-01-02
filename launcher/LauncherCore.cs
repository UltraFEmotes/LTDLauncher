using System.IO;
using System.Diagnostics;
using System.Text.Json;

namespace LTDLauncher;

public sealed record LaunchProfile(string? Executable = null, string? ModsFolder = null, string? SelectedBuild = null, bool AmdFixes = false);      // (AmdFixes: read by nothing since v0.3.4, kept so that older launchers read the same file)
public sealed record ModCard(string Name, string Contents);

public static class LauncherCore
{
    public static bool UsesProject(LaunchProfile profile) => profile.SelectedBuild switch
    {
        "project" => true,
        "external" => false,
        _ => string.IsNullOrWhiteSpace(profile.Executable)
    };
    public static string ProfilePath => Path.Combine(Environment.GetFolderPath(
        Environment.SpecialFolder.LocalApplicationData), "LTDLauncher", "profile.json");

    public static LaunchProfile ReadProfile(string path) => !File.Exists(path)
        ? new()
        : JsonSerializer.Deserialize<LaunchProfile>(File.ReadAllText(path)) ?? new();

    public static void WriteProfile(string path, LaunchProfile profile)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            File.WriteAllText(temp, JsonSerializer.Serialize(profile, new JsonSerializerOptions { WriteIndented = true }));
            File.Move(temp, path, overwrite: true);
        }
        finally
        {
            if (File.Exists(temp)) File.Delete(temp);
        }
    }

    private static bool LocalAbsolute(string? path) => !string.IsNullOrWhiteSpace(path)
        && Path.IsPathFullyQualified(path) && !path.StartsWith(@"\\", StringComparison.Ordinal);

    public static bool CanLaunch(LaunchProfile p) => LocalAbsolute(p.Executable)
        && string.Equals(Path.GetExtension(p.Executable), ".exe", StringComparison.OrdinalIgnoreCase)
        && File.Exists(p.Executable);

    public static ProcessStartInfo BuildLaunch(LaunchProfile p)
    {
        if (!CanLaunch(p)) throw new InvalidOperationException("Choose an existing local Windows game executable first.");
        var exe = Path.GetFullPath(p.Executable!);
        var start = new ProcessStartInfo(exe) { WorkingDirectory = Path.GetDirectoryName(exe)!, UseShellExecute = false };
        NativeBridgeGate.RemoveInherited(start.Environment);
        return start;
    }

    public static string? GetModsPath(LaunchProfile p)
    {
        if (LocalAbsolute(p.ModsFolder)) return p.ModsFolder;
        if (!LocalAbsolute(p.Executable)) return null;
        var exeFolder = Path.GetDirectoryName(p.Executable!)!;
        // The native port's release adds build/mods beside its top-level EXE.
        if (string.Equals(Path.GetFileName(p.Executable), "Tomodachi Life.exe", StringComparison.OrdinalIgnoreCase))
            return Path.Combine(exeFolder, "build", "mods");
        return Path.Combine(exeFolder, "mods");
    }

    public static IReadOnlyList<ModCard> ScanMods(string? directory)
    {
        if (!LocalAbsolute(directory) || !Directory.Exists(directory)) return Array.Empty<ModCard>();
        var options = new EnumerationOptions { AttributesToSkip = FileAttributes.ReparsePoint | FileAttributes.System, IgnoreInaccessible = true };
        return Directory.EnumerateDirectories(directory!, "*", options).OrderBy(
            Path.GetFileName, StringComparer.OrdinalIgnoreCase).Select(folder =>
        {
            bool plugin = File.Exists(Path.Combine(folder, "plugin.dll"));
            bool assets = Directory.Exists(Path.Combine(folder, "romfs")) ||
                Directory.Exists(Path.Combine(folder, "atmosphere", "contents", "010051F0207B2000", "romfs"));
            var type = plugin ? (assets ? "Code plugin + asset files" : "Code plugin")
                              : (assets ? "Asset files" : "Contents not recognized");
            return new ModCard(Path.GetFileName(folder), type);
        }).ToArray();
    }
}
