using System.Diagnostics;
using System.IO;
using System.Text;

namespace LTDLauncher;

/// <summary>v0.3: the Controls page's line to the game's own controller code (tomodachi_pads.exe --pad-serve,
/// renderer/changed/runtime/nnpad_serve.c): what it shows and changes is exactly what the game will do.</summary>
public sealed class PadLink : IDisposable
{
    /// <summary>The 24 things a button or key can do, in the game code's order.</summary>
    public static readonly string[] Targets =
    {
        "A", "B", "X", "Y", "Left stick press", "Right stick press", "L", "R", "ZL", "ZR", "Plus", "Minus", "Left", "Up", "Right", "Down",
        "Left stick left", "Left stick up", "Left stick right", "Left stick down", "Right stick left", "Right stick up", "Right stick right", "Right stick down"
    };
    public const int Count = 24;

    public sealed record Pad(int Index, int Player, string Kind, string Name);
    public sealed record Binding(string Text, bool Changed);

    public IReadOnlyList<Pad> Pads { get; private set; } = Array.Empty<Pad>();
    public Dictionary<int, Binding[]> Maps { get; } = new();
    public string[] Keys { get; } = Enumerable.Repeat("", Count).ToArray();
    public Dictionary<int, (int Pressed, double LX, double LY, double RX, double RY)> States { get; } = new();

    private readonly Process? process;
    private readonly Action<string, string[]>? said;
    private List<Pad>? reading;
    private int left;

    /// <summary>Only the reading part (tests).</summary>
    public PadLink() { }

    /// <param name="said">Every message after it was taken in: its name (pads, state, map, keys, bind, badkey, switch2, pair, gone) and parts. Called on the starting thread.</param>
    public PadLink(ProcessStartInfo start, Action<string, string[]> said)
    {
        this.said = said;
        start.UseShellExecute = false; start.CreateNoWindow = true;
        start.RedirectStandardInput = start.RedirectStandardOutput = start.RedirectStandardError = true;
        start.StandardOutputEncoding = new UTF8Encoding(false);
        var ui = SynchronizationContext.Current;
        process = Process.Start(start) ?? throw new InvalidOperationException("The controller part did not start.");
        process.ErrorDataReceived += (_, _) => { };
        process.BeginErrorReadLine();
        var output = process.StandardOutput;
        _ = Task.Run(() =>
        {
            void Tell(string line) { if (Take(line) is { } m) this.said?.Invoke(m.What, m.Parts); }
            void Post(string line) { if (ui is null) Tell(line); else ui.Post(_ => { if (!disposed) Tell(line); }, null); }
            try { while (output.ReadLine() is { } line) if (line.StartsWith('@')) Post(line); }
            catch (Exception e) when (e is IOException or ObjectDisposedException or InvalidOperationException) { }
            Post("@gone");
        });
    }

    /// <summary>The start of the controller part: the fixed game program under a name of its own, so it never counts as a running game.</summary>
    public static ProcessStartInfo Prepare(NativeProject project, FixesHost fixes, bool gameRunning)
    {
        if (!fixes.Available) throw new InvalidOperationException("Finish the setup on Play first.");
        var exe = Path.Combine(project.Work, "tomodachi_pads.exe");
        var from = new FileInfo(fixes.Source); var to = new FileInfo(exe);
        if (!to.Exists || to.Length != from.Length || to.LastWriteTimeUtc != from.LastWriteTimeUtc)
        {
            try { File.Copy(from.FullName, exe, overwrite: true); File.SetLastWriteTimeUtc(exe, from.LastWriteTimeUtc); }
            catch (IOException) when (to.Exists) { }         // (a second launcher uses it right now: the one there will do)
        }
        var start = new ProcessStartInfo(exe) { WorkingDirectory = project.Work };
        start.ArgumentList.Add("--pad-serve");
        foreach (var key in start.Environment.Keys.Where(k => k.StartsWith("SSBU_", StringComparison.OrdinalIgnoreCase) || k.StartsWith("TOMO_", StringComparison.OrdinalIgnoreCase)
                 || k.StartsWith("LTD_", StringComparison.OrdinalIgnoreCase)).ToArray()) start.Environment.Remove(key);
        start.Environment["SSBU_CONFIG"] = project.ControllersIni;
        if (gameRunning) start.Environment["SSBU_SWITCH2"] = "0";      // a Switch 2 controller belongs to the game then
        return start;
    }

