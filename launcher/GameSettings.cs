using System.IO;
using System.Text;

namespace LTDLauncher;

/// <summary>One choice of a setting: the value written to graphics.ini and the words shown for it.</summary>
public sealed record SettingChoice(string Value, string Label);

/// <summary>
/// A PC setting of the native build, as the game's own F1 "PC Settings" page and graphics.ini define it
/// (native-test/upstream/runtime/menu.cpp, gfx_options.c). Kind: "choice" (a list), "toggle" (on/off), "slider" (0-100),
/// "size" (width and height together), "text".
/// </summary>
public sealed record SettingDef(string Key, string Section, string Label, string Hint, string Kind, string Default,
    IReadOnlyList<SettingChoice> Choices, bool Live = false);

/// <summary>
/// The game's config\graphics.ini, read and written in place: comments and unknown lines stay as they are, a known key's
/// line gets the new value, a missing key is appended. Written whole through a temporary file, so the game never reads half.
/// </summary>
public sealed class GameSettings
{
    public string Path { get; }
    private readonly List<string> lines = [];
    private readonly Dictionary<string, int> index = new(StringComparer.OrdinalIgnoreCase);

    public GameSettings(string path)
    {
        Path = path;
        Load();
    }

    public bool Exists => File.Exists(Path);

    public void Load()
    {
        lines.Clear();
        index.Clear();
        if (!File.Exists(Path)) return;
        var info = new FileInfo(Path);
        if (info.Length > 1_000_000) throw new InvalidOperationException("graphics.ini is unexpectedly large.");
        foreach (var raw in File.ReadAllLines(Path))
        {
            var key = KeyOf(raw);
            if (key is not null && !index.ContainsKey(key)) index[key] = lines.Count;
            lines.Add(raw);
        }
    }

    private static string? KeyOf(string line)
    {
        var t = line.TrimStart();
        if (t.Length == 0 || t[0] == ';' || t[0] == '#' || t[0] == '[') return null;
        int eq = t.IndexOf('=');
        if (eq <= 0) return null;
        return t[..eq].Trim();
    }

    /// <summary>The value in the file, or null when the key is absent (the game then uses its default).</summary>
    public string? Get(string key)
    {
        if (!index.TryGetValue(key, out int i)) return null;
        var line = lines[i];
        int eq = line.IndexOf('=');
        var value = line[(eq + 1)..];
        int comment = value.IndexOf(';');                  // (gfx_options.c reads to the end of the line; no inline comments are written)
        if (comment >= 0) value = value[..comment];
        return value.Trim();
    }

    public string GetOr(SettingDef def) => Get(def.Key) ?? def.Default;

    public void Set(string key, string value) => SetMany(new[] { (key, value) });

    public void SetMany(IEnumerable<(string Key, string Value)> pairs)
    {
        foreach (var (key, value) in pairs)
        {
            if (key.Any(c => c is '=' or '\r' or '\n') || value.Any(c => c is '\r' or '\n'))
                throw new ArgumentException("A setting cannot contain line breaks or '='.");
            var text = $"{key} = {value}";
            if (index.TryGetValue(key, out int i)) lines[i] = text;
            else { index[key] = lines.Count; lines.Add(text); }
        }
        Write();
    }

