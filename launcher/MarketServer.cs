using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace LTDLauncher;

/// <summary>Where the marketplace is. List: the folder of catalogue.json on the web; Files: what every download's address has to
/// start with; Server and Key: accounts and uploads (the key is the public one, made to be inside programs).</summary>
public sealed record MarketSite(string List, string Files, string Server, string Key)
{
    // Open since v0.3.4. (Without a list the page says "Coming soon" and nothing is asked of any server.)
    public static readonly MarketSite Ours = new("https://raw.githubusercontent.com/UltraFEmotes/ltdl-marketplace/main/",
        "https://github.com/UltraFEmotes/ltdl-marketplace/releases/download/",
        "https://dkdbtuhznqdojusgtnuk.supabase.co", "sb_publishable_06aavQmKcch1yy2ZLzISGw_1DFFw6m6");

    public bool Open => List.Length > 0;
    public bool Accounts => Server.Length > 0 && Key.Length > 0;

    /// <summary>LTD_MARKET_SITE names a small json file with another place, for trying things out.</summary>
    public static MarketSite Current()
    {
        if (Environment.GetEnvironmentVariable("LTD_MARKET_SITE") is not { Length: > 0 } file) return Ours;
        try { return Parse(File.ReadAllText(file)) ?? Ours; }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or ArgumentException or NotSupportedException or InvalidOperationException) { return Ours; }
    }

    public static MarketSite? Parse(string json)
    {
        if (JsonNode.Parse(json) is not JsonObject o) return null;
        string S(string key, bool folder) => (string?)o[key] is { Length: > 0 } v ? folder ? v.TrimEnd('/') + "/" : v.TrimEnd('/') : "";
        var site = new MarketSite(S("list", true), S("files", true), S("server", false), S("key", false));
        return Safe(site.List) && Safe(site.Files) && (site.Server.Length == 0 || Safe(site.Server)) ? site : null;
    }

    /// <summary>Only encrypted addresses; this PC itself is fine without, for tests.</summary>
    public static bool Safe(string address) => Uri.TryCreate(address, UriKind.Absolute, out var u)
        && (u.Scheme == Uri.UriSchemeHttps || u.Scheme == Uri.UriSchemeHttp && u.IsLoopback) && u.UserInfo.Length == 0;
}

/// <summary>Something the player can read: what went wrong at the marketplace.</summary>
public sealed class MarketException(string message, bool signedOut = false) : Exception(message)
{
    public bool SignedOut => signedOut;
}

public sealed record MarketLogin(string Access, string Refresh, DateTime Until, string UserId, string Name);

/// <summary>An upload as its maker and the admins see it.</summary>
public sealed record MarketUpload(string Id, string ModId, string Name, string Version, string Short, string About, string Category, bool Code, long Size,
    string Sha256, string File, string[] Pictures, string Status, string Note, string Author, DateTime? Created, bool Ai = false);

/// <summary>What somebody fills in to upload a mod.</summary>
public sealed record MarketOffer(string File, string Name, string Short, string About, string Category, string[] Pictures, bool Ai = false);

/// <summary>The marketplace's web side, without any window: list, pictures, downloads, signing in, uploads, yes or no to them.</summary>
public sealed class MarketServer : IDisposable
{
    public const long LargestUpload = 50L << 20, LargestPicture = 8L << 20, LargestMod = 512L << 20, LargestList = 8L << 20;
    public static readonly int[] Ports = [47811, 47812, 47813];

    private readonly HttpClient http = new() { Timeout = Timeout.InfiniteTimeSpan };
    private readonly SemaphoreSlim renewing = new(1, 1);
    private readonly string cache, loginFile;
    private readonly Func<byte[], byte[]> seal, open;
    public MarketSite Site { get; }
    public MarketLogin? Login { get; private set; }