    public void Say(string line)
    {
        if (process is null || disposed) return;
        try { process.StandardInput.WriteLine(line); process.StandardInput.Flush(); }
        catch (Exception e) when (e is IOException or InvalidOperationException) { }
    }

    /// <summary>Takes one line in; null: not a message, or one part of a longer one.</summary>
    public (string What, string[] Parts)? Take(string line)
    {
        if (!line.StartsWith('@')) return null;
        var w = line[1..].Split('\t');
        int N(int i) => i < w.Length && int.TryParse(w[i], out var n) ? n : -1;
        string S(int i) => i < w.Length ? w[i] : "";
        var parts = w[1..];
        switch (w[0])
        {
            case "pads":
                reading = new(); left = N(1);
                return left > 0 ? null : Done();
            case "pad":
                if (reading is null) return null;
                reading.Add(new(N(1), N(2), S(3), S(4)));
                return --left > 0 ? null : Done();
            case "map":
                int t = N(2);
                if (t is < 0 or >= Count) return null;
                if (!Maps.TryGetValue(N(1), out var map)) Maps[N(1)] = map = Enumerable.Repeat(new Binding("", false), Count).ToArray();
                map[t] = new(S(4), N(3) > 0);
                return null;
            case "mapend": return ("map", parts);
            case "key":
                if (N(1) is >= 0 and < Count) Keys[N(1)] = S(2);
                return null;
            case "keyend": return ("keys", parts);
            case "state":
                int.TryParse(S(2), System.Globalization.NumberStyles.HexNumber, null, out var bits);
                States[N(1)] = (bits, StickOf(3), StickOf(4), StickOf(5), StickOf(6));
                return ("state", parts);
            default: return (w[0], parts);
        }
        double StickOf(int i) => i < w.Length && int.TryParse(w[i], out var n) ? Math.Clamp(n / 32767.0, -1, 1) : 0;
        (string, string[])? Done()
        {
            Pads = reading!; reading = null;
            foreach (var gone in Maps.Keys.Where(k => Pads.All(p => p.Index != k)).ToArray()) { Maps.Remove(gone); States.Remove(gone); }
            return ("pads", parts);
        }
    }

    /// <summary>What to tell the person about connecting; null: nothing new.</summary>
    public static string? ConnectText(string from, string state, string name) => (from, state) switch
    {
        ("switch2", "looking") or ("pair", "looking") => "Looking for controllers...",
        ("switch2", "connecting") or ("pair", "pairing") => $"Found a {name}. Connecting...",
        ("switch2", "paired") => $"{name} is connected! Next time, just press a button on it.",
        ("switch2", "connected") or ("pair", "paired") => $"{name} is connected!",
        ("switch2", "gone") => $"{name} is gone. Press a button on it to bring it back.",
        ("switch2", "failed") => $"That did not work ({name}). Hold Sync and try again.",
        ("switch2", "nobluetooth") => "Bluetooth is off, or this PC has none. Turn it on in Windows, or use a cable.",
        ("pair", "known") => $"{name} is already paired with this PC: press a button on it. If nothing happens, remove it in Windows' Bluetooth settings and try again.",
        ("pair", "failed") => $"Windows did not pair the {name}. Hold Sync and try again, or add it in Windows' Bluetooth settings.",
        _ => null
    };

    /// <summary>A WPF or Windows key number as the game knows it: left and right Shift, Ctrl and Alt are one key.</summary>
    public static int GameKey(int vk) => vk switch { 0xA0 or 0xA1 => 0x10, 0xA2 or 0xA3 => 0x11, 0xA4 or 0xA5 => 0x12, _ => vk };

    private volatile bool disposed;
    public void Dispose()
    {
        if (disposed) return;
        disposed = true;
        if (process is null) return;
        try { process.StandardInput.Close(); } catch (Exception e) when (e is IOException or InvalidOperationException) { }      // it ends when its input ends
        var p = process;
        _ = Task.Run(() => { try { if (!p.WaitForExit(4000)) p.Kill(); } catch (Exception e) when (e is InvalidOperationException or System.ComponentModel.Win32Exception) { } p.Dispose(); });
    }

    /// <summary>For a game start: waits until the controllers are free again (a Switch 2 controller is let go first).</summary>
    public static async Task WaitUntilFree(NativeProject project)
    {
        for (int i = 0; i < 40; i++)
        {
            var open = Process.GetProcessesByName("tomodachi_pads");
            foreach (var p in open) p.Dispose();
            if (open.Length == 0) return;
            await Task.Delay(50);
        }
    }
}
