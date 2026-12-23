using System.IO;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Windows;
using System.Windows.Media;

namespace LTDLauncher;

/// <summary>v0.2: how the launcher looks (Settings > Look). Kept in %LOCALAPPDATA%\LTDLauncher\look.json, written at every change;
/// "Save look..." writes the same thing to a .ltdllook file to share. The defaults are the game's own menu: its yellow, its
/// pattern tilted 10 degrees, sliding up and left one whole tile in 1000 frames (Layout/Common_FadeWipe_00, animation Loop).</summary>
public sealed record LookSettings
{
    public string Theme { get; init; } = "Island yellow";
    public string Backdrop { get; init; } = "#FFC300";          // behind everything
    public string Backdrop2 { get; init; } = "#FF8A3D";         // the second colour of "Two colours"
    public string Pattern { get; init; } = "#FFB300";           // auto: a shade of the background
    public string Buttons { get; init; } = "#FFD94D";
    public string Panels { get; init; } = "#FFF3CE";
    public string Text { get; init; } = "auto";                 // auto: dark or light, whichever reads best on the panels
    public string Fill { get; init; } = "colour";               // colour, two, picture
    public string? Picture { get; init; }
    public int PictureDim { get; init; }                        // 0..80 percent of the background colour over the picture
    public bool ShowPattern { get; init; } = true;
    public bool Animate { get; init; } = true;
    public string Direction { get; init; } = "up-left";
    public int Speed { get; init; } = 100;                      // percent of the game's
    public int PatternSize { get; init; } = 100;
    public int PatternStrength { get; init; } = 100;
    public int Tilt { get; init; } = 10;
    public string Font { get; init; } = "game";                 // game, launcher, or a font of this PC
    public int TextSize { get; init; } = 100;
    public bool GamePointer { get; init; } = true;
    public bool Logo { get; init; } = true;

    public static readonly string[] Fills = ["colour", "two", "picture"];
    public static readonly (string Key, string Label, int X, int Y)[] Directions =
    [
        ("up-left", "Up and left (the game's)", -1, -1), ("up", "Up", 0, -1), ("up-right", "Up and right", 1, -1), ("right", "Right", 1, 0),
        ("down-right", "Down and right", 1, 1), ("down", "Down", 0, 1), ("down-left", "Down and left", -1, 1), ("left", "Left", -1, 0)
    ];

    public static readonly LookSettings[] Themes =
    [
        new(),
        new() { Theme = "Night", Backdrop = "#1D2233", Pattern = "#2A3149", Buttons = "#F2B84B", Panels = "#2B3042" },
        new() { Theme = "Charcoal", Backdrop = "#1B1B1B", Pattern = "#2B2B2B", Buttons = "#BDBDBD", Panels = "#2A2A2A" },
        new() { Theme = "Snow", Backdrop = "#E9ECEF", Pattern = "#D9DEE3", Buttons = "#C9D3DD", Panels = "#FAFBFC" },
        new() { Theme = "Ocean", Backdrop = "#2FA8E0", Pattern = "#2498D0", Buttons = "#7FD6F7", Panels = "#E6F6FD" },
        new() { Theme = "Mint", Backdrop = "#4CC9A0", Pattern = "#3FBA91", Buttons = "#9BE8C9", Panels = "#E9FAF3" },
        new() { Theme = "Sakura", Backdrop = "#FFA9C6", Pattern = "#FF98BA", Buttons = "#FFC4D8", Panels = "#FFF0F5" },
        new() { Theme = "Grape", Backdrop = "#8C6BD8", Pattern = "#7E5CCB", Buttons = "#C9B4F7", Panels = "#F3EDFF" },
        new() { Theme = "Tomato", Backdrop = "#EE5A47", Pattern = "#E04B38", Buttons = "#FFB25C", Panels = "#FFF1E6" },
        new() { Theme = "Sunset", Fill = "two", Backdrop = "#FFB347", Backdrop2 = "#E2568F", Pattern = "#FFC871", Buttons = "#FFCB6B", Panels = "#FFF2E5" }
    ];

    // ---- the file

    public static string FilePath => Path.Combine(Path.GetDirectoryName(LauncherCore.ProfilePath)!, "look.json");
    static readonly JsonSerializerOptions Json = new() { WriteIndented = true, DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull };

    /// <summary>The look in a file with every value put into its range; the default look when there is none or it cannot be read.</summary>
    public static LookSettings Read(string path)
    {
        try { return new FileInfo(path) is { Exists: true, Length: < 100_000 } ? Parse(File.ReadAllText(path)) : new(); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException) { return new(); }
    }

    public static LookSettings Parse(string json) => (JsonSerializer.Deserialize<LookSettings>(json, Json) ?? new()).Checked();

    public void Write(string path)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try { File.WriteAllText(temp, JsonSerializer.Serialize(this, Json)); File.Move(temp, path, overwrite: true); }
        finally { if (File.Exists(temp)) File.Delete(temp); }
    }

    public LookSettings Checked()
    {
        var d = new LookSettings();
        static string Colour(string? c, string or) => TryColour(c, out var x) ? Hex(x) : or;
        return this with
        {
            Theme = string.IsNullOrWhiteSpace(Theme) ? "My own" : Theme.Length > 40 ? Theme[..40] : Theme,
            Backdrop = Colour(Backdrop, d.Backdrop), Backdrop2 = Colour(Backdrop2, d.Backdrop2), Pattern = Colour(Pattern, "auto"),
            Buttons = Colour(Buttons, d.Buttons), Panels = Colour(Panels, d.Panels), Text = Colour(Text, "auto"),
            Fill = Fills.Contains(Fill) ? Fill : d.Fill, PictureDim = Math.Clamp(PictureDim, 0, 80),
            Direction = Directions.Any(x => x.Key == Direction) ? Direction : d.Direction,
            Speed = Math.Clamp(Speed, 10, 500), PatternSize = Math.Clamp(PatternSize, 40, 300), PatternStrength = Math.Clamp(PatternStrength, 5, 100),
            Tilt = Math.Clamp(Tilt, -180, 180), TextSize = Math.Clamp(TextSize, 80, 140),
            Font = string.IsNullOrWhiteSpace(Font) || Font.Length > 100 ? d.Font : Font
        };
    }

    // ---- colours

    public static bool TryColour(string? text, out Color colour)
    {
        colour = default;
        var t = text?.Trim().TrimStart('#') ?? "";
        if (t.Length == 3) t = string.Concat(t.Select(c => new string(c, 2)));
        if (t.Length != 6 || !uint.TryParse(t, System.Globalization.NumberStyles.AllowHexSpecifier, null, out var v)) return false;
        colour = Color.FromRgb((byte)(v >> 16), (byte)(v >> 8), (byte)v);
        return true;
    }

    /// <summary>A whole look out of one colour: the background takes it, everything else follows.</summary>
    public LookSettings FromColour(Color c)
    {
        var (h, s, l) = LookTheme.Hsl(c);
        bool dark = LookTheme.Luminance(c) < 0.12;
        double b = dark ? 0.68 : 0.76;                         // blue and violet need to be lighter for the same dark writing
        while (b < 0.92 && LookTheme.Contrast(LookTheme.FromHsl(h, Math.Min(s, 0.85), b), LookTheme.DarkInk) < 6.5) b += 0.02;
        return this with
        {
            Theme = "My own", Fill = "colour", Backdrop = Hex(c), Pattern = "auto", Text = "auto",
            Buttons = Hex(LookTheme.FromHsl(h, Math.Min(s, 0.85), b)),
            Panels = Hex(dark ? LookTheme.FromHsl(h, s * 0.6, Math.Min(l + 0.07, 0.24)) : LookTheme.FromHsl(h, Math.Min(s, 0.8), 0.94))
        };
    }

    public Color PatternColour()
    {
        if (Pattern != "auto") return Of(Pattern);
        var (h, s, l) = LookTheme.Hsl(Of(Backdrop));
        return LookTheme.FromHsl(h, s, l < 0.3 ? l + 0.06 : l - 0.05);
    }

    public static string Hex(Color c) => $"#{c.R:X2}{c.G:X2}{c.B:X2}";
    public static Color Of(string hex) => TryColour(hex, out var c) ? c : Colors.Magenta;
}