    /// <param name="folder">Where the list, the pictures and the sign-in are kept.</param>
    /// <param name="seal">Makes the sign-in unreadable for other Windows users; open is the way back.</param>
    public MarketServer(MarketSite site, string folder, Func<byte[], byte[]> seal, Func<byte[], byte[]> open)
    {
        (Site, this.seal, this.open) = (site, seal, open);
        cache = Path.Combine(folder, "list");
        loginFile = Path.Combine(folder, "login.bin");
        http.DefaultRequestHeaders.UserAgent.ParseAdd("LTDLauncher");
        Login = ReadLogin();
    }

    public void Dispose() { http.Dispose(); renewing.Dispose(); }

    // ---------------------------------------------------------------- the list, pictures, downloads (GitHub)
    /// <summary>The newest list, or the one from last time when there is no internet.</summary>
    public async Task<Market?> ReadList(CancellationToken stop = default)
    {
        try
        {
            var bytes = await Get(Site.List + "catalogue.json", LargestList, TimeSpan.FromSeconds(20), stop);
            var fresh = Path.Combine(cache, "fresh");
            Directory.CreateDirectory(fresh);
            await File.WriteAllBytesAsync(Path.Combine(fresh, "catalogue.json"), bytes, stop);
            if (Market.Load(fresh) is not null) File.Move(Path.Combine(fresh, "catalogue.json"), Path.Combine(cache, "catalogue.json"), overwrite: true);
        }
        catch (Exception e) when (Ordinary(e, stop)) { }
        var list = Market.Load(cache);
        if (list is not null) await Task.Run(() => ClearPictures(list), stop);
        return list;
    }

