using System.Diagnostics;
using System.IO;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace LTDLauncher;

/// <summary>
/// v0.6.2: the game's own pointing hand as the launcher's mouse pointer. The picture is never shipped: it is taken once
/// from the user's own dumped game (Layout/Common_Pointer_00, texture Point_00^t) with LTDSDK's ltdkit, into
/// launcher/local-theme/pointer.png, and turned into a cursor here. Without a dump the normal Windows pointer stays.
/// </summary>
public static class GameCursor
{
    public const string FileName = "pointer.png";
    private const int Size = 48;
    // the fingertip of Point_00 (128 x 128): x 44..49, y 13
    private const double TipX = 47.0 / 128, TipY = 14.0 / 128;

    /// <summary>Extracts pointer.png into the theme folder when it is missing; true when the file exists afterwards.</summary>
    public static bool Extract(NativeProject native, string themeFolder, int timeoutMs = 60000)
    {
        var target = Path.Combine(themeFolder, FileName);
        if (File.Exists(target)) return true;
        var kit = Path.Combine(native.ProjectRoot, "sdk-tools", "ltdkit.py");
        if (!File.Exists(native.Interpreter) || !File.Exists(kit)) return false;
        var work = Path.Combine(Path.GetTempPath(), "ltdlauncher-pointer-" + Guid.NewGuid().ToString("N"));
        try
        {
            var start = new ProcessStartInfo(native.Interpreter) { UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardOutput = true, RedirectStandardError = true, WorkingDirectory = native.ProjectRoot };
            foreach (var a in new[] { "-I", kit, "tex", "export", "Layout/Common_Pointer_00.Nin_NX_NVN.blarc.zs", "--out", work }) start.ArgumentList.Add(a);
            using var p = Process.Start(start);
            if (p is null) return false;
            p.StandardOutput.ReadToEndAsync(); p.StandardError.ReadToEndAsync();
            if (!p.WaitForExit(timeoutMs)) { try { p.Kill(); } catch (InvalidOperationException) { } return false; }
            var png = Directory.Exists(work) ? Directory.EnumerateFiles(work, "Point_00*.png", SearchOption.AllDirectories).FirstOrDefault() : null;
            if (png is null) return false;
            Directory.CreateDirectory(themeFolder);
            File.Copy(png, target, overwrite: true);
            return true;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or System.ComponentModel.Win32Exception) { return false; }
        finally { try { if (Directory.Exists(work)) Directory.Delete(work, true); } catch (IOException) { } catch (UnauthorizedAccessException) { } }
    }

    /// <summary>A cursor from pointer.png (any size; scaled to 48 x 48, hotspot at the fingertip), or null.</summary>
    public static Cursor? Load(string themeFolder)
    {
        var path = Path.Combine(themeFolder, FileName);
        if (!File.Exists(path) || new FileInfo(path).Length > 2_000_000) return null;
        try
        {
            var src = new BitmapImage();
            src.BeginInit();
            src.CacheOption = BitmapCacheOption.OnLoad;
            src.UriSource = new Uri(path);
            src.EndInit();
            var scaled = new TransformedBitmap(src, new ScaleTransform((double)Size / src.PixelWidth, (double)Size / src.PixelHeight));
            var bgra = new FormatConvertedBitmap(scaled, PixelFormats.Bgra32, null, 0);
            var pixels = new byte[Size * Size * 4];
            bgra.CopyPixels(pixels, Size * 4, 0);
            return new Cursor(new MemoryStream(CurFile(pixels, (int)(TipX * Size), (int)(TipY * Size))), true);
        }
        catch (Exception e) when (e is IOException or NotSupportedException or ArgumentException or InvalidOperationException or System.Runtime.InteropServices.COMException)
        { return null; }
    }

    /// <summary>A .cur file: one 32-bit image with alpha (rows bottom-up) and an empty AND mask.</summary>
    internal static byte[] CurFile(byte[] bgra, int hotX, int hotY)
    {
        int maskRow = ((Size + 31) / 32) * 4, image = 40 + Size * Size * 4 + maskRow * Size;
        var ms = new MemoryStream();
        var w = new BinaryWriter(ms);
        w.Write((ushort)0); w.Write((ushort)2); w.Write((ushort)1);                  // ICONDIR: a cursor, one image
        w.Write((byte)Size); w.Write((byte)Size); w.Write((byte)0); w.Write((byte)0);
        w.Write((ushort)hotX); w.Write((ushort)hotY); w.Write(image); w.Write(22);
        w.Write(40); w.Write(Size); w.Write(Size * 2); w.Write((ushort)1); w.Write((ushort)32);   // BITMAPINFOHEADER
        w.Write(0); w.Write(Size * Size * 4 + maskRow * Size); w.Write(0); w.Write(0); w.Write(0); w.Write(0);
        for (int y = Size - 1; y >= 0; y--) w.Write(bgra, y * Size * 4, Size * 4);
        w.Write(new byte[maskRow * Size]);
        w.Flush();
        return ms.ToArray();
    }
}

/// <summary>
/// v0.6.2: the game's own rounded font (Nintendo's Seurat, scft/ninP_SeuratCapie-B / -EB in Font/Font.Nin_NX_NVN.bfarc.zs)
/// for the launcher's text. Taken once from the user's own dump with ltdkit ("font export") into
/// launcher/local-theme/fonts and never shipped; without a dump the launcher keeps its own fonts.
/// </summary>
public static class GameFont
{
    public const string Family = "ninP_SeuratCapie-B_003";          // the file (with -EB_003 beside it)
    public const string FamilyName = "ninP_SeuratCapie 003";        // the family Windows sees: Bold (B) and Extra Bold (EB) faces
    public static string Folder(string theme) => Path.Combine(theme, "fonts");

    public static bool Extract(NativeProject native, string themeFolder, int timeoutMs = 90000)
    {
        var folder = Folder(themeFolder);
        if (File.Exists(Path.Combine(folder, Family + ".otf"))) return true;
        var kit = Path.Combine(native.ProjectRoot, "sdk-tools", "ltdkit.py");
        if (!File.Exists(native.Interpreter) || !File.Exists(kit)) return false;
        try
        {
            var start = new ProcessStartInfo(native.Interpreter) { UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardOutput = true, RedirectStandardError = true, WorkingDirectory = native.ProjectRoot };
            foreach (var a in new[] { "-I", kit, "font", "export", "--out", folder, "--match", "ninP_SeuratCapie*" }) start.ArgumentList.Add(a);
            using var p = Process.Start(start);
            if (p is null) return false;
            p.StandardOutput.ReadToEndAsync(); p.StandardError.ReadToEndAsync();
            if (!p.WaitForExit(timeoutMs)) { try { p.Kill(); } catch (InvalidOperationException) { } return false; }
            return File.Exists(Path.Combine(folder, Family + ".otf"));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or System.ComponentModel.Win32Exception) { return false; }
    }

    /// <summary>The game's font with the launcher's own fonts behind it (for any character it lacks), or null.</summary>
    public static FontFamily? Load(string themeFolder)
    {
        var folder = Folder(themeFolder);
        if (!File.Exists(Path.Combine(folder, Family + ".otf"))) return null;
        try { return new FontFamily(new Uri(folder + Path.DirectorySeparatorChar), "./#" + FamilyName + ", Arial Rounded MT Bold, Segoe UI"); }
        catch (Exception e) when (e is ArgumentException or UriFormatException) { return null; }
    }
}
