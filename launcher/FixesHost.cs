using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text.Json;

namespace LTDLauncher;

/// <summary>
/// The experimental AMD fixes (opt-in, off by default): the same native build started through a host exe built from the
/// pinned source with the project's renderer fixes (native-test/renderer-fix-amd-noopt/runtime/ltd_render_fixes.exe, made by
/// build-host-fixes.cmd WITHOUT the QA replay tail). It is placed beside the stock exe in build\work as tomodachi_fixes.exe,
/// so it reads the same config (graphics.ini, controllers.ini), shader cache and save as a stock start; the stock exe is
/// never touched. The fixes act only with their switches, which only this launch sets:
///   LTD_VK_PIPE_RESCUE=1  a pipeline the AMD driver never finishes compiling no longer freezes the game (the draws that
///                         use it are left out; the driver's list in the shader cache skips it on later starts)
///   LTD_VK_BC3_SUBST=1    the Mii portrait encoder that never compiles is replaced (portraits are no longer empty)
/// </summary>
public sealed class FixesHost(NativeProject project)
{
    public const string ExeName = "tomodachi_fixes.exe";
    public string Source => Path.Combine(project.Root, "renderer-fix-amd-noopt", "runtime", "ltd_render_fixes.exe");
    public string Deployed => Path.Combine(project.Work, ExeName);
    public string Logs => Path.Combine(project.Build, "logs");

    public bool Available => File.Exists(Source) && new FileInfo(Source).Length > 1_000_000;

    /// <summary>Copies the fixed host beside the stock exe when it is missing or different. Never touches the stock exe.</summary>
    public void Deploy()
    {
        if (!Available) throw new InvalidOperationException("The fixed host is not built (build-host-fixes.cmd).");
        DeployIcon();
        if (File.Exists(Deployed) && Hash(Deployed).SequenceEqual(Hash(Source))) return;
        var temp = Deployed + ".tmp";
        File.Copy(Source, temp, overwrite: true);
        File.Move(temp, Deployed, overwrite: true);
    }

    /// <summary>The game window's icon: the renderer looks for a file of this name beside its program.</summary>
    private void DeployIcon()
    {
        try
        {
            using var own = typeof(FixesHost).Assembly.GetManifestResourceStream("ltdlauncher.ico");
            var file = Path.Combine(project.Work, "opensmash.ico");
            if (own is null || (File.Exists(file) && new FileInfo(file).Length == own.Length)) return;
            using var to = File.Create(file);
            own.CopyTo(to);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }      // only a picture: the game starts without it
    }

    private static byte[] Hash(string path)
    {
        using var s = File.OpenRead(path);
        return SHA256.HashData(s);
    }