/// <summary>Turns a look into the brushes the whole launcher uses (App.xaml, by DynamicResource). Each of them was drawn for the
/// game's yellow; with another colour it keeps its distance in hue, strength and lightness from the colour it belongs to.</summary>
public static class LookTheme
{
    static readonly (string Key, string Drawn, string Base)[] Brushes =
    [
        ("Paper", "#FFFFF3CE", "panels"), ("Cream", "#FFFFFBEB", "panels"), ("Card", "#FFFFFAE7", "panels"), ("CardSoft", "#EFFFF4C6", "panels"),
        ("CardNote", "#EFFFF8DD", "panels"), ("Bar", "#DFFFF1BA", "panels"), ("Badge", "#D9FFF2C0", "panels"), ("LogoGlow", "#CFFFEB93", "panels"),
        ("ScrollTrack", "#FFFFE6A3", "panels"),
        ("Gold", "#FFFFD94D", "buttons"), ("GoldSoft", "#FFFFDF65", "buttons"), ("GoldNote", "#FFFFDF72", "buttons"), ("Picked", "#FFFFF0AC", "buttons"),
        ("Edge", "#FFD6A448", "buttons"), ("EdgeStrong", "#FFD58D13", "buttons"), ("ButtonSide", "#FFD48B29", "buttons"), ("ButtonEdge", "#FFD49B3F", "buttons"),
        ("FieldEdge", "#FFC98A2A", "buttons"), ("Rim", "#FF9A4B02", "buttons"), ("PickedEdge", "#FFCF6C00", "buttons"), ("ScrollThumb", "#FFE9972A", "buttons"),
        ("ScrollEdge", "#FFA95B07", "buttons"), ("ChipEdge", "#FFA86912", "buttons"), ("Shade", "#85774715", "buttons")
    ];
    public static readonly Color DarkInk = Color.FromRgb(0x08, 0x28, 0x40), LightInk = Color.FromRgb(0xFB, 0xFA, 0xF6);
    static readonly LookSettings Drawn = new();

    public static Color Get(LookSettings s, string key)
    {
        if (key is "Picked" or "GoldNote" && (s.Buttons != Drawn.Buttons || s.Panels != Drawn.Panels))
            return Mix(Get(s, "Card"), Get(s, "Gold"), 0.3);      // these carry the panels' text: a tint of the panel, light or dark like it
        var (_, drawn, from) = Brushes.First(b => b.Key == key);
        var (was, now) = from == "panels" ? (Drawn.Panels, s.Panels) : (Drawn.Buttons, s.Buttons);
        var c = (Color)ColorConverter.ConvertFromString(drawn);
        return was == now ? c : Carry(c, LookSettings.Of(was), LookSettings.Of(now));
    }

    public static Color Ink(LookSettings s) => s.Text == "auto" ? Best(LookSettings.Of(s.Panels)) : LookSettings.Of(s.Text);

    public static void Apply(LookSettings s, ResourceDictionary into)
    {
        void Set(string key, Color c) { var b = new SolidColorBrush(c); b.Freeze(); into[key] = b; }
        foreach (var (key, _, _) in Brushes) Set(key, Get(s, key));
        var panels = LookSettings.Of(s.Panels);
        var ink = Ink(s);
        bool drawnText = s.Text == "auto" && s.Panels == Drawn.Panels;
        Set("Ink", ink);
        Set("Muted", drawnText ? Color.FromRgb(0x51, 0x48, 0x2F) : Mix(ink, panels, 0.25));
        Set("GoldInk", Best(Get(s, "Gold")));
        var behind = s.Fill == "two" ? Mix(LookSettings.Of(s.Backdrop), LookSettings.Of(s.Backdrop2), 0.35) : LookSettings.Of(s.Backdrop);
        Set("BackInk", Best(behind));
        Set("Problem", Luminance(panels) < 0.25 ? Color.FromRgb(0xFF, 0xA0, 0x85) : Color.FromRgb(0xB0, 0x3A, 0x1E));
        if (into["PuffWave"] is DrawingBrush wave)
        {
            var copy = wave.Clone();
            ((GeometryDrawing)copy.Drawing).Brush = new SolidColorBrush(s.Buttons == Drawn.Buttons ? Color.FromArgb(0x69, 0xFF, 0xF5, 0xAE) : Color.FromArgb(0x4C, 0xFF, 0xFF, 0xFF));
            copy.Freeze();
            into["PuffWave"] = copy;
        }
        if (into["PaperMarks"] is DrawingBrush marks)
        {
            var copy = marks.Clone();
            var edge = Get(s, "Edge");
            ((GeometryDrawing)copy.Drawing).Pen.Brush = new SolidColorBrush(s.Buttons == Drawn.Buttons ? Color.FromArgb(0x75, 0xED, 0xC2, 0x62) : Color.FromArgb(0x75, edge.R, edge.G, edge.B));
            copy.Freeze();
            into["PaperMarks"] = copy;
        }
    }

