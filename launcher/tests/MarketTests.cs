using System.IO.Compression;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json.Nodes;
using LTDLauncher;

/// <summary>The marketplace's web side against a pretend GitHub and a pretend Supabase on this PC.</summary>
static class MarketTests
{
    const string User = "11111111-2222-3333-4444-555555555555";

    sealed class Fake : IDisposable
    {
        public readonly HttpListener Door = new();
        public readonly string Root;
        public readonly Dictionary<string, byte[]> Web = [], Room = [];
        public readonly List<JsonObject> Uploads = [];
        public readonly HashSet<string> Likes = [];
        public readonly List<string> Asked = [];
        public string Challenge = "", Refresh = "r1", Access = "a1";
        public int Lasts = 3600, Renewed;
        public bool Admin, NoRow, Down, Odd;

        public Fake()
        {
            for (int port = 48211; ; port++)
                try { Door = new HttpListener(); Root = $"http://localhost:{port}"; Door.Prefixes.Add(Root + "/"); Door.Start(); break; }
                catch (HttpListenerException) when (port < 48260) { }
            _ = Task.Run(async () => { try { while (true) { var c = await Door.GetContextAsync(); _ = Task.Run(() => Serve(c)); } } catch (Exception e) when (e is HttpListenerException or ObjectDisposedException) { } });
        }
        public void Dispose() => Door.Close();

        void Serve(HttpListenerContext c)
        {
            try
            {
                using var all = new MemoryStream();
                c.Request.InputStream.CopyTo(all);
                var (code, body) = Down ? (503, []) : Reply(c.Request, all.ToArray());
                c.Response.StatusCode = code;
                c.Response.ContentLength64 = body.Length;
                c.Response.OutputStream.Write(body);
                c.Response.Close();
            }
            catch (Exception e) when (e is HttpListenerException or IOException or InvalidOperationException) { }
        }

        (int, byte[]) Reply(HttpListenerRequest r, byte[] body)
        {
            lock (Asked)
            {
                string path = r.Url!.AbsolutePath, method = r.HttpMethod;
                Asked.Add(method + " " + path);
                static (int, byte[]) Say(int code, string json) => (code, Encoding.UTF8.GetBytes(json));
                if (path.StartsWith("/web/")) return Web.TryGetValue(path[5..], out var page) ? (200, page) : Say(404, "");
                if (r.Headers["apikey"] != "public") return Say(401, "{\"message\":\"No key\"}");
                JsonNode? j = r.ContentType?.StartsWith("application/json") == true ? JsonNode.Parse(body) : null;
                if (path == "/auth/v1/token" && Odd) return Say(200, "[]");
                if (path == "/auth/v1/token")
                {
                    if (r.QueryString["grant_type"] == "pkce")
                    {
                        var made = Convert.ToBase64String(SHA256.HashData(Encoding.ASCII.GetBytes((string)j!["code_verifier"]!))).TrimEnd('=').Replace('+', '-').Replace('/', '_');
                        if ((string?)j["auth_code"] != "the code" || made != Challenge) return Say(400, "{\"msg\":\"invalid flow state\"}");
                    }
                    else
                    {
                        if ((string?)j!["refresh_token"] != Refresh) return Say(400, "{\"error_code\":\"refresh_token_not_found\",\"msg\":\"Invalid Refresh Token\"}");
                        Renewed++; Refresh = "r" + (Renewed + 1); Access = "a" + (Renewed + 1);
                    }
                    return Say(200, $$$"""{"access_token":"{{{Access}}}","refresh_token":"{{{Refresh}}}","expires_in":{{{Lasts}}},"user":{"id":"{{{User}}}","user_metadata":{"full_name":"mochi_01","custom_claims":{"global_name":"Mochi"} } } }""");
                }
                if (r.Headers["Authorization"] != "Bearer " + Access) return Say(401, "{\"message\":\"JWT expired\"}");
                const string room = "/storage/v1/object/waiting", read = "/storage/v1/object/authenticated/waiting/";
                if (path == room && method == "DELETE") { foreach (var f in j!["prefixes"]!.AsArray()) Room.Remove((string)f!); return Say(200, "[]"); }
                if (path.StartsWith(room + "/") && method == "POST") { Room[path[(room.Length + 1)..]] = body; return Say(200, "{}"); }
                if (path.StartsWith(read)) return Room.TryGetValue(path[read.Length..], out var f2) ? (200, f2) : Say(404, "{}");
                if (path == "/rest/v1/uploads" && method == "POST")
                {
                    if (NoRow) return Say(403, "{\"message\":\"new row violates row-level security policy for table \\\"uploads\\\"\"}");
                    j!["id"] = Guid.NewGuid().ToString(); j["status"] = "waiting"; j["note"] = ""; j["created_at"] = "2027-01-02T10:00:00+00:00"; j["profiles"] = new JsonObject { ["name"] = "Mochi" };
                    Uploads.Add(j.AsObject()); return Say(201, "");
                }
                if (path == "/rest/v1/uploads" && method == "GET") return Say(200, new JsonArray(Uploads.Where(u => r.QueryString["status"] is not { } s || s == "eq." + (string)u["status"]!).Select(u => u.DeepClone()).ToArray()).ToJsonString());
                if (path == "/rest/v1/uploads" && method == "DELETE") { Uploads.RemoveAll(u => "eq." + (string)u["id"]! == r.QueryString["id"]); return Say(204, ""); }
                if (path == "/rest/v1/likes" && method == "GET") return Say(200, new JsonArray(Likes.Select(l => (JsonNode)new JsonObject { ["mod_id"] = l }).ToArray()).ToJsonString());
                if (path == "/rest/v1/likes" && method == "POST") { Likes.Add((string)j!["mod_id"]!); return Say(201, ""); }
                if (path == "/rest/v1/likes") { Likes.Remove(r.QueryString["mod_id"]![3..]); return Say(204, ""); }
                if (path == "/rest/v1/rpc/is_admin") return Say(200, Admin ? "true" : "false");
                if (path == "/rest/v1/rpc/decide")
                {
                    if (!Admin) return Say(400, "{\"message\":\"Only for admins.\"}");
                    var u = Uploads.First(x => (string)x["id"]! == (string)j!["upload"]!); u["status"] = (bool)j!["yes"]! ? "approved" : "rejected"; u["note"] = (string)j["words"]!; return Say(204, "");
                }
                return Say(404, "{}");
            }
        }
    }

