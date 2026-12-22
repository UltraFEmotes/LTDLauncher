using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace LTDLauncher;

public sealed class NativeProject
{
    public string Root { get; }
    public string ProjectRoot => Path.GetDirectoryName(Root)!;
    public string Build => Path.Combine(Root, "build");
    public string Work => Path.Combine(Build, "work");
    public string Upstream => Path.Combine(Root, "upstream");
    public string Interpreter => Path.Combine(Upstream, "deps", "python", "python.exe");
    public string Script => Path.Combine(Upstream, "scripts", "run.py");
    /// <summary>The game's userdata folder: the chosen profile (v0.8, see Profiles), used by every visit.</summary>
    public string Profile => new Profiles(this).ActivePath;
    public string EmptyMods => Path.Combine(Root, "launcher-play-profile", "stock-mods");
    public string GameExecutable => Path.Combine(Work, "tomodachi_native.exe");
    public string ConfigFolder => Path.Combine(Build, "config");
    public string LogsFolder => Path.Combine(Build, "logs");
    public string GraphicsIni => Path.Combine(ConfigFolder, "graphics.ini");
    public string ControllersIni => Path.Combine(ConfigFolder, "controllers.ini");
    public string LockName => @"Local\LTDLauncher-" +
        Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(Root.ToUpperInvariant())))[..32];

    private NativeProject(string root) { Root = root; }

    public static NativeProject? Discover(string baseDirectory)
    {
        // The Release output can be several folders below the actual project.
        for (DirectoryInfo? dir = new(baseDirectory); dir is not null; dir = dir.Parent)
        {
            var native = Path.Combine(dir.FullName, "native-test");
            if (Directory.Exists(native) && Directory.Exists(Path.Combine(dir.FullName, "launcher")))
                return new NativeProject(native);
            if (dir.Parent is null) break;
        }
        return null;
    }

    public sealed record BuildCheck(string? Version, string Detail);

    public BuildCheck Inspect()
    {
        if (!File.Exists(Interpreter) || !File.Exists(Script))
            return new(null, "Local launcher tools are missing.");
        if (!File.Exists(GameExecutable) || !File.Exists(Path.Combine(Work, "tomodachi_game.dll"))
            || !File.Exists(Path.Combine(Work, "SDL3.dll")))
            return new(null, "The native build is incomplete. The executable or a runtime DLL is missing.");
        var statePath = Path.Combine(Build, "state.json");
        if (!File.Exists(statePath)) return new(null, "The native build has no version record.");
        try
        {
            if (new FileInfo(statePath).Length > 262144)
                return new(null, "The native build version record is unexpectedly large.");
            using var state = JsonDocument.Parse(File.ReadAllText(statePath));
            if (!state.RootElement.TryGetProperty("game_version", out var version)
                || version.ValueKind != JsonValueKind.String)
                return new(null, "The native build has no readable game version.");
            var candidate = version.GetString();
            if (candidate is not ("1.0.0" or "1.0.4"))
                return new(null, "This game version is not supported by the project launcher.");
            if (!File.Exists(Path.Combine(Build, "binaries", candidate, "main.elf")))
                return new(null, "The compiled game input for this version is missing.");
            return new(candidate, $"Game {candidate} - Native Windows build - Vulkan");
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException
                                  or InvalidOperationException)
        { return new(null, "Could not read the native build version record."); }
    }

    public string? ReadyVersion() => Inspect().Version;

    public bool AlreadyRunning()
    {
        var work = Path.TrimEndingDirectorySeparator(Work);
        foreach (var name in new[] { "tomodachi_native", "tomodachi_play", "tomodachi_fixes" })
        {
            foreach (var candidate in Process.GetProcessesByName(name))
            {
                using (candidate)
                {
                    try
                    {
                        var exe = candidate.MainModule?.FileName;
                        if (exe is null || string.Equals(Path.GetDirectoryName(exe), work,
                            StringComparison.OrdinalIgnoreCase)) return true;
                    }
                    catch (InvalidOperationException) { /* An exited process is not running. */ }
                    catch (Win32Exception) { return true; /* Cannot rule out a conflicting run. */ }
                }
            }
        }
        return false;
    }

    public ProcessStartInfo PrepareLaunch()
    {
        var status = Inspect();
        if (status.Version is null) throw new InvalidOperationException(status.Detail);
        if (AlreadyRunning()) throw new InvalidOperationException("A native game is already running. Close it first.");
        CreateRegularDirectory(Profile);
        CreateRegularDirectory(EmptyMods);
        if (Directory.EnumerateFileSystemEntries(EmptyMods).Any())
            throw new InvalidOperationException("The isolated stock mods folder is not empty. Nothing was launched.");
        var start = BuildStartInfo();
        return start;
    }

    /// <summary>v0.6.2: the game starts without its F1 page (SSBU_MENU=0): every PC setting is in the launcher. This start
    /// keeps the page, for button remapping (Settings > Controls, one start only).</summary>
    public static void AllowInGameMenu(ProcessStartInfo start)
    {
        for (int i = 0; i < start.ArgumentList.Count; i++)
            if (start.ArgumentList[i] == "SSBU_MENU=0") start.ArgumentList[i] = "SSBU_MENU=1";
        if (start.Environment.ContainsKey("SSBU_MENU")) start.Environment["SSBU_MENU"] = "1";
    }

    public ProcessStartInfo BuildStartInfo(string? mods = null, string? profile = null)
    {
        var start = new ProcessStartInfo(Interpreter)
        {
            WorkingDirectory = Upstream,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        bool openGl = false;                           // Settings > Graphics > Renderer: OpenGL only when chosen there (OpenGL crashes in some AMD drivers)
        try { openGl = new GameSettings(GraphicsIni).WantsOpenGl(); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException) { }
        foreach (var arg in new[] { Script, "--direct", "--build", Build, "--userdata", profile ?? Profile,
                     "--seconds", "0", "--env", openGl ? "SSBU_RENDERER=gl" : "SSBU_RENDERER=vk", "--env", "SSBU_PREPARE=0", "--env", "SSBU_SHOW=1", "--env", "SSBU_MENU=0" })
            start.ArgumentList.Add(arg);
        foreach (var key in start.Environment.Keys.Where(key => key.StartsWith("TOMO_", StringComparison.OrdinalIgnoreCase)
                 || key.StartsWith("PYTHON", StringComparison.OrdinalIgnoreCase)).ToArray())
            start.Environment.Remove(key);
        NativeBridgeGate.RemoveInherited(start.Environment);
        // If unset, upstream loads build/mods. Force a clean, confined directory.
        start.Environment["TOMO_MODS"] = mods ?? EmptyMods;
        start.Environment["PYTHONUNBUFFERED"] = "1";
        start.Environment["PYTHONDONTWRITEBYTECODE"] = "1";
        return start;
    }

    private static void CreateRegularDirectory(string path)
    {
        if (Directory.Exists(path) && (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new InvalidOperationException("The isolated play folder is redirected; nothing was launched.");
        Directory.CreateDirectory(path);
    }
}
