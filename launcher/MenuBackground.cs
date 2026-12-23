using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using Path = System.IO.Path;

namespace LTDLauncher;

/// <summary>v0.2: the moving background, like the game's menus: a colour (or two, or a picture) with the menu pattern sliding over
/// it. The pattern is a black and white picture that takes any colour, as in the game. It stands still while the window is
/// minimised or the game runs.</summary>
public sealed class MenuBackground : Grid
{
    const double Tile = 390;                       // one tile at 100 percent: the size it has in the game, on a window this tall
    const double Loop = 1000 / 60.0;               // seconds for one whole tile (1000 frames)
    readonly Image picture = new() { Stretch = Stretch.UniformToFill, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center };
    readonly Border dim = new();
    readonly Rectangle sheet = new() { RenderTransformOrigin = new Point(0.5, 0.5) };
    readonly TranslateTransform move = new();
    readonly RotateTransform tilt = new();
    LookSettings look = new();
    byte[]? mask;
    int maskSize;
    double tile = Tile;
    bool running;
    (string, int, int, double)? drawn;

    public MenuBackground()
    {
        IsHitTestVisible = false;
        ClipToBounds = true;
        RenderOptions.SetBitmapScalingMode(picture, BitmapScalingMode.HighQuality);
        RenderOptions.SetBitmapScalingMode(sheet, BitmapScalingMode.Linear);
        sheet.RenderTransform = new TransformGroup { Children = { move, tilt } };
        var canvas = new Canvas { Children = { sheet } };
        Children.Add(picture); Children.Add(dim); Children.Add(canvas);
        SizeChanged += (_, _) => Place();
        (mask, maskSize) = MenuPattern.Own();
    }

    /// <summary>The game's pattern, once it is there; the launcher's own until then.</summary>
    public void UsePattern(string themeFolder)
    {
        if (MenuPattern.Load(themeFolder) is not { } p) return;
        (mask, maskSize) = p;
        drawn = null;
        Show(look);
    }

    public void Show(LookSettings s)
    {
        look = s;
        var colour = LookSettings.Of(s.Backdrop);
        Background = s.Fill == "two" ? new LinearGradientBrush(colour, LookSettings.Of(s.Backdrop2), 60) : new SolidColorBrush(colour);
        picture.Source = s.Fill == "picture" && s.Picture is { } file ? ReadPicture(file) : null;
        dim.Background = picture.Source is null || s.PictureDim == 0 ? null : new SolidColorBrush(Color.FromArgb((byte)(s.PictureDim * 255 / 100), colour.R, colour.G, colour.B));
        sheet.Visibility = s.ShowPattern ? Visibility.Visible : Visibility.Collapsed;
        tilt.Angle = s.Tilt;
        tile = Tile * s.PatternSize / 100;
        if (s.ShowPattern && mask is not null)
        {
            double dpi = VisualTreeHelper.GetDpi(this).DpiScaleX;
            var want = (LookSettings.Hex(s.PatternColour()), s.PatternStrength, s.PatternSize, dpi);
            if (drawn != want)
            {
                var brush = new ImageBrush(MenuPattern.Colour(mask, maskSize, tile * dpi > 600 ? 1024 : tile * dpi > 300 ? 512 : 256, s.PatternColour(), s.PatternStrength / 100.0))
                { TileMode = TileMode.Tile, ViewportUnits = BrushMappingMode.Absolute, Viewport = new Rect(0, 0, tile, tile), Stretch = Stretch.Fill };
                brush.Freeze();
                sheet.Fill = brush;
                drawn = want;
            }
        }
        Place();
        Move();
    }

    /// <summary>False stops the movement where it is needed least: minimised, or while the game plays.</summary>
    public bool Moving => running && look.Animate && look.ShowPattern;

    public bool Running
    {
        get => running;
        set { if (running != value) { running = value; Move(); } }
    }

