using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace LTDLauncher;

/// <summary>What the installer has said so far: its "##ssbu {json}" lines (scripts/install.py --progress-json).</summary>
public sealed class SetupProgress
{
    public const string Mark = "##ssbu ";
    private sealed class Step { public string Title = ""; public double Weight = 1, Part; public bool Ended; }
    private readonly Dictionary<string, Step> steps = new(StringComparer.Ordinal);

    public string Current { get; private set; } = "Starting...";
    public string? Error { get; private set; }
    public string? Hint { get; private set; }
    /// <summary>Null while it runs, then whether the installer said it finished well.</summary>
    public bool? Finished { get; private set; }

    /// <summary>0..1, each step counted by the time it is expected to take. Never 1 before the installer says it is done.</summary>
    public double Fraction
    {
        get
        {
            if (Finished == true) return 1;
            double all = steps.Values.Sum(s => s.Weight);
            return all <= 0 ? 0 : Math.Min(0.99, steps.Values.Sum(s => s.Weight * (s.Ended ? 1 : s.Part)) / all);
        }
    }

    /// <summary>Takes one output line; true when it was a progress line (not for the log).</summary>
    public bool Apply(string line)
    {
        if (!line.StartsWith(Mark, StringComparison.Ordinal)) return false;
        try
        {
            using var doc = JsonDocument.Parse(line[Mark.Length..]);
            var e = doc.RootElement;
            string Text(string name) => e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString()! : "";
            double Number(JsonElement o, string name) => o.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Number ? v.GetDouble() : 0;
            var id = Text("id");
            switch (Text("ev"))
            {
                case "plan":
                    foreach (var s in e.GetProperty("steps").EnumerateArray())
                        steps[s.GetProperty("id").GetString()!] = new Step
                        { Title = s.GetProperty("title").GetString() ?? "", Weight = Math.Max(1, Number(s, "est_s")) };
                    break;
                case "step":
                    if (!steps.TryGetValue(id, out var step)) steps[id] = step = new Step { Title = id };
                    if (Text("state") == "start") Current = step.Title;
                    else if (Text("state") != "fail") step.Ended = true;
                    break;
                case "progress":
                    if (steps.TryGetValue(id, out var part) && Number(e, "total") > 0)
                        part.Part = Math.Clamp(Number(e, "done") / Number(e, "total"), part.Part, 1);      // (never backwards)
                    break;
                case "done":
                    Finished = e.TryGetProperty("ok", out var ok) && ok.ValueKind == JsonValueKind.True;
                    if (Finished == false) Error ??= Text("msg");
                    break;
                case "error":
                    Finished = false; Error = Text("msg"); Hint = Text("hint");
                    break;
            }
        }
        catch (Exception x) when (x is JsonException or KeyNotFoundException or InvalidOperationException) { /* not a line we know */ }
        return true;
    }
}

/// <summary>
/// The first-run setup: the user's own game file and prod.keys become a playable build on this PC. The work is done by the
/// open-source port's installer (native-test\upstream\scripts\install.py) through ltd_install.py, which holds it to 1.0.0.
/// This class only fetches the private Python it runs with (the same pinned files as upstream's bootstrap.ps1) and starts it.
/// The keys file is used where it is: only its path is passed on; it is never opened, copied or shown here.
/// </summary>
public sealed class GameSetup(NativeProject project)
{
    private const string PyUrl = "https://www.python.org/ftp/python/3.13.16/python-3.13.16-embed-amd64.zip";
    private const string PySha = "97dae5274cc54867065e8d5a3226e48c35017ed332a0fdb0e27d5b5821961297";
    private const string PipUrl = "https://files.pythonhosted.org/packages/f3/6e/1736e5b4ae2b778ef2f81c47d797de9f891d4d8acb047a24ca37a60294dd/pip-26.2.1-py3-none-any.whl";
    private const string PipSha = "71138adf1f4ca900cdb7d289c21b7494329f2332b6d85f0e1c42108c0384ed3e";
    public const long NeededBytes = 15L << 30;

    public string Script => Path.Combine(project.Upstream, "scripts", "ltd_install.py");
    private string PythonFolder => Path.GetDirectoryName(project.Interpreter)!;
    private string PythonReady => Path.Combine(PythonFolder, "ltd-python-ready.txt");

    /// <summary>The setup's files came with this launcher (a copy without them can only use a finished build).</summary>
    public bool Available => File.Exists(Script);

    /// <summary>Why these choices cannot be used, or null. Looks at names and sizes only.</summary>
    public static string? Check(string? game, string? keys)
    {
        if (string.IsNullOrWhiteSpace(game)) return "Choose your game file first.";
        if (!File.Exists(game)) return "That game file is not there any more.";
        if (Path.GetExtension(game).ToLowerInvariant() is not (".nsp" or ".nsz" or ".xci")) return "The game file must be a .nsp, .nsz or .xci.";
        if (string.IsNullOrWhiteSpace(keys)) return "Choose your prod.keys file.";
        if (!File.Exists(keys)) return "That keys file is not there any more.";
        if (new FileInfo(keys).Length is 0 or > 1 << 20) return "That does not look like a prod.keys file.";
        return null;
    }

    public static string? CheckSpace(string folder)
    {
        try
        {
            var free = new DriveInfo(Path.GetPathRoot(Path.GetFullPath(folder))!).AvailableFreeSpace;
            return free >= NeededBytes ? null : $"The setup needs about 15 GB free on this drive; {free / (double)(1L << 30):0.0} GB are free.";
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException) { return null; }      // cannot tell: the installer checks again
    }