    static byte[] Mod(string id, string version)
    {
        using var all = new MemoryStream();
        using (var zip = new ZipArchive(all, ZipArchiveMode.Create, leaveOpen: true))
            foreach (var (name, text) in new[] { ("mod.json", $$"""{"ltdlmod":1,"id":"{{id}}","name":"{{id}}","version":"{{version}}","gameVersion":"1.0.0"}"""), ("recipe.json", """{"steps":[{"do":"code build"}]}""") })
                using (var w = new StreamWriter(zip.CreateEntry(name).Open())) w.Write(text);
        return all.ToArray();
    }

    static async Task<string?> Said(Func<Task> what) { try { await what(); return null; } catch (MarketException e) { return e.Message; } }

    public static async Task Run(Action<bool, string> require)
    {
        var folder = Path.Combine(Path.GetTempPath(), "ltdl-marketweb-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(folder);
        using var fake = new Fake();
        static byte[] Flip(byte[] b) => b.Select(x => (byte)(x ^ 0x5A)).ToArray();
        MarketServer Open() => new(MarketSite.Parse($$"""{"list":"{{fake.Root}}/web","files":"{{fake.Root}}/web/files","server":"{{fake.Root}}","key":"public"}""")!, Path.Combine(folder, "market"), Flip, Flip);
        try
        {
            require(MarketSite.Parse("""{"list":"http://example.com/a","files":"https://example.com"}""") is null && MarketSite.Parse("""{"list":"https://me@example.com/a","files":"https://example.com"}""") is null
                && MarketSite.Parse("""{"list":"https://example.com/a","files":"https://example.com/f"}""") is { Open: true, Accounts: false, List: "https://example.com/a/" }, "the marketplace is only reached encrypted");
            require(Environment.GetEnvironmentVariable("LTD_MARKET_SITE") is not null || MarketSite.Current() == MarketSite.Ours, "the launcher goes to the marketplace's own place");

            require(ModFileInstall.Why("recipe.json step 1: \"do\" is one of: place clone, files\n").Contains("Update LTDLauncher") && ModFileInstall.Why("a\nNo room.\n\n") == "No room." && ModFileInstall.Why("").Length > 0, "a mod for a newer SDK says so in plain words");

            // ---- list and pictures
            var server = Open();
            require(await server.ReadList() is null, "no list, no marketplace");
            var mod = Mod("swim", "1.0");
            string Hash(byte[] b) => Convert.ToHexStringLower(SHA256.HashData(b));
            void Shop(string file, string hash, long size) => fake.Web["catalogue.json"] = Encoding.UTF8.GetBytes($$"""{"format":1,"featured":["swim"],"mods":[{"id":"swim","name":"Let Mii Swim","category":"Gameplay","version":"1.0","pictures":["pictures/swim/1.png"],"size":{{size}},"likes":4,"ai":true,"file":"{{file}}","sha256":"{{hash}}"}]}""");
            Shop(fake.Root + "/web/files/swim.ltdlmod", Hash(mod), mod.Length);
            fake.Web["files/swim.ltdlmod"] = mod;
            fake.Web["pictures/swim/1.png"] = [1, 2, 3];
            var list = await server.ReadList();
            require(list is { Mods: [{ Id: "swim", Likes: 4, Ai: true }] }, "the list comes from the web");
            await server.FetchPicture("pictures/swim/1.png");
            await server.FetchPicture("pictures/../../away.png");
            require(list!.Picture("pictures/swim/1.png")?.Length == 3, "and its pictures, next to it");
            var good = fake.Web["catalogue.json"];
            fake.Web["catalogue.json"] = "<html>"u8.ToArray();
            require((await server.ReadList())?.Mods.Count == 1, "a broken list does not replace a good one");
            fake.Down = true;
            require((await server.ReadList())?.Mods.Count == 1, "without internet the last list is shown");
            fake.Down = false; fake.Web["catalogue.json"] = good;
            fake.Web["catalogue.json"] = """{"format":1,"mods":[]}"""u8.ToArray();
            require((await server.ReadList())?.Mods.Count == 0 && !File.Exists(Path.Combine(folder, "market", "list", "pictures", "swim", "1.png")), "pictures of mods that are gone are cleared away");

            // ---- downloads
            var swim = list.Mods[0];
            var got = await server.Download(swim);
            require(File.ReadAllBytes(got).SequenceEqual(mod), "a mod is downloaded whole");
            File.Delete(got);
            int Left() => Directory.GetFiles(Path.GetTempPath(), "ltdl-market-*.ltdlmod").Length;
            int before = Left();
            require((await Said(() => server.Download(swim with { Sha256 = new string('0', 64) })))!.Contains("not the one in the list"), "a swapped file is thrown away");
            require((await Said(() => server.Download(swim with { Size = mod.Length - 1 })))!.Contains("not the one in the list"), "so is a longer one");
            require((await Said(() => server.Download(swim with { File = "https://example.com/swim.ltdlmod" })))!.Contains("cannot be downloaded from here")
                && (await Said(() => server.Download(swim with { File = fake.Root + "/web/files/../x" })))!.Contains("cannot be downloaded from here"), "downloads only come from the marketplace's own place");
            require((await Said(() => server.Download(swim with { File = fake.Root + "/web/files/none" })))!.Contains("404") && Left() == before, "a missing file is said, and nothing stays behind");

            // ---- signing in
            require((await Said(() => server.MyUploads()))!.Contains("Sign in first"), "uploads need an account");
            using var browser = new HttpClient();
            string shown = "";
            void Browse(string address, string end)
            {
                var q = System.Web.HttpUtility.ParseQueryString(new Uri(address).Query);
                fake.Challenge = q["code_challenge"]!;
                var back = q["redirect_to"]!;
                require(back.StartsWith("http://localhost:478") && q["code_challenge_method"] == "s256" && !address.Contains("verifier"), "the browser gets a question without the secret in it");
                _ = Task.Run(async () =>
                {
                    var stray = await browser.GetAsync(new Uri(new Uri(back), "/signed-in/guess?code=evil"));
                    shown = (int)stray.StatusCode + " " + await browser.GetStringAsync(back + end);
                });
            }
            require((await Said(() => server.SignIn(a => Browse(a, "?error=access_denied&error_description=You+said+no"))))!.Contains("You said no") && server.Login is null, "saying no in the browser is understood");
            require(await Said(() => server.SignIn(a => Browse(a, "?code=the%20code"))) is null && server.Login is { Name: "Mochi", UserId: User }, "signing in works");
            for (int i = 0; i < 40 && !shown.Contains("You are signed in"); i++) await Task.Delay(50);
            require(shown.StartsWith("404") && shown.Contains("You are signed in"), "a visitor with the wrong address gets nothing, the browser is told it worked");
            var kept = File.ReadAllBytes(Path.Combine(folder, "market", "login.bin"));
            require(!Encoding.UTF8.GetString(kept).Contains("a1") && !Encoding.UTF8.GetString(kept).Contains("Mochi"), "the sign-in is not kept readable");
            using (var stop = new CancellationTokenSource(200))
            {
                bool stopped = false;
                try { await server.SignIn(_ => { }, stop: stop.Token); } catch (OperationCanceledException) { stopped = true; }
                require(stopped, "signing in can be stopped");
            }
            server.Dispose(); server = Open();
            require(server.Login?.Name == "Mochi", "the launcher remembers who is signed in");

            // ---- uploads
            string file = Path.Combine(folder, "swim.ltdlmod"), png = Path.Combine(folder, "a.png"), fakePng = Path.Combine(folder, "b.png");
            File.WriteAllBytes(file, mod);
            File.WriteAllBytes(png, [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 1, 2]);
            File.WriteAllText(fakePng, "not a picture");
            var offer = new MarketOffer(file, "Let Mii Swim", "Into the sea", "Long text", "Gameplay", [png, png], Ai: true);
            string? Wrong(MarketOffer o) => MarketServer.Problem(o, out _);
            File.WriteAllBytes(Path.Combine(folder, "dash.ltdlmod"), Mod("swim", "1-0"));
            require(Wrong(offer) is null && Wrong(offer with { File = "" })!.Contains("mod file") && Wrong(offer with { File = png })!.Contains(".ltdlmod") && Wrong(offer with { Name = " " })!.Contains("name")
                && Wrong(offer with { Short = new string('x', 141) })!.Contains("140") && Wrong(offer with { Category = "Holidays" })!.Contains("category") && Wrong(offer with { Pictures = [] })!.Contains("picture")
                && Wrong(offer with { Pictures = [fakePng] })!.Contains("b.png") && Wrong(offer with { File = Path.Combine(folder, "dash.ltdlmod") })!.Contains("version"), "mistakes are said before anything is sent");
            await server.Upload(offer);
            var sent = fake.Uploads.Single();
            require((string)sent["mod_id"]! == "swim" && (string)sent["version"]! == "1.0" && (bool)sent["code"]! && (bool)sent["ai"]! && (long)sent["size"]! == mod.Length && (string)sent["sha256"]! == Hash(mod), "an upload says what the file itself says");
            require(fake.Room.Count == 3 && fake.Room.Keys.All(k => k.StartsWith(User + "/")) && System.Text.RegularExpressions.Regex.IsMatch((string)sent["file"]!, "^" + User + @"/[0-9a-f-]{36}/[a-z0-9-]+\.(ltdlmod|png|jpg)$"), "its files are in the maker's own folder, named as the database wants them");
            fake.NoRow = true;
            require((await Said(() => server.Upload(offer)))!.Contains("five mods waiting") && fake.Room.Count == 3, "an upload the server refuses leaves no files behind");
            fake.NoRow = false;
            var mine = await server.MyUploads();
            require(mine is [{ Name: "Let Mii Swim", Status: "waiting", Pictures.Length: 2, Ai: true }], "makers see their uploads");

            // ---- likes, and the sign-in renewing itself
            await server.Like("swim", true);
            require((await server.MyLikes()).SetEquals(["swim"]), "likes are kept");
            await server.Like("swim", false);
            require((await server.MyLikes()).Count == 0, "and can be taken back");
            fake.Lasts = 60;
            await server.SignIn(a => Browse(a, "?code=the%20code"));
            fake.Lasts = 3600; int renewed = fake.Renewed;
            await Task.WhenAll(server.MyLikes(), server.MyUploads(), server.IsAdmin(), server.MyLikes());
            require(fake.Renewed == renewed + 1, "four questions at once renew the sign-in only once");

            // ---- yes or no
            require(!await server.IsAdmin() && (await Said(() => server.Decide(mine[0], true, "")))!.Contains("Only for admins"), "nobody approves mods but an admin");
            fake.Admin = true;
            var waiting = await server.Waiting();
            require(waiting is [{ Author: "Mochi" }] && (await server.WaitingFile(waiting[0].File)).SequenceEqual(mod), "an admin sees who made it and can open the file");
            await server.Decide(waiting[0], false, "Please add a picture of the sea.");
            require((await server.Waiting()).Count == 0 && (await server.MyUploads())[0] is { Status: "rejected", Note: "Please add a picture of the sea." }, "a no comes with its reason");
            await server.TakeBack((await server.MyUploads())[0]);
            require(fake.Uploads.Count == 0 && fake.Room.Count == 0, "taking back an upload takes its files along");

            fake.Odd = true;
            require((await Said(() => server.SignIn(a => Browse(a, "?code=the%20code"))))!.Contains("odd answer"), "an odd answer to signing in is no crash");
            fake.Odd = false;

            // ---- signed out from elsewhere, and signing out
            fake.Lasts = 60; await server.SignIn(a => Browse(a, "?code=the%20code")); fake.Refresh = "changed";
            require((await Said(() => server.MyUploads()))!.Contains("signed out") && server.Login is null && !File.Exists(Path.Combine(folder, "market", "login.bin")), "a sign-in that ended elsewhere is forgotten");
            fake.Lasts = 3600; await server.SignIn(a => Browse(a, "?code=the%20code")); fake.Down = true;
            require((await Said(() => server.MyUploads()))!.Length > 0 && server.Login is not null, "no internet does not sign anybody out");
            await server.SignOut();
            require(server.Login is null && !File.Exists(Path.Combine(folder, "market", "login.bin")), "signing out always works on this PC");
            server.Dispose();
        }
        finally { Directory.Delete(folder, true); }
        Console.WriteLine("Marketplace web side: all checks above passed");
    }
}