    /// <summary>What the text on the background stands on: the picture's own average, under the colour laid over it.</summary>
    public Color? PictureColour()
    {
        if (picture.Source is not BitmapSource s) return null;
        var small = new FormatConvertedBitmap(new TransformedBitmap(s, new ScaleTransform(8.0 / s.PixelWidth, 8.0 / s.PixelHeight)), PixelFormats.Bgr32, null, 0);
        var px = new byte[small.PixelWidth * small.PixelHeight * 4];
        small.CopyPixels(px, small.PixelWidth * 4, 0);
        int n = px.Length / 4, r = 0, g = 0, b = 0;
        for (int i = 0; i < px.Length; i += 4) { b += px[i]; g += px[i + 1]; r += px[i + 2]; }
        return LookTheme.Mix(Color.FromRgb((byte)(r / n), (byte)(g / n), (byte)(b / n)), LookSettings.Of(look.Backdrop), look.PictureDim / 100.0);
    }

    void Place()
    {
        double side = Math.Ceiling(Math.Sqrt(ActualWidth * ActualWidth + ActualHeight * ActualHeight)) + tile * 2 + 4;
        sheet.Width = sheet.Height = side;
        Canvas.SetLeft(sheet, (ActualWidth - side) / 2);
        Canvas.SetTop(sheet, (ActualHeight - side) / 2);
    }

    void Move()
    {
        move.BeginAnimation(TranslateTransform.XProperty, null);
        move.BeginAnimation(TranslateTransform.YProperty, null);
        if (!Moving) return;
        var (_, _, x, y) = LookSettings.Directions.First(d => d.Key == look.Direction);
        var time = new Duration(TimeSpan.FromSeconds(Loop * 100 / look.Speed));
        void Go(DependencyProperty p, int way)
        {
            if (way == 0) return;
            var a = new DoubleAnimation(0, way * tile, time) { RepeatBehavior = RepeatBehavior.Forever };
            Timeline.SetDesiredFrameRate(a, RenderCapability.Tier >> 16 == 0 ? 12 : 30);      // (no graphics card: drawn by the processor)
            move.BeginAnimation(p, a);
        }
        Go(TranslateTransform.XProperty, x);
        Go(TranslateTransform.YProperty, y);
    }

    static BitmapSource? ReadPicture(string file)
    {
        try
        {
            if (new FileInfo(file) is not { Exists: true, Length: < 60_000_000 }) return null;
            using var stream = File.OpenRead(file);
            var image = new BitmapImage();
            image.BeginInit();
            image.StreamSource = stream; image.CacheOption = BitmapCacheOption.OnLoad; image.DecodePixelWidth = 1920;
            image.EndInit();
            image.Freeze();
            return image;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or NotSupportedException or ArgumentException or FormatException or InvalidOperationException or OverflowException or System.Runtime.InteropServices.COMException)
        { return null; }
    }
}

/// <summary>The menu pattern as a mask (0 nothing, 255 line). The game's own is never shipped: it is taken once from the user's
/// dumped game (Layout/MiiEditor_Bg_00, texture CmnFacePartsBG_00^r) into launcher/local-theme/pattern.png, like the pointer.
/// Without a dump the launcher draws one of its own.</summary>
public static class MenuPattern
{
    public const string FileName = "pattern.png";

    public const string LogoName = "title-logo.png";

    public static bool Extract(NativeProject native, string themeFolder) =>
        Take(native, themeFolder, "Layout/MiiEditor_Bg_00.Nin_NX_NVN.blarc.zs", "CmnFacePartsBG_00*", FileName);

    /// <summary>The game's title logo for the Play page (v0.2: until then only a copy put there by hand was shown, so nobody else had it).</summary>
    public static bool ExtractLogo(NativeProject native, string themeFolder) =>
        Take(native, themeFolder, "Layout/Common_Title_00.Nin_NX_NVN.blarc.zs", "Title_WW_LogoS*", LogoName);

