using System.Globalization;
using System.IO;
using System.Text.RegularExpressions;

namespace LTDLauncher;

public enum SessionOutcome { Clean, Stalls, Froze, Crashed, Failed, Unknown }

/// <summary>What the last game session did, read from the native build's own log (and crash report) after it ended.</summary>
public sealed record SessionReport(SessionOutcome Outcome, string Title, IReadOnlyList<string> Details, string? LogPath)
{
    /// <summary>v0.3.4: the graphics card was lost (VK_ERROR_DEVICE_LOST) and the renderer gave up.</summary>
    public bool LostCard { get; init; }

    public string Summary => Details.Count == 0 ? Title : Title + " - " + Details[0];

    private static readonly Regex Stall = new(@"NO FRAME PRESENTED FOR ([0-9.]+) s", RegexOptions.Compiled);
    private static readonly Regex Again = new(@"frames reach the window again \(the stall lasted between ([0-9.]+) and ([0-9.]+) s\)", RegexOptions.Compiled);
    private static readonly Regex Frames = new(@"^display: (\d+) frames presented", RegexOptions.Compiled);
    private static readonly Regex Rescue = new(@"ltd_vk: pipeline rescue: .*?(\d+) not ready in time.*?(\d+) not compiled \(this driver's list\), (\d+) draws left out", RegexOptions.Compiled);

    /// <summary>The newest log of a session that started at <paramref name="started"/>, in the build's logs folder.</summary>
    public static string? FindLog(string logsFolder, DateTime started)
    {
        if (!Directory.Exists(logsFolder)) return null;
        return new DirectoryInfo(logsFolder).EnumerateFiles("game_*.log")
            .Where(f => f.LastWriteTime >= started.AddSeconds(-5) && (f.Attributes & FileAttributes.ReparsePoint) == 0)
            .OrderByDescending(f => f.LastWriteTime).FirstOrDefault()?.FullName;
    }