    /// <summary>Pictures no mod in the list has any more.</summary>
    private void ClearPictures(Market list)
    {
        var wanted = list.Mods.SelectMany(m => m.Pictures).Select(p => Path.Combine(cache, p.Replace('/', Path.DirectorySeparatorChar))).ToHashSet(StringComparer.OrdinalIgnoreCase);
        try
        {
            var folder = new DirectoryInfo(Path.Combine(cache, "pictures"));
            if (folder.Exists && folder.LinkTarget is null)
                foreach (var file in folder.EnumerateFiles("*", new EnumerationOptions { RecurseSubdirectories = true, MaxRecursionDepth = 3 }).ToArray())
                    if (!wanted.Contains(file.FullName)) file.Delete();
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    /// <summary>Brings a picture of the list into the list's own folder. (Market.Picture reads it there.)</summary>
    public async Task FetchPicture(string name, CancellationToken stop = default)
    {
        if (!Market.GoodPicture(name)) return;
        var file = Path.Combine(cache, name.Replace('/', Path.DirectorySeparatorChar));
        if (File.Exists(file)) return;
        try
        {
            var bytes = await Get(Site.List + name, LargestPicture, TimeSpan.FromSeconds(40), stop);
            Directory.CreateDirectory(Path.GetDirectoryName(file)!);
            var part = file + "." + Guid.NewGuid().ToString("N") + ".part";
            await File.WriteAllBytesAsync(part, bytes, stop);
            File.Move(part, file, overwrite: true);
        }
        catch (Exception e) when (Ordinary(e, stop)) { }
    }

    /// <summary>Downloads a mod to a temporary file and checks that it is exactly the one in the list. The caller deletes it.</summary>
    public async Task<string> Download(MarketMod mod, IProgress<double>? progress = null, CancellationToken stop = default)
    {
        if (Site.Files.Length == 0 || !mod.File.StartsWith(Site.Files, StringComparison.Ordinal) || mod.File.Contains("..") || mod.Sha256.Length != 64 || mod.Size is <= 0 or > LargestMod)
            throw new MarketException("This mod cannot be downloaded from here.");
        var into = Path.Combine(Path.GetTempPath(), $"ltdl-market-{Guid.NewGuid():N}{ModFileInstall.Extension}");
        try
        {
            using var limit = Limit(TimeSpan.FromMinutes(30), stop);
            using var answer = await http.GetAsync(mod.File, HttpCompletionOption.ResponseHeadersRead, limit.Token);
            if (!answer.IsSuccessStatusCode) throw new MarketException($"The download did not work ({(int)answer.StatusCode}). Try again later.");
            using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
            long got = 0;
            await using (var from = await answer.Content.ReadAsStreamAsync(limit.Token))
            await using (var to = File.Create(into))
            {
                var some = new byte[1 << 16];
                for (int n; (n = await from.ReadAsync(some, limit.Token)) > 0;)
                {
                    if ((got += n) > mod.Size) break;
                    hash.AppendData(some, 0, n);
                    await to.WriteAsync(some.AsMemory(0, n), limit.Token);
                    progress?.Report((double)got / mod.Size);
                }
            }
            if (got != mod.Size || !Convert.ToHexString(hash.GetHashAndReset()).Equals(mod.Sha256, StringComparison.OrdinalIgnoreCase))
                throw new MarketException("The downloaded file is not the one in the list, so it was thrown away. Try again later.");
            return into;
        }
        catch (Exception e)
        {
            try { File.Delete(into); } catch (IOException) { }
            if (Ordinary(e, stop)) throw new MarketException("The download broke off. Check your internet and try again.");
            throw;
        }
    }

    private async Task<byte[]> Get(string address, long largest, TimeSpan time, CancellationToken stop)
    {
        using var limit = Limit(time, stop);
        using var answer = await http.GetAsync(address, HttpCompletionOption.ResponseHeadersRead, limit.Token);
        answer.EnsureSuccessStatusCode();
        return await ReadUpTo(answer, largest, limit.Token);
    }

    private static async Task<byte[]> ReadUpTo(HttpResponseMessage answer, long largest, CancellationToken stop)
    {
        await using var from = await answer.Content.ReadAsStreamAsync(stop);
        using var all = new MemoryStream();
        var some = new byte[1 << 16];
        for (int n; (n = await from.ReadAsync(some, stop)) > 0;)
        {
            if (all.Length + n > largest) throw new IOException("The answer is too big.");
            all.Write(some, 0, n);
        }
        return all.ToArray();
    }

    private static CancellationTokenSource Limit(TimeSpan time, CancellationToken stop)
    {
        var limit = CancellationTokenSource.CreateLinkedTokenSource(stop);
        limit.CancelAfter(time);
        return limit;
    }

    /// <summary>No internet, a slow or odd answer, a full disk: not a bug, and not the player stopping it.</summary>
    private static bool Ordinary(Exception e, CancellationToken stop) => !stop.IsCancellationRequested
        && e is HttpRequestException or IOException or OperationCanceledException or UnauthorizedAccessException or JsonException or SocketException;

    // ---------------------------------------------------------------- signing in (the browser does it; no password comes here)
    /// <summary>Opens the sign-in page with <paramref name="browse"/> and waits until the browser comes back to this PC.</summary>
    public async Task SignIn(Action<string> browse, string provider = "discord", CancellationToken stop = default)
    {
        if (!Site.Accounts) throw new MarketException("Signing in is not open yet.");
        var secret = Url(RandomNumberGenerator.GetBytes(48));
        var back = "/signed-in/" + Url(RandomNumberGenerator.GetBytes(18));
        using var limit = Limit(TimeSpan.FromMinutes(5), stop);
        var doors = Listen(out int port);
        try
        {
            browse($"{Site.Server}/auth/v1/authorize?provider={provider}&redirect_to={Uri.EscapeDataString($"http://localhost:{port}{back}")}"
                + $"&code_challenge={Url(SHA256.HashData(Encoding.ASCII.GetBytes(secret)))}&code_challenge_method=s256");
            string code;
            try { code = await ComeBack(doors, back, limit.Token); }
            catch (OperationCanceledException) when (!stop.IsCancellationRequested) { throw new MarketException("Nobody signed in within five minutes. Try again."); }
            var answer = await Ask(HttpMethod.Post, "/auth/v1/token?grant_type=pkce", new JsonObject { ["auth_code"] = code, ["code_verifier"] = secret }, signedIn: false, stop: stop);
            Keep(ToLogin(answer));
        }
        finally { foreach (var d in doors) d.Stop(); }
    }

    public async Task SignOut()
    {
        if (Login is not null)
            try { await Ask(HttpMethod.Post, "/auth/v1/logout?scope=local", null); }
            catch (MarketException) { }
        Forget();
    }

    private static List<TcpListener> Listen(out int port)
    {
        foreach (var p in Ports)
        {
            var doors = new List<TcpListener>();
            try
            {
                // "localhost" can be either of the two; other PCs cannot reach them
                foreach (var ip in new[] { IPAddress.Loopback, IPAddress.IPv6Loopback })
                {
                    if (ip.AddressFamily == AddressFamily.InterNetworkV6 && !Socket.OSSupportsIPv6) continue;
                    var d = new TcpListener(ip, p);
                    d.Start();
                    doors.Add(d);
                }
                port = p;
                return doors;
            }
            catch (SocketException) { foreach (var d in doors) d.Stop(); }
        }
        throw new MarketException("Signing in needs a free port on this PC, and another program uses them all. Restart the PC and try again.");
    }

    private static async Task<string> ComeBack(List<TcpListener> doors, string back, CancellationToken stop)
    {
        var knocks = doors.ToDictionary(d => d, d => d.AcceptTcpClientAsync(stop).AsTask());
        try
        {
            while (true)
            {
                var knock = await Task.WhenAny(knocks.Values);
                var door = knocks.First(k => k.Value == knock).Key;
                using var visitor = await knock;
                knocks[door] = door.AcceptTcpClientAsync(stop).AsTask();
                try
                {
                    using var quick = Limit(TimeSpan.FromSeconds(5), stop);
                    var line = await FirstLine(visitor.GetStream(), quick.Token);
                    var parts = line.Split(' ');
                    bool ours = parts.Length == 3 && parts[0] == "GET" && parts[1].Split('?')[0] == back;
                    var values = ours ? Query(parts[1]) : [];
                    bool good = values.TryGetValue("code", out var code) && code.Length is > 0 and < 500;
                    await Answer(visitor.GetStream(), ours ? 200 : 404, !ours ? "Not here." : good ? "You are signed in. You can close this page and go back to LTDLauncher."
                        : "Signing in did not work. Close this page and try again in LTDLauncher.", quick.Token);
                    if (good) return code!;
                    if (ours) throw new MarketException("Signing in did not work" + (values.TryGetValue("error_description", out var why) ? ": " + Clean(why) : ". Try again."));
                }
                catch (Exception e) when (e is IOException or SocketException || e is OperationCanceledException && !stop.IsCancellationRequested) { }   // somebody who hung up
            }
        }
        finally { foreach (var k in knocks.Values) _ = k.ContinueWith(t => { if (t.IsCompletedSuccessfully) t.Result.Dispose(); else _ = t.Exception; }, TaskScheduler.Default); }
    }

    private static async Task<string> FirstLine(NetworkStream from, CancellationToken stop)
    {
        // the whole head is read: a browser that is answered too early shows an error page
        var text = new StringBuilder();
        var some = new byte[4096];
        while (text.Length < 32768)
        {
            int n = await from.ReadAsync(some, stop);
            if (n == 0) break;
            text.Append(Encoding.ASCII.GetString(some, 0, n));
            if (text.ToString().Contains("\r\n\r\n")) break;
        }
        return text.ToString().Split("\r\n")[0];
    }

    private static async Task Answer(NetworkStream to, int code, string words, CancellationToken stop)
    {
        var page = Encoding.UTF8.GetBytes("<!doctype html><meta charset=utf-8><title>LTDLauncher</title><body style=\"font:20px 'Arial Rounded MT Bold',sans-serif;background:#FFF3CE;color:#082840;"
            + $"display:grid;place-items:center;height:90vh;text-align:center\"><p>{words}</p>");
        await to.WriteAsync(Encoding.ASCII.GetBytes($"HTTP/1.1 {code} {(code == 200 ? "OK" : "Not Found")}\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: {page.Length}\r\nReferrer-Policy: no-referrer\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n"), stop);
        await to.WriteAsync(page, stop);
        await to.FlushAsync(stop);
    }

    private static Dictionary<string, string> Query(string address)
    {
        var found = new Dictionary<string, string>();
        int at = address.IndexOf('?');
        if (at >= 0)
            foreach (var pair in address[(at + 1)..].Split('&'))
                if (pair.Split('=', 2) is [var key, var value]) found[key] = Uri.UnescapeDataString(value.Replace('+', ' '));
        return found;
    }

    private static string Url(byte[] bytes) => Convert.ToBase64String(bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_');

    private static MarketLogin ToLogin(JsonNode? a)
    {
        string access = Text(a, "access_token"), refresh = Text(a, "refresh_token"), id = Text((a as JsonObject)?["user"], "id");
        if (access.Length == 0 || refresh.Length == 0 || !Guid.TryParse(id, out _)) throw new MarketException("The marketplace gave an odd answer. Try again later.");
        var about = a!["user"]!["user_metadata"];
        var name = new[] { Text((about as JsonObject)?["custom_claims"], "global_name"), Text(about, "full_name"), Text(about, "name"), "Somebody" }.First(n => n.Trim().Length > 0);
        double seconds = a["expires_in"] is JsonValue v && v.TryGetValue<double>(out var s) ? s : 3600;
        return new MarketLogin(access, refresh, DateTime.UtcNow.AddSeconds(Math.Clamp(seconds, 60, 7 * 86400)), id, Clean(name));
    }

    private MarketLogin? ReadLogin()
    {
        try { return Site.Accounts && File.Exists(loginFile) ? JsonSerializer.Deserialize<MarketLogin>(open(File.ReadAllBytes(loginFile))) : null; }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or CryptographicException or NotSupportedException) { return null; }
    }

    private void Keep(MarketLogin login)
    {
        Login = login;
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(loginFile)!);
            var part = loginFile + ".part";
            File.WriteAllBytes(part, seal(JsonSerializer.SerializeToUtf8Bytes(login)));
            File.Move(part, loginFile, overwrite: true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or CryptographicException) { }   // signed in until the launcher closes
    }

    private void Forget()
    {
        Login = null;
        try { File.Delete(loginFile); } catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    /// <summary>The sign-in lasts an hour and is renewed by itself. Only one renewal at a time: each one works once.</summary>
    private async Task<string> Ticket(CancellationToken stop)
    {
        await renewing.WaitAsync(stop);
        try
        {
            if (Login is null) throw new MarketException("Sign in first.", signedOut: true);
            if (Login.Until > DateTime.UtcNow.AddMinutes(1)) return Login.Access;
            try { Keep(ToLogin(await Ask(HttpMethod.Post, "/auth/v1/token?grant_type=refresh_token", new JsonObject { ["refresh_token"] = Login.Refresh }, signedIn: false, stop: stop))); }
            catch (MarketException e) when (e.SignedOut) { Forget(); throw new MarketException("You were signed out. Sign in again.", signedOut: true); }
            return Login!.Access;
        }
        finally { renewing.Release(); }
    }

    // ---------------------------------------------------------------- talking to the server
    private async Task<JsonNode?> Ask(HttpMethod method, string path, JsonNode? body, bool signedIn = true, CancellationToken stop = default)
    {
        var bytes = await Send(method, path, body is null ? null : new StringContent(body.ToJsonString(), Encoding.UTF8, "application/json"), signedIn, 4L << 20, TimeSpan.FromSeconds(30), stop);
        try { return bytes.Length == 0 ? null : JsonNode.Parse(bytes); }
        catch (JsonException) { throw new MarketException("The marketplace gave an odd answer. Try again later."); }
    }

    private async Task<byte[]> Send(HttpMethod method, string path, HttpContent? body, bool signedIn, long largest, TimeSpan time, CancellationToken stop)
    {
        if (!Site.Accounts) throw new MarketException("The marketplace has no accounts yet.");
        var ticket = signedIn ? await Ticket(stop) : null;
        using var limit = Limit(time, stop);
        using var question = new HttpRequestMessage(method, Site.Server + path) { Content = body };
        question.Headers.Add("apikey", Site.Key);
        if (ticket is not null) question.Headers.Authorization = new AuthenticationHeaderValue("Bearer", ticket);
        try
        {
            using var answer = await http.SendAsync(question, HttpCompletionOption.ResponseHeadersRead, limit.Token);
            var got = await ReadUpTo(answer, largest, limit.Token);
            if (answer.IsSuccessStatusCode) return got;
            bool signedOut = answer.StatusCode == HttpStatusCode.Unauthorized || path.StartsWith("/auth/") && answer.StatusCode is (HttpStatusCode.BadRequest or HttpStatusCode.Forbidden);
            throw new MarketException(Why(got, (int)answer.StatusCode), signedOut);
        }
        catch (Exception e) when (Ordinary(e, stop)) { throw new MarketException("The marketplace cannot be reached. Check your internet and try again."); }
    }

    private static string Why(byte[] answer, int code)
    {
        try
        {
            var a = JsonNode.Parse(answer);
            var words = new[] { Text(a, "message"), Text(a, "msg"), Text(a, "error_description") }.FirstOrDefault(w => w.Length > 0);
            if (words is not null) return words.Contains("row-level security") ? "The marketplace said no. You may have five mods waiting already, or this account may not upload." : Clean(words);
        }
        catch (JsonException) { }
        return $"The marketplace said no ({code}). Try again later.";
    }

    private static string Text(JsonNode? of, string key) => of is JsonObject o && o[key] is JsonValue v && v.TryGetValue<string>(out var s) ? s : "";
    private static string Clean(string words)
    {
        words = new string(words.Where(c => !char.IsControl(c)).ToArray()).Trim();
        return words.Length > 300 ? words[..300] : words;
    }

    // ---------------------------------------------------------------- uploads
    /// <summary>What is wrong with an upload before it is sent, in words for its maker; null when all is well.</summary>
    public static string? Problem(MarketOffer offer, out ModFileInfo? info)
    {
        info = null;
        if (offer.File.Length == 0) return "Choose the mod file first.";
        try
        {
            if (!offer.File.EndsWith(ModFileInstall.Extension, StringComparison.OrdinalIgnoreCase)) return "Choose the .ltdlmod file itself, not a zip around it.";
            if (new FileInfo(offer.File).Length > LargestUpload) return "The mod is bigger than 50 MB. That is the most the marketplace can take.";
            info = ModFileInstall.Read(offer.File);
        }
        catch (Exception e) when (e is IOException or InvalidDataException or JsonException or InvalidOperationException or UnauthorizedAccessException) { return "The mod file cannot be read: " + e.Message; }
        if (!System.Text.RegularExpressions.Regex.IsMatch(info.Id, @"\A[A-Za-z0-9][A-Za-z0-9._-]{0,79}\z")) return "The mod's id in mod.json has characters that do not work here.";
        if (!System.Text.RegularExpressions.Regex.IsMatch(info.Version, @"\A[A-Za-z0-9][A-Za-z0-9._]{0,29}\z")) return "The mod's version may only have letters, numbers and dots, like 1.0.2.";
        if (offer.Name.Trim().Length is 0 or > 60) return "Give the mod a name (up to 60 letters).";
        if (offer.Short.Trim().Length is 0 or > 140) return "Say in a short sentence what it does (up to 140 letters).";
        if (offer.About.Length > 4000) return "The description is too long (up to 4000 letters).";
        if (!Market.Categories.Contains(offer.Category)) return "Choose a category.";
        if (offer.Pictures.Length is 0 or > 8) return "Add at least one picture, and eight at most.";
        foreach (var p in offer.Pictures)
            if (PictureKind(p) is null) return $"{Path.GetFileName(p)} is not a PNG or JPG picture, or is bigger than 8 MB.";
        return null;
    }

    private static string? PictureKind(string file)
    {
        try
        {
            using var f = File.OpenRead(file);
            var start = new byte[8];
            if (f.Length > LargestPicture || f.ReadAtLeast(start, 8, throwOnEndOfStream: false) < 8) return null;
            return start.AsSpan().SequenceEqual<byte>([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]) ? "png" : start is [0xFF, 0xD8, 0xFF, ..] ? "jpg" : null;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return null; }
    }

    public async Task Upload(MarketOffer offer, IProgress<string>? progress = null, CancellationToken stop = default)
    {
        if (Problem(offer, out var info) is { } wrong) throw new MarketException(wrong);
        await Ticket(stop);
        var place = $"{Login!.UserId}/{Guid.NewGuid()}/";
        var sent = new List<string>();
        try
        {
            progress?.Report("Sending the mod...");
            var mod = await File.ReadAllBytesAsync(offer.File, stop);
            await Put(place + "mod.ltdlmod", mod, "application/octet-stream");
            int n = 0;
            foreach (var p in offer.Pictures)
            {
                n++;
                progress?.Report($"Sending picture {n} of {offer.Pictures.Length}...");
                var kind = PictureKind(p) ?? throw new MarketException($"{Path.GetFileName(p)} cannot be read any more.");
                await Put($"{place}p{n}.{kind}", await File.ReadAllBytesAsync(p, stop), kind == "png" ? "image/png" : "image/jpeg");
            }
            await Ask(HttpMethod.Post, "/rest/v1/uploads", new JsonObject
            {
                ["mod_id"] = info!.Id, ["version"] = info.Version, ["name"] = offer.Name.Trim(), ["short"] = offer.Short.Trim().ReplaceLineEndings(" "), ["about"] = offer.About.Trim(),
                ["category"] = offer.Category, ["code"] = info.HasCode, ["ai"] = offer.Ai, ["size"] = mod.LongLength, ["sha256"] = Convert.ToHexStringLower(SHA256.HashData(mod)),
                ["file"] = sent[0], ["pictures"] = new JsonArray(sent.Skip(1).Select(s => (JsonNode)s).ToArray())
            }, stop: stop);
        }
        catch (Exception e)
        {
            // nothing half sent stays behind
            if (sent.Count > 0) try { await RemoveFiles(sent); } catch (MarketException) { }
            if (e is IOException or UnauthorizedAccessException) throw new MarketException("A file could not be read: " + e.Message);
            throw;
        }

        async Task Put(string name, byte[] bytes, string kind)
        {
            var body = new ByteArrayContent(bytes);
            body.Headers.ContentType = new(kind);
            await Send(HttpMethod.Post, "/storage/v1/object/waiting/" + name, body, true, 1 << 20, TimeSpan.FromMinutes(20), stop);
            sent.Add(name);
        }
    }

    private Task RemoveFiles(IEnumerable<string> names) =>
        Ask(HttpMethod.Delete, "/storage/v1/object/waiting", new JsonObject { ["prefixes"] = new JsonArray(names.Select(n => (JsonNode)n).ToArray()) });

    public async Task<IReadOnlyList<MarketUpload>> MyUploads(CancellationToken stop = default)
    {
        await Ticket(stop);
        return Uploads(await Ask(HttpMethod.Get, $"/rest/v1/uploads?owner=eq.{Login!.UserId}&order=created_at.desc&limit=100&select=*", null, stop: stop));
    }

    /// <summary>Takes back an upload that is waiting or was turned down.</summary>
    public async Task TakeBack(MarketUpload upload, CancellationToken stop = default)
    {
        await Ask(HttpMethod.Delete, "/rest/v1/uploads?id=eq." + Uri.EscapeDataString(upload.Id), null, stop: stop);
        var files = upload.Pictures.Append(upload.File).Where(f => f.Contains('/')).ToArray();
        if (files.Length > 0) try { await RemoveFiles(files); } catch (MarketException) { }
    }

    private static List<MarketUpload> Uploads(JsonNode? list)
    {
        var found = new List<MarketUpload>();
        foreach (var x in list as JsonArray ?? [])
            if (x is JsonObject && Guid.TryParse(Text(x, "id"), out _))
                found.Add(new MarketUpload(Text(x, "id"), Text(x, "mod_id"), Text(x, "name"), Text(x, "version"), Text(x, "short"), Text(x, "about"), Text(x, "category"),
                    x["code"] is JsonValue c && c.TryGetValue<bool>(out var code) && code, x["size"] is JsonValue s && s.TryGetValue<long>(out var size) ? size : 0, Text(x, "sha256"), Text(x, "file"),
                    (x["pictures"] as JsonArray ?? []).OfType<JsonValue>().Select(p => p.TryGetValue<string>(out var t) ? t : "").Where(t => t.Length > 0).ToArray(),
                    Text(x, "status"), Text(x, "note"), Text(x["profiles"], "name"), DateTime.TryParse(Text(x, "created_at"), System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.AdjustToUniversal, out var at) ? at : null,
                    x["ai"] is JsonValue a && a.TryGetValue<bool>(out var ai) && ai));
        return found;
    }

    // ---------------------------------------------------------------- likes and reports
    public async Task<HashSet<string>> MyLikes(CancellationToken stop = default)
    {
        await Ticket(stop);
        var got = await Ask(HttpMethod.Get, $"/rest/v1/likes?user_id=eq.{Login!.UserId}&select=mod_id", null, stop: stop);
        return new((got as JsonArray ?? []).Select(x => Text(x, "mod_id")).Where(x => x.Length > 0), StringComparer.OrdinalIgnoreCase);
    }

    public async Task Like(string mod, bool on, CancellationToken stop = default)
    {
        await Ticket(stop);
        if (on) await Ask(HttpMethod.Post, "/rest/v1/likes", new JsonObject { ["mod_id"] = mod }, stop: stop);
        else await Ask(HttpMethod.Delete, $"/rest/v1/likes?user_id=eq.{Login!.UserId}&mod_id=eq.{Uri.EscapeDataString(mod)}", null, stop: stop);
    }

    public Task Report(string mod, string reason, CancellationToken stop = default) =>
        Ask(HttpMethod.Post, "/rest/v1/reports", new JsonObject { ["mod_id"] = mod, ["reason"] = reason.Trim() }, stop: stop);

    // ---------------------------------------------------------------- for admins: the server itself checks that it is one
    public async Task<bool> IsAdmin(CancellationToken stop = default) =>
        await Ask(HttpMethod.Post, "/rest/v1/rpc/is_admin", new JsonObject(), stop: stop) is JsonValue v && v.TryGetValue<bool>(out var yes) && yes;

    public async Task<IReadOnlyList<MarketUpload>> Waiting(CancellationToken stop = default) =>
        Uploads(await Ask(HttpMethod.Get, "/rest/v1/uploads?status=eq.waiting&order=created_at&limit=100&select=*,profiles(name)", null, stop: stop));

    public Task Decide(MarketUpload upload, bool yes, string words, CancellationToken stop = default) =>
        Ask(HttpMethod.Post, "/rest/v1/rpc/decide", new JsonObject { ["upload"] = upload.Id, ["yes"] = yes, ["words"] = words.Trim() }, stop: stop);

    /// <summary>A file out of the waiting room: the maker's own, or any for an admin.</summary>
    public Task<byte[]> WaitingFile(string name, CancellationToken stop = default) =>
        Send(HttpMethod.Get, "/storage/v1/object/authenticated/waiting/" + string.Join('/', name.Split('/').Select(Uri.EscapeDataString)), null, true, LargestUpload, TimeSpan.FromMinutes(20), stop);
}