    /// <summary>A window of the launcher's own (dialogs): the same paper, ink, font and pointer as the main window.</summary>
    public static void Dress(Window w)
    {
        w.SetResourceReference(System.Windows.Controls.Control.BackgroundProperty, "Cream");
        w.SetResourceReference(System.Windows.Controls.Control.ForegroundProperty, "Ink");
        w.SetResourceReference(System.Windows.Controls.Control.FontFamilyProperty, "MenuFont");
        w.SetResourceReference(FrameworkElement.CursorProperty, "PointerCursor");
    }

    // ---- colour arithmetic

    public static Color Mix(Color a, Color b, double t) => Color.FromRgb((byte)(a.R + (b.R - a.R) * t), (byte)(a.G + (b.G - a.G) * t), (byte)(a.B + (b.B - a.B) * t));

    public static double Luminance(Color c)
    {
        static double L(byte v) { var x = v / 255.0; return x <= 0.03928 ? x / 12.92 : Math.Pow((x + 0.055) / 1.055, 2.4); }
        return 0.2126 * L(c.R) + 0.7152 * L(c.G) + 0.0722 * L(c.B);
    }

    public static double Contrast(Color a, Color b)
    {
        double x = Luminance(a), y = Luminance(b);
        return (Math.Max(x, y) + 0.05) / (Math.Min(x, y) + 0.05);
    }

    public static Color Best(Color on) => Contrast(DarkInk, on) >= Contrast(LightInk, on) ? DarkInk : LightInk;

    static Color Carry(Color c, Color was, Color now)
    {
        var (h, s, l) = Hsl(c); var (h0, s0, l0) = Hsl(was); var (h1, s1, l1) = Hsl(now);
        double diff = l - l0, light = l1 + diff;
        if (diff < 0 && light < 0.12) light = l1 - diff * 0.7;       // an edge darker than a dark colour would vanish: lighter instead
        var rgb = FromHsl((h1 + h - h0 + 720) % 360, s0 <= 0 ? s1 : Math.Clamp(s1 * s / s0, 0, 1), Math.Clamp(light, 0, 1));
        return Color.FromArgb(c.A, rgb.R, rgb.G, rgb.B);
    }

    public static (double H, double S, double L) Hsl(Color c)
    {
        double r = c.R / 255.0, g = c.G / 255.0, b = c.B / 255.0, max = Math.Max(r, Math.Max(g, b)), min = Math.Min(r, Math.Min(g, b)), d = max - min, l = (max + min) / 2;
        if (d == 0) return (0, 0, l);
        double h = max == r ? (g - b) / d % 6 : max == g ? (b - r) / d + 2 : (r - g) / d + 4;
        return ((h * 60 + 360) % 360, d / (1 - Math.Abs(2 * l - 1)), l);
    }

    public static Color FromHsl(double h, double s, double l)
    {
        double c = (1 - Math.Abs(2 * l - 1)) * s, x = c * (1 - Math.Abs(h / 60 % 2 - 1)), m = l - c / 2;
        var (r, g, b) = ((int)(h / 60) % 6) switch { 0 => (c, x, 0d), 1 => (x, c, 0d), 2 => (0d, c, x), 3 => (0d, x, c), 4 => (x, 0d, c), _ => (c, 0d, x) };
        static byte B(double v) => (byte)Math.Round(Math.Clamp(v, 0, 1) * 255);
        return Color.FromRgb(B(r + m), B(g + m), B(b + m));
    }

    public static (double H, double S, double V) Hsv(Color c)
    {
        double max = Math.Max(c.R, Math.Max(c.G, c.B)) / 255.0, min = Math.Min(c.R, Math.Min(c.G, c.B)) / 255.0;
        return (Hsl(c).H, max == 0 ? 0 : (max - min) / max, max);
    }

    public static Color FromHsv(double h, double s, double v)
    {
        double l = v * (1 - s / 2), sl = l is 0 or 1 ? 0 : (v - l) / Math.Min(l, 1 - l);
        return FromHsl(h % 360, sl, l);
    }
}