    /// <summary>Reads the log (only the lines the report needs; the file can be tens of MB) and the crash report, if newer.</summary>
    public static SessionReport Analyze(string? logPath, int? exitCode, DateTime started, DateTime ended, string? workFolder)
    {
        var details = new List<string>();
        double maxStall = 0, lastRecovered = 0;
        bool closedByUser = false, shutdownClean = false, stillStalled = false, notImplemented = false, lostCard = false;
        long frames = -1;
        string? rescueLine = null, remembered = null, crashLine = null, fatal = null;
        if (logPath is not null && File.Exists(logPath))
        {
            using var reader = new StreamReader(new FileStream(logPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete));
            string? line;
            while ((line = reader.ReadLine()) is not null)
            {
                if (line.Length > 400) continue;
                if (line.StartsWith("nvn_vk_watchdog:", StringComparison.Ordinal))
                {
                    var m = Stall.Match(line);
                    if (m.Success && double.TryParse(m.Groups[1].Value, NumberStyles.Float, CultureInfo.InvariantCulture, out double s))
                    { maxStall = Math.Max(maxStall, s); stillStalled = true; }
                    var a = Again.Match(line);
                    if (a.Success && double.TryParse(a.Groups[2].Value, NumberStyles.Float, CultureInfo.InvariantCulture, out double r))
                    { lastRecovered = Math.Max(lastRecovered, r); stillStalled = false; }
                }
                else if (line.Contains(": FATAL: ", StringComparison.Ordinal)) fatal = line[(line.IndexOf(": FATAL: ", StringComparison.Ordinal) + 9)..].Trim();
                else if (line.StartsWith("nvn_vk: ", StringComparison.Ordinal) && line.EndsWith(" failed: VK_ERROR_DEVICE_LOST", StringComparison.Ordinal)) lostCard = true;
                else if (line.StartsWith("window closed by the user", StringComparison.Ordinal)) closedByUser = true;
                else if (line.StartsWith("nvn_vk: shutdown clean", StringComparison.Ordinal)) shutdownClean = true;
                else if (line.Contains("NOT IMPLEMENTED in the Vulkan back end", StringComparison.Ordinal)) notImplemented = true;
                else if (line.StartsWith("ltd_vk: pipeline rescue:", StringComparison.Ordinal)) rescueLine = line;
                else if (line.StartsWith("ltd_vk: remembered for this driver", StringComparison.Ordinal)) remembered = line;
                else
                {
                    var f = Frames.Match(line);
                    if (f.Success) frames = long.Parse(f.Groups[1].Value, CultureInfo.InvariantCulture);
                }
            }
        }
        if (workFolder is not null)
        {
            foreach (var name in new[] { "tomodachi_play_crash.txt", "tomodachi_fixes_crash.txt" })
            {
                var crash = new FileInfo(Path.Combine(workFolder, name));
                if (!crash.Exists || crash.LastWriteTime < started.AddSeconds(-5) || crash.Length > 4_000_000) continue;
                crashLine = File.ReadLines(crash.FullName).FirstOrDefault(l => l.Contains("EXCEPTION", StringComparison.Ordinal))?.Trim();
            }
        }

        var minutes = (ended - started).TotalMinutes;
        details.Add(minutes >= 1 ? $"Played {minutes:0} min" : $"Played {(ended - started).TotalSeconds:0} s");
        if (frames >= 0) details.Add($"{frames:N0} frames shown");
        if (maxStall >= 1) details.Add(stillStalled ? $"No new frame for the last {maxStall:0} s or more before it ended"
                                                   : $"Longest pause {Math.Max(maxStall, lastRecovered):0.#} s, then it carried on");
        if (rescueLine is not null)
        {
            var m = Rescue.Match(rescueLine);
            if (m.Success && (m.Groups[1].Value != "0" || m.Groups[2].Value != "0"))
                details.Add($"AMD fix: {m.Groups[2].Value} known-stuck shader(s) skipped, {m.Groups[1].Value} slow one(s) waited out, {m.Groups[3].Value} draw(s) left out");
        }
        if (remembered is not null) details.Add("AMD fix: a shader the driver never finished was remembered; the next start skips it");
        if (notImplemented) details.Add("The renderer met an operation it does not implement (see the log)");

        if (lostCard) details.Insert(0, "The graphics card stopped answering");
        if (fatal is not null)                          // v0.2.0: the reason the game itself gave, in front of the rest
            details.Insert(0, fatal.StartsWith(GameFiles.Compiler + " cannot be loaded", StringComparison.Ordinal) ? GameFiles.RuntimeText + " Get it from microsoft.com, then try again."
                : fatal.Length > 200 ? fatal[..200] + "..." : fatal);

        SessionOutcome outcome;
        string title;
        if (crashLine is not null || exitCode == 4)
        {
            outcome = SessionOutcome.Crashed;
            title = "The game crashed";
            if (crashLine is not null) details.Insert(0, crashLine.Length > 140 ? crashLine[..140] + "..." : crashLine);
        }
        else if (stillStalled && maxStall >= 5)
        {
            outcome = SessionOutcome.Froze;
            title = "The game froze (the picture stopped)";
        }
        else if ((fatal is not null || exitCode is not null and not 0) && !closedByUser)
        {
            outcome = SessionOutcome.Failed;
            title = fatal is not null ? "The game could not go on" : exitCode == 1 ? "The game did not start or was ended from outside" : $"The game ended with code {exitCode}";
        }
        else if (maxStall >= 5)
        {
            outcome = SessionOutcome.Stalls;
            title = "Closed normally, with long pauses";
        }
        else if (closedByUser || shutdownClean || exitCode == 0)
        {
            outcome = SessionOutcome.Clean;
            title = "Closed normally";
        }
        else
        {
            outcome = SessionOutcome.Unknown;
            title = logPath is null ? "Ended (no game log found)" : "Ended";
        }
        return new SessionReport(outcome, title, details, logPath) { LostCard = lostCard };
    }
}

/// <summary>v0.3.4: which cards this PC has, asked the way the game asks (nvn_gl.c, gpu_has_nvidia).</summary>
public static class GraphicsCards
{
    [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential, CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
    private struct Display
    {
        public int Size;
        [System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.ByValTStr, SizeConst = 32)] public string Name;
        [System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.ByValTStr, SizeConst = 128)] public string Text;
        public int Flags;
        [System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.ByValTStr, SizeConst = 128)] public string Id;
        [System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.ByValTStr, SizeConst = 128)] public string Key;
    }

    [System.Runtime.InteropServices.DllImport("user32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
    private static extern bool EnumDisplayDevicesW(string? device, uint number, ref Display display, uint flags);

    public static IEnumerable<string> Ids()
    {
        var d = new Display { Size = System.Runtime.InteropServices.Marshal.SizeOf<Display>() };
        for (uint i = 0; i < 64 && EnumDisplayDevicesW(null, i, ref d, 0); i++) yield return d.Id;
    }

    public static bool HasNvidia() => Ids().Any(id => id.Contains("VEN_10DE", StringComparison.OrdinalIgnoreCase));
}