    public ProcessStartInfo BuildStart(string game, string keys)
    {
        var start = Python();
        foreach (var a in new[] { Script, "--base", game, "--keys", keys, "--build-dir", project.Build }) start.ArgumentList.Add(a);
        return start;
    }

    private ProcessStartInfo Python()
    {
        var start = new ProcessStartInfo(project.Interpreter)
        {
            WorkingDirectory = project.Upstream, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        foreach (var key in start.Environment.Keys.Where(k => k.StartsWith("PYTHON", StringComparison.OrdinalIgnoreCase)
                 || k.StartsWith("SSBU_", StringComparison.OrdinalIgnoreCase) || k.StartsWith("TOMO_", StringComparison.OrdinalIgnoreCase)
                 || k.StartsWith("LTD_", StringComparison.OrdinalIgnoreCase)).ToArray())
            start.Environment.Remove(key);
        start.Environment["PYTHONUNBUFFERED"] = "1";
        start.Environment["PYTHONUTF8"] = "1";
        return start;
    }

    /// <summary>The private Python in upstream\deps\python, made once. Nothing is installed system-wide.</summary>
    public async Task EnsurePython(Action<string> say, CancellationToken stop)
    {
        // A Python made by upstream's own bootstrap has no mark of ours but holds its packages.
        if (File.Exists(project.Interpreter) && (File.Exists(PythonReady)
            || Directory.Exists(Path.Combine(PythonFolder, "Lib", "site-packages", "zstandard")))) return;
        var downloads = Path.Combine(project.Build, "downloads");
        Directory.CreateDirectory(downloads);
        say("Downloading Python (about 11 MB)...");
        var zip = await Fetch(PyUrl, PySha, Path.Combine(downloads, "python-embed.zip"), stop);
        var pip = await Fetch(PipUrl, PipSha, Path.Combine(downloads, "pip.zip"), stop);
        say("Preparing Python...");
        Directory.CreateDirectory(PythonFolder);
        ZipFile.ExtractToDirectory(zip, PythonFolder, overwriteFiles: true);
        var pth = Directory.EnumerateFiles(PythonFolder, "python*._pth").FirstOrDefault() ?? throw new InvalidOperationException("The downloaded Python is incomplete.");
        File.WriteAllLines(pth, File.ReadAllLines(pth).Select(l => l.TrimStart(' ', '#') == "import site" ? "import site" : l), Encoding.ASCII);
        var site = Path.Combine(PythonFolder, "Lib", "site-packages");
        Directory.CreateDirectory(site);
        ZipFile.ExtractToDirectory(pip, site, overwriteFiles: true);        // a wheel is a zip
        // The embeddable Python leaves the script's own folder off its search path; upstream's scripts import their neighbours.
        File.WriteAllText(Path.Combine(site, "ssbu_scriptdir.pth"),
            "import sys, os; a = sys.argv[0] if sys.argv else ''; (a and os.path.isfile(a) and sys.path.insert(0, os.path.dirname(os.path.abspath(a))))\n", Encoding.ASCII);
        say("Installing Python packages (about 30 MB)...");
        var start = Python();
        foreach (var a in new[] { "-m", "pip", "install", "--only-binary=:all:", "--no-warn-script-location", "--disable-pip-version-check", "-r", Path.Combine(project.Upstream, "requirements.txt") })
            start.ArgumentList.Add(a);
        var last = "";
        int code = await Run(start, l => { if (l.Trim().Length > 0) last = l; }, stop);
        if (code != 0) throw new InvalidOperationException("The Python packages could not be installed: " + last);
        File.WriteAllText(PythonReady, "made by LTDLauncher\n");
    }

    private static async Task<string> Fetch(string url, string sha, string file, CancellationToken stop)
    {
        if (File.Exists(file) && await Matches(file, sha, stop)) return file;
        var part = file + ".part";
        using (var http = new HttpClient { Timeout = TimeSpan.FromMinutes(10) })
        using (var answer = await http.GetAsync(url, HttpCompletionOption.ResponseHeadersRead, stop))
        {
            answer.EnsureSuccessStatusCode();
            await using var to = File.Create(part);
            await answer.Content.CopyToAsync(to, stop);
        }
        if (!await Matches(part, sha, stop)) { File.Delete(part); throw new InvalidOperationException("A download was damaged or changed; it was not used. Try again."); }
        File.Move(part, file, overwrite: true);
        return file;
    }

    private static async Task<bool> Matches(string file, string sha, CancellationToken stop)
    {
        await using var s = File.OpenRead(file);
        return Convert.ToHexString(await SHA256.HashDataAsync(s, stop)).Equals(sha, StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>Runs a child to its end, line by line. A stop ends it with everything it started (the compilers).</summary>
    public static async Task<int> Run(ProcessStartInfo start, Action<string> line, CancellationToken stop)
    {
        stop.ThrowIfCancellationRequested();
        using var p = Process.Start(start) ?? throw new InvalidOperationException("The setup could not be started.");
        using var end = stop.Register(() => { try { p.Kill(entireProcessTree: true); } catch (Exception e) when (e is InvalidOperationException or System.ComponentModel.Win32Exception) { } });
        async Task Read(StreamReader r) { while (await r.ReadLineAsync() is { } l) line(l); }
        await Task.WhenAll(Read(p.StandardOutput), Read(p.StandardError));
        await p.WaitForExitAsync(CancellationToken.None);
        stop.ThrowIfCancellationRequested();
        return p.ExitCode;
    }
}