    /// <summary>The direct start of the fixed host, with the environment scripts/run.py gives a stock start, and its log path.</summary>
    public (ProcessStartInfo Start, string Log) BuildStartInfo(string? mods = null, string? profile = null)
    {
        var statePath = Path.Combine(project.Build, "state.json");
        using var state = JsonDocument.Parse(File.ReadAllText(statePath));
        var root = state.RootElement;
        var version = root.TryGetProperty("game_version", out var v) && v.ValueKind == JsonValueKind.String ? v.GetString()! : "1.0.0";
        var romfs = root.TryGetProperty("dump", out var dump) && dump.ValueKind == JsonValueKind.Object
                    && dump.TryGetProperty("romfs", out var r) && r.ValueKind == JsonValueKind.String ? r.GetString()! : "";
        if (!Directory.Exists(romfs)) romfs = Path.Combine(project.Build, "dump", "romfs");      // (as run.py: the folder was moved)
        var elf = Path.Combine(project.Build, "binaries", version, "main.elf");
        Directory.CreateDirectory(Logs);
        var log = Path.Combine(Logs, $"game_{DateTime.Now:yyyyMMdd_HHmmss}_fixes.log");
        var shell = Environment.GetEnvironmentVariable("ComSpec") ?? @"C:\Windows\System32\cmd.exe";
        // cmd.exe redirects the game's output into its log, as run.py does (the launcher does not read it while it runs).
        foreach (var p in new[] { Deployed, elf, log })
            if (p.Contains('"') || p.Contains('%') || p.Contains('^') || p.Contains('&')) throw new InvalidOperationException("A game path holds a character cmd.exe would interpret.");
        var start = new ProcessStartInfo(shell)
        {
            WorkingDirectory = project.Work,
            UseShellExecute = false,
            CreateNoWindow = true,
            // (cmd.exe's own quoting: /s strips the outer pair; ArgumentList would escape the inner quotes as \" for the C runtime)
            Arguments = $"/d /s /c \"\"{Deployed}\" \"{elf}\" 0 > \"{log}\" 2>&1\""
        };
        foreach (var key in start.Environment.Keys.Where(k => k.StartsWith("TOMO_", StringComparison.OrdinalIgnoreCase)
                 || k.StartsWith("SSBU_", StringComparison.OrdinalIgnoreCase) || k.StartsWith("RECOMP_", StringComparison.OrdinalIgnoreCase)
                 || k.StartsWith("LTD_", StringComparison.OrdinalIgnoreCase)).ToArray())
            start.Environment.Remove(key);
        NativeBridgeGate.RemoveInherited(start.Environment);
        start.Environment["SSBU_ROMFS"] = romfs;
        start.Environment["SSBU_USERDATA"] = Path.GetFullPath(profile ?? project.Profile);
        start.Environment["SSBU_OS_CONSOLE_CORES"] = "1";
        start.Environment["SSBU_KEYBOARD_PLAYER"] = "1";
        var fonts = Path.Combine(project.Build, "sysdata", "fonts");
        if (Directory.Exists(fonts)) start.Environment["SSBU_FONTS"] = fonts;
        start.Environment["SSBU_RENDERER"] = "vk";              // the fixes are Vulkan fixes
        start.Environment["SSBU_PREPARE"] = "0";
        start.Environment["SSBU_SHOW"] = "1";
        start.Environment["SSBU_MENU"] = "0";      // v0.6.2: no F1 page or its start-up card; the launcher holds the PC settings
        start.Environment["TOMO_MODS"] = mods ?? project.EmptyMods;
        start.Environment["LTD_VK_PIPE_RESCUE"] = "1";
        start.Environment["LTD_VK_BC3_SUBST"] = "1";
        // v0.8: past 75 % of an integrated GPU's device-local heap, new memory blocks go to system memory (a 69-Mii island took
        // 2.9 GB of the Vega 8's 2.75 GB and the driver failed with VK_ERROR_OUT_OF_DEVICE_MEMORY, 19 Dec 2026)
        start.Environment["LTD_VK_MEM_SPILL"] = "1";
        if (FastGameCode(project) is { } fast) start.Environment["LTD_GAME_DLL"] = fast;
        // v0.12, on unless local-data\xfer-sync.txt = "off": copies into one texture wait for the ones before it
        // (sync validation found a new texture's clear racing its upload, and mip levels built from unfinished ones)
        if (!LocalSwitch(project, "xfer-sync.txt", "off")) start.Environment["LTD_VK_XFER_SYNC"] = "1";
        // v0.12, on unless local-data\keep-textures.txt = "off": a texture the game freed but still draws with keeps its
        // picture, as the OpenGL renderer does (the shops' walls went black for a frame)
        if (!LocalSwitch(project, "keep-textures.txt", "off")) start.Environment["LTD_VK_KEEPDEAD"] = "1";
        // v0.2.1, Settings > Fast-forward button: one press of Tab (or both stick buttons) keeps it on until the next press
        try { if (string.Equals(new GameSettings(project.GraphicsIni).Get("fast_forward_button"), "toggle", StringComparison.OrdinalIgnoreCase)) start.Environment["LTD_FF_TOGGLE"] = "1"; }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException) { }      // (then it is held, as before)
        Directory.CreateDirectory(start.Environment["SSBU_USERDATA"]!);
        return (start, log);
    }

    /// <summary>v0.11, opt-in on this PC (launcher\local-data\fast-game-code.txt = "on"): the game library rebuilt with its
    /// audio code fully optimised (about 25 % less CPU, measured 19 Dec 2026). Used only while it is newer than the normal
    /// library, so a later rebuild of the game never runs with an old copy.</summary>
    /// <summary>A switch of this PC: true when launcher\local-data\&lt;file&gt; holds the value. False when missing or unreadable.</summary>
    public static bool LocalSwitch(NativeProject project, string file, string value = "on")
    {
        try
        {
            var flag = Path.Combine(project.ProjectRoot, "launcher", "local-data", file);
            return File.Exists(flag) && File.ReadAllText(flag).Trim().Equals(value, StringComparison.OrdinalIgnoreCase);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return false; }
    }

    public const string FastLibrary = "tomodachi_game_tuned.dll";
    public static string? FastGameCode(NativeProject project)
    {
        try
        {
            var flag = Path.Combine(project.ProjectRoot, "launcher", "local-data", "fast-game-code.txt");
            if (!File.Exists(flag) || !File.ReadAllText(flag).Trim().Equals("on", StringComparison.OrdinalIgnoreCase)) return null;
            var fast = new FileInfo(Path.Combine(project.Work, FastLibrary));
            var normal = new FileInfo(Path.Combine(project.Work, "tomodachi_game.dll"));
            return fast.Exists && normal.Exists && fast.LastWriteTimeUtc > normal.LastWriteTimeUtc ? FastLibrary : null;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return null; }
    }
}