    /// <summary>One texture of the user's own dumped game, into the theme folder; true when it is there.</summary>
    static bool Take(NativeProject native, string themeFolder, string layout, string texture, string fileName, int timeoutMs = 60000)
    {
        var target = Path.Combine(themeFolder, fileName);
        if (File.Exists(target)) return true;
        var kit = Path.Combine(native.ProjectRoot, "sdk-tools", "ltdkit.py");
        if (!File.Exists(native.Interpreter) || !File.Exists(kit)) return false;
        var work = Path.Combine(Path.GetTempPath(), "ltdlauncher-picture-" + Guid.NewGuid().ToString("N"));
        try
        {
            var start = new ProcessStartInfo(native.Interpreter) { UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardOutput = true, RedirectStandardError = true, WorkingDirectory = native.ProjectRoot };
            foreach (var a in new[] { "-I", kit, "tex", "export", layout, "--name", texture, "--out", work }) start.ArgumentList.Add(a);
            using var p = Process.Start(start);
            if (p is null) return false;
            p.StandardOutput.ReadToEndAsync(); p.StandardError.ReadToEndAsync();
            if (!p.WaitForExit(timeoutMs)) { try { p.Kill(); } catch (InvalidOperationException) { } return false; }
            var png = Directory.Exists(work) ? Directory.EnumerateFiles(work, texture + ".png", SearchOption.AllDirectories).FirstOrDefault() : null;
            if (png is null) return false;
            Directory.CreateDirectory(themeFolder);
            File.Copy(png, target, overwrite: true);
            return true;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or System.ComponentModel.Win32Exception) { return false; }
        finally { try { if (Directory.Exists(work)) Directory.Delete(work, true); } catch (IOException) { } catch (UnauthorizedAccessException) { } }
    }

    public static (byte[] Mask, int Size)? Load(string themeFolder)
    {
        var path = Path.Combine(themeFolder, FileName);
        try
        {
            if (new FileInfo(path) is not { Exists: true, Length: < 3_000_000 }) return null;
            using var stream = File.OpenRead(path);
            var frame = BitmapDecoder.Create(stream, BitmapCreateOptions.PreservePixelFormat, BitmapCacheOption.OnLoad).Frames[0];
            return frame.PixelWidth != frame.PixelHeight || frame.PixelWidth is < 64 or > 2048 ? null : Grey(frame);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or NotSupportedException or ArgumentException or FormatException or InvalidOperationException or System.Runtime.InteropServices.COMException)
        { return null; }
    }

    static (byte[], int) Grey(BitmapSource s)
    {
        var grey = new FormatConvertedBitmap(s, PixelFormats.Gray8, null, 0);
        int n = grey.PixelWidth;
        var bytes = new byte[n * n];
        grey.CopyPixels(bytes, n, 0);
        return (bytes, n);
    }

    /// <summary>The mask in one colour, near the size it is shown (averaged; a power of two, which graphics cards repeat by themselves).</summary>
    public static BitmapSource Colour(byte[] mask, int size, int shown, Color c, double strength)
    {
        shown = Math.Clamp(shown, 32, 1536);
        var row = new double[size * shown];                 // first across, then down
        double step = (double)size / shown;
        for (int y = 0; y < size; y++)
            for (int x = 0; x < shown; x++) row[y * shown + x] = Average(i => mask[y * size + i % size], x * step, step);
        var px = new byte[shown * shown * 4];
        for (int x = 0; x < shown; x++)
            for (int y = 0; y < shown; y++)
            {
                double a = Average(i => row[i % size * shown + x], y * step, step) / 255 * strength;
                int o = (y * shown + x) * 4;
                px[o] = (byte)(c.B * a + 0.5); px[o + 1] = (byte)(c.G * a + 0.5); px[o + 2] = (byte)(c.R * a + 0.5); px[o + 3] = (byte)(255 * a + 0.5);
            }
        var bmp = BitmapSource.Create(shown, shown, 96, 96, PixelFormats.Pbgra32, null, px, shown * 4);
        bmp.Freeze();
        return bmp;
    }