    private void Write()
    {
        var dir = System.IO.Path.GetDirectoryName(Path)!;
        Directory.CreateDirectory(dir);
        var temp = Path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            var body = lines.Count == 0 ? "" : string.Join("\r\n", lines) + "\r\n";
            if (!File.Exists(Path) && lines.Count > 0 && !lines[0].StartsWith(';'))
                body = "; graphics.ini: written by LTDLauncher for the native build (the game reads it at start).\r\n" + body;
            File.WriteAllText(temp, body, new UTF8Encoding(false));
            File.Move(temp, Path, overwrite: true);
        }
        finally
        {
            if (File.Exists(temp)) File.Delete(temp);
        }
    }

    // ---------------------------------------------------------------- the settings, grouped as the launcher shows them
    public const string Display = "Display";
    public const string Graphics = "Graphics";
    public const string Performance = "Performance and shaders";
    public const string Sound = "Sound and language";
    public const string Gameplay = "Gameplay";

    private static SettingChoice[] C(params string[] pairs)
    {
        var list = new SettingChoice[pairs.Length / 2];
        for (int i = 0; i < list.Length; i++) list[i] = new(pairs[2 * i], pairs[2 * i + 1]);
        return list;
    }
    private static readonly SettingChoice[] OnOff = C("on", "On", "off", "Off");

    public static readonly IReadOnlyList<(int W, int H)> WindowSizes = [(1280, 720), (1600, 900), (1920, 1080), (2560, 1440), (3840, 2160)];

    public static readonly IReadOnlyList<SettingDef> All =
    [
        new("window", Display, "Screen", "Window, a borderless window over the monitor, or full screen. F11 switches in the game.", "choice", "windowed",
            C("windowed", "Window", "borderless", "Borderless", "fullscreen", "Full screen")),
        new("size", Display, "Window size", "The window's client size. The picture keeps its 16:9 shape.", "size", "1280x720",
            WindowSizes.Select(s => new SettingChoice($"{s.W}x{s.H}", $"{s.W} x {s.H}")).ToArray()),
        new("resolution_scale", Display, "Resolution", "How sharp the game draws. Lower is much lighter on a weak or integrated GPU.", "choice", "1.0",
            C("0.5", "540p (fastest)", "0.6667", "720p", "1.0", "1080p (default)", "1.5", "1620p", "2.0", "4K")),
        new("widescreen", Display, "Widescreen", "Fit an ultrawide monitor: more of the 3D picture at the sides, menus stay 16:9.", "choice", "off",
            C("off", "Off (16:9)", "auto", "Fit the screen")),
        new("frame_rate", Display, "Frame rate", "60 always, automatic (60, or 30 while a scene is too heavy), or 30 as on the Switch.", "choice", "60",
            C("60", "60 fps", "auto", "Automatic (60 or 30)", "30", "30 fps")),
        new("show_fps", Display, "Show FPS", "Frames per second: in a corner of the game, or in the window's title.", "choice", "game",
            C("game", "On the game", "title", "In the title bar", "off", "Off")),
        new("vsync", Display, "Vsync", "How finished frames reach the monitor.", "choice", "auto",
            C("auto", "Automatic", "display", "Follow the monitor", "clock", "Steady clock", "on", "On", "off", "Off (may tear)", "mailbox", "Mailbox")),
        new("console_mode", Display, "Console mode", "What the game is told about docked or handheld. Leave it at docked.", "choice", "docked",
            C("docked", "Docked", "handheld", "Handheld")),

        new("profile", Graphics, "Quality profile", "Low sets 540p and a steady clock for weak or integrated GPUs (overrides those three settings).", "choice", "custom",
            C("custom", "Custom", "low", "Low (weak GPU)")),
        new("renderer", Graphics, "Renderer", "Automatic: Vulkan. If your NVIDIA card cannot run the game with it, the launcher changes this to OpenGL.", "choice", "auto",
            C("auto", "Automatic", "always_vulkan", "Vulkan", "opengl", "OpenGL (NVIDIA cards)")),
        new("gpu", Graphics, "Graphics card", "auto, a number from the game log, or part of the name (Intel, RTX...).", "text", "auto", []),
        new("anisotropic_filtering", Graphics, "Texture filtering", "Sharper textures at flat angles. 'Game' keeps the game's own values.", "choice", "game",
            C("game", "Game", "2", "2x", "4", "4x", "8", "8x", "16", "16x")),
        new("frame_time_overlay", Graphics, "Frame time graph", "A small graph over the game with the time of every frame. For finding stutters.", "toggle", "off", OnOff),
        new("stats_overlay", Graphics, "Stats box", "A small box with frames per second and frame time over the game (F2).", "toggle", "off", OnOff, Live: true),

        new("shader_wait", Performance, "Shader wait", "Hold: a frame waits for a new shader (correct picture). Skip: the object appears a moment later.", "choice", "hold",
            C("hold", "Hold (correct picture)", "skip", "Skip (no late frames)")),
        new("shader_prepare", Performance, "Shader preparation", "First run: build every shader once before the title (several minutes, once).", "choice", "first_run",
            C("first_run", "On the first start", "background", "In the background", "off", "Off")),
        new("shader_load", Performance, "Shader loading", "Start: load all prepared shaders at start (more memory, no loading-screen work).", "choice", "start",
            C("start", "At start", "loading", "At loading screens")),
        new("latency", Performance, "Input latency", "Low and lowest read the controller later in each frame. Lowest may judder.", "choice", "normal",
            C("normal", "Normal", "low", "Low", "lowest", "Lowest")),
        new("runahead", Performance, "Run-ahead", "One frame less input delay in fights at the cost of CPU. Leave off on a weak PC.", "toggle", "off", OnOff),
        new("present_api", Performance, "Present (OpenGL only)", "How OpenGL frames reach the screen.", "choice", "auto",
            C("auto", "Automatic", "dxgi", "DXGI", "opengl", "OpenGL")),

        new("volume", Sound, "Volume", "The game's sound volume. Music and effects apart: the game's own Options > Sound.", "slider", "100", [], Live: true),
        new("language", Sound, "Language", "Automatic follows the Windows display language.", "choice", "auto",
            C("auto", "Automatic (Windows language)", "ja", "Japanese", "en-US", "English (US)", "en-GB", "English (UK)", "fr", "French",
              "fr-CA", "French (Canada)", "de", "German", "it", "Italian", "es", "Spanish (Spain)", "es-419", "Spanish (Latin America)",
              "zh-Hans", "Chinese (simplified)", "zh-Hant", "Chinese (traditional)", "ko", "Korean", "nl", "Dutch")),

        new("mouse", Gameplay, "Mouse controls", "The mouse moves the game's hand: left click A, right click B, the wheel ZL / ZR.", "toggle", "on", OnOff, Live: true),
        new("fast_menus", Gameplay, "Faster menus and loading", "Loading screens, wipes and menus at twice the speed (not while a Mii speaks).", "toggle", "off", OnOff, Live: true),
        new("fast_forward", Gameplay, "Fast-forward speed", "Tab, or both stick buttons together.", "choice", "2",
            C("2", "2x", "3", "3x", "4", "4x"), Live: true),
        // (the launcher's own key: the game starts with LTD_FF_TOGGLE, FixesHost.cs)
        new("fast_forward_button", Gameplay, "Fast-forward button", "Hold it down, or press it once to stay fast until you press it again.", "choice", "hold",
            C("hold", "Hold", "toggle", "Press on / off")),
        // (the launcher's own key, too: DiscordStatus.cs)
        new("discord_status", Gameplay, "Discord status", "Friends see that you play, on which island and how many mods are on.", "choice", "name",
            C("name", "With the island's name", "plain", "Without the name", "off", "Off")),
    ];

    public static IEnumerable<string> Sections => [Display, Graphics, Performance, Sound, Gameplay];

    /// <summary>The window size as the "size" pseudo-setting: "WxH" of width and height.</summary>
    public string GetSize()
    {
        var w = Get("width") ?? "1280";
        var h = Get("height") ?? "720";
        return $"{w.Trim()}x{h.Trim()}";
    }

    public void SetSize(string value)
    {
        var parts = value.Split('x');
        if (parts.Length != 2 || !int.TryParse(parts[0], out int w) || !int.TryParse(parts[1], out int h)
            || w < 320 || w > 16384 || h < 180 || h > 16384)
            throw new ArgumentException("Not a window size.");
        SetMany(new[] { ("width", w.ToString()), ("height", h.ToString()) });
    }

    /// <summary>The renderer the launcher should ask for: Vulkan unless the file says OpenGL.</summary>
    public bool WantsOpenGl() => string.Equals(Get("renderer"), "opengl", StringComparison.OrdinalIgnoreCase)
                                 || string.Equals(Get("renderer"), "gl", StringComparison.OrdinalIgnoreCase);
}