    static double Average(Func<int, double> at, double from, double step)
    {
        if (step <= 1) { int i = (int)from; double f = from - i; return at(i) * (1 - f) + at(i + 1) * f; }
        double sum = 0, end = from + step;
        for (int i = (int)from; i < end; i++) sum += at(i) * (Math.Min(i + 1, end) - Math.Max(i, from));
        return sum / step;
    }

    /// <summary>The launcher's own confetti, drawn for it: each line is a wide white stroke with a narrower black one inside.</summary>
    public static (byte[], int) Own()
    {
        const int n = 768;
        (string Path, double Width)[] shapes =
        [
            ("M 92,96 L 92,236", 34), ("M 214,60 C 244,20 290,34 296,84 S 340,166 388,140", 34), ("M 500,74 L 566,30", 34),
            ("M 640,150 C 668,118 700,122 712,154", 34), ("M 470,250 C 500,220 520,276 552,246 S 604,268 628,238", 34),
            ("M 160,362 L 236,310", 34), ("M 316,430 C 346,470 398,470 420,424 S 470,350 520,372", 34), ("M 690,330 L 716,452", 34),
            ("M 70,520 C 104,494 118,548 152,522 S 206,540 226,508", 34), ("M 600,560 C 640,540 676,566 670,612", 34),
            ("M 330,622 L 404,686", 34), ("M 520,700 C 548,672 574,684 580,716", 34)
        ];
        (Geometry G, double Pen)[] outlines =
        [
            (new EllipseGeometry(new Point(404, 290), 46, 46), 9), (new EllipseGeometry(new Point(404, 290), 22, 22), 9),
            (new EllipseGeometry(new Point(180, 680), 46, 46), 9), (new EllipseGeometry(new Point(180, 680), 22, 22), 9),
            (new EllipseGeometry(new Point(610, 440), 17, 17), 9), (new EllipseGeometry(new Point(30, 330), 17, 17), 9), (new EllipseGeometry(new Point(446, 560), 17, 17), 9),
            (Geometry.Parse("M 610,60 L 652,40 L 646,88 Z"), 9), (Geometry.Parse("M 238,214 L 290,226 L 252,264 Z"), 9), (Geometry.Parse("M 250,420 L 212,450 L 258,466 Z"), 9),
            (Geometry.Parse("M 690,690 L 738,676 L 726,726 Z"), 9), (Geometry.Parse("M 60,420 A 40,40 0 0 1 138,420 Q 100,430 60,420 Z"), 9), (Geometry.Parse("M 520,480 A 40,40 0 0 1 560,556 Q 526,524 520,480 Z"), 9)
        ];
        Pen Round(Brush b, double w) => new(b, w) { StartLineCap = PenLineCap.Round, EndLineCap = PenLineCap.Round, LineJoin = PenLineJoin.Round };
        var visual = new DrawingVisual();
        using (var dc = visual.RenderOpen())
        {
            dc.DrawRectangle(Brushes.Black, null, new Rect(0, 0, n, n));
            for (int dx = -n; dx <= n; dx += n)             // every shape also beyond the edges: the tile joins up with itself
                for (int dy = -n; dy <= n; dy += n)
                {
                    dc.PushTransform(new TranslateTransform(dx, dy));
                    foreach (var (path, w) in shapes)
                    {
                        var g = Geometry.Parse(path);
                        dc.DrawGeometry(null, Round(Brushes.White, w), g);
                        dc.DrawGeometry(null, Round(Brushes.Black, w - 18), g);
                    }
                    foreach (var (g, w) in outlines) dc.DrawGeometry(null, Round(Brushes.White, w), g);
                    dc.Pop();
                }
        }
        var bmp = new RenderTargetBitmap(n, n, 96, 96, PixelFormats.Pbgra32);
        bmp.Render(visual);
        return Grey(bmp);
    }
}
