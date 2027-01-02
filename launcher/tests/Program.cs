using System.Diagnostics;
using LTDLauncher;

if (args is ["--mod-fixture"])
{
    var target = Environment.GetEnvironmentVariable("TOMO_MODS")!;
    File.WriteAllText(Environment.GetEnvironmentVariable("LTD_TEST_MARKER")!,
        string.Join(",", Directory.GetDirectories(target).Select(Path.GetFileName).Order()));
    return;
}
if (args is ["--test-child"])
{
    File.WriteAllText(Environment.GetEnvironmentVariable("LTD_TEST_MARKER")!, Environment.CurrentDirectory);
    return;
}
var root = Path.Combine(AppContext.BaseDirectory, "smoke-" + Guid.NewGuid().ToString("N"));
Directory.CreateDirectory(root);
var settings = Path.Combine(root, "config", "profile.json");
var mods = Path.Combine(root, "mods");
Directory.CreateDirectory(Path.Combine(mods, "hello-island", "romfs"));
Directory.CreateDirectory(Path.Combine(mods, "code-example"));
File.WriteAllText(Path.Combine(mods, "code-example", "plugin.dll"), "not executable, fixture only");

// "market" runs only the marketplace's web side
if (args.Contains("market")) { await MarketTests.Run(Require); return; }

void Require(bool condition, string label)
{
    if (!condition) throw new InvalidOperationException("FAIL: " + label);
    Console.WriteLine("PASS: " + label);
}

var profile = new LaunchProfile(Environment.ProcessPath, mods);
Require(LauncherCore.ReadProfile(settings) == new LaunchProfile(), "empty profile");
LauncherCore.WriteProfile(settings, profile);
Require(LauncherCore.ReadProfile(settings) == profile, "saved profile round trip");
LauncherCore.WriteProfile(settings, profile with { ModsFolder = null });
Require(LauncherCore.ReadProfile(settings) == (profile with { ModsFolder = null }), "atomic profile replacement");
Require(LauncherCore.GetModsPath(new LaunchProfile(profile.Executable)) ==
    Path.Combine(Path.GetDirectoryName(profile.Executable!)!, "mods"), "default mods path beside executable");
Require(LauncherCore.GetModsPath(new LaunchProfile(Path.Combine(root, "Tomodachi Life.exe"))) ==
    Path.Combine(root, "build", "mods"), "native release mods path");
Require(!LauncherCore.CanLaunch(new LaunchProfile(Path.Combine(root, "missing.exe"))), "missing executable blocked");
Require(!LauncherCore.CanLaunch(new LaunchProfile("relative.exe")), "relative executable blocked");
Require(!LauncherCore.CanLaunch(new LaunchProfile(@"\\example.invalid\test.exe")), "UNC rejected without access");
var cards = LauncherCore.ScanMods(mods);
Require(cards.Count == 2 && cards[0] == new ModCard("code-example", "Code plugin") &&
    cards[1] == new ModCard("hello-island", "Asset files"), "mod folders discovered read-only in sorted order");
var launch = LauncherCore.BuildLaunch(profile);
Require(!launch.UseShellExecute && launch.FileName == profile.Executable &&
    launch.WorkingDirectory == Path.GetDirectoryName(profile.Executable!), "exact EXE and working directory");
var marker = Path.Combine(root, "child.txt");
launch.Environment["LTD_TEST_MARKER"] = marker;
launch.ArgumentList.Add("--test-child");
using var child = Process.Start(launch) ?? throw new InvalidOperationException("child not started");
Require(child.WaitForExit(10000) && child.ExitCode == 0 &&
    File.ReadAllText(marker).Equals(launch.WorkingDirectory, StringComparison.OrdinalIgnoreCase), "real fixture process launched successfully");

var projectRoot = Path.Combine(root, "Project with spaces");
var nativeRoot = Path.Combine(projectRoot, "native-test");
var launcherBin = Path.Combine(projectRoot, "launcher", "bin", "Release");
Directory.CreateDirectory(launcherBin);
Directory.CreateDirectory(nativeRoot);
var native = NativeProject.Discover(launcherBin);
Require(native is not null && native.Root == nativeRoot, "find project from built launcher location");
Require(native!.ReadyVersion() is null && native.Inspect().Detail.Contains("tools are missing"),
    "native runtime readiness explains missing tools");
foreach (var file in new[] { native.Interpreter, native.Script, native.GameExecutable,
    Path.Combine(native.Work, "tomodachi_game.dll"), Path.Combine(native.Work, "SDL3.dll"),
    Path.Combine(native.Build, "binaries", "1.0.0", "main.elf") })
{
    Directory.CreateDirectory(Path.GetDirectoryName(file)!);
    File.WriteAllText(file, "placeholder");
}
File.WriteAllText(Path.Combine(native.Build,"state.json"), "{\"game_version\":\"1.0.0\"}");
Require(native.ReadyVersion() == "1.0.0", "native runtime readiness accepts exact fixture contract");
var statePath = Path.Combine(native.Build,"state.json");
File.WriteAllText(statePath, "{\"game_version\":\"1.0.9\"}");
Require(native.Inspect() is { Version: null } unsupported && unsupported.Detail.Contains("not supported"),
    "unsupported project version names its blocker instead of silently guessing");
File.WriteAllText(statePath, "{bad json");
Require(native.Inspect() is { Version: null } broken && broken.Detail.Contains("Could not read"),
    "malformed project version record gives a readable blocker");
File.WriteAllText(statePath, "{\"game_version\":\"1.0.0\"}");
var nativeStart = native.BuildStartInfo();
Require(nativeStart.FileName == native.Interpreter && !nativeStart.UseShellExecute &&
    nativeStart.ArgumentList.SequenceEqual(new[] { native.Script, "--direct", "--build", native.Build,
        "--userdata", native.Profile, "--seconds", "0", "--env", "SSBU_RENDERER=vk", "--env", "SSBU_PREPARE=0", "--env", "SSBU_SHOW=1", "--env", "SSBU_MENU=0" }),
    "native wrapper uses exact argv and isolated profile with spaces");
Require(nativeStart.Environment["TOMO_MODS"] == native.EmptyMods &&
    native.EmptyMods.StartsWith(native.Root + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase),
    "native wrapper explicitly disables default game mod folder");

var manager = new ProjectMods(projectRoot);
Require(manager.ReadSelection().Length == 0, "new project has no saved mod choices");
void Package(string dir, string id, string game, string kind, string entry)
{
    var path = Path.Combine(manager.Source, dir);
    Directory.CreateDirectory(path);
    File.WriteAllText(Path.Combine(path, "mod.json"),
        System.Text.Json.JsonSerializer.Serialize(new {id, name = dir, version = "0.1.0", gameVersion = game, kind, entryPoint = entry}));
    if (kind == "native") File.WriteAllText(Path.Combine(path, "plugin.dll"), "fake DLL for fixture only");
    else
    {
        Directory.CreateDirectory(Path.Combine(path, "romfs", "npc"));
        File.WriteAllText(Path.Combine(path, "romfs", "npc", "fixture.dat"), "fictional game file");
    }
}
void Reject(Action action, string label)
{
    try { action(); }
    catch (InvalidOperationException) { Require(true,label); return; }
    throw new InvalidOperationException("FAIL: " + label);
}
Package("Code fixture","demo.code","1.0.0","native","plugin.dll");
Package("Asset fixture","demo.assets","1.0.0","romfs","romfs");
Package("Other version","demo.incompatible","1.0.4","native","plugin.dll");
Package("Unsafe id","../bad","1.0.0","native","plugin.dll");
Require(manager.Scan() is { Available.Count: 3, Rejected: 1 } catalog &&
        catalog.Issues[0].Package == "Unsafe id", "unsafe manifest is identified without printing its local path");
manager.WriteSelection(["demo.code","demo.assets"]);
Require(manager.ReadSelection().SequenceEqual(new[] {"demo.assets","demo.code"}), "per-project mod choices persist");
File.WriteAllText(manager.Selection, "{bad json");
var recovery = manager.RestoreSelection();
Require(recovery.Unreadable && recovery.Ids.Length == 0 && manager.Scan().Available.Count == 3,
    "corrupt saved choices recover safely without hiding valid packages");
manager.WriteSelection(["demo.code","demo.assets"]);
{   // v0.3.3: a mod's settings (the same cases as in sdk-tools/test_formats.py)
    var own = ModSettings.Parse("""{"settings":[{"id":"weather","type":"multi","name":"Weather","options":["Rain","Snow","Fog"],"default":["Fog","Snow"]},{"id":"when","type":"choice","options":["Day","Night"]},{"id":"amount","type":"slider","min":-5,"max":10,"step":4,"default":3},{"id":"sound","type":"toggle","default":true},{"id":"sky","type":"color","default":"#8fb8d8"},{"id":"say","type":"text","max":5,"default":"Hi"}]}""")!;
    var none = new Dictionary<string, string>();
    Require(ModSettings.ValuesText(own, none) == "weather=Snow|Fog\nwhen=Day\namount=3\nsound=on\nsky=#8FB8D8\nsay=Hi\n" && own[0].Name == "Weather" && own[1].Name == "when", "mod settings: the defaults, in the author's words");
    Require(ModSettings.ValuesText(own, new Dictionary<string, string> { ["weather"] = "Fog|Rain", ["when"] = "Never", ["amount"] = "99", ["sound"] = "off", ["sky"] = "#zz0000", ["say"] = " a\nb=c|d " }) == "weather=Rain|Fog\nwhen=Day\namount=10\nsound=off\nsky=#8FB8D8\nsay=a b=c\n", "mod settings: a choice that does not fit gives the default, one text stays one line");
    string[] bad = ["""{"settings":[]}""",
        """{"settings":[{"id":"a b","type":"toggle"}]}""",
        """{"settings":[{"id":"a","type":"toggle"},{"id":"A","type":"toggle"}]}""",
        """{"settings":[{"id":"a","type":"wheel"}]}""",
        """{"settings":[{"id":"a","type":"choice","options":["x"]}]}""",
        """{"settings":[{"id":"a","type":"choice","options":["x","y"],"default":"z"}]}""",
        """{"settings":[{"id":"a","type":"multi","options":["x|y"]}]}""",
        """{"settings":[{"id":"a","type":"slider","min":5,"max":5}]}""",
        """{"settings":[{"id":"a","type":"slider","min":0,"max":10,"step":3,"default":4}]}""",
        """{"settings":[{"id":"a","type":"slider","max":1.5}]}""",
        """{"settings":[{"id":"a","type":"text","max":3,"default":"long"}]}""",
        """{"settings":[{"id":"a","type":"color","default":"red"}]}""",
        """{"settings":[{"id":"a","type":"toggle","default":"yes"}]}""",
        """[1]""",
        """nope"""];
    Require(bad.All(b => ModSettings.Parse(b) is null), "mod settings: wrong files are refused");
    var code = manager.Scan().Available.Single(m => m.Manifest.Id == "demo.code");
    File.WriteAllText(Path.Combine(code.Folder, "settings.json"), """{"settings":[{"id":"weather","type":"multi","name":"Weather","options":["Rain","Snow","Fog"],"default":["Fog","Snow"]},{"id":"when","type":"choice","options":["Day","Night"]},{"id":"amount","type":"slider","min":-5,"max":10,"step":4,"default":3},{"id":"sound","type":"toggle","default":true},{"id":"sky","type":"color","default":"#8fb8d8"},{"id":"say","type":"text","max":5,"default":"Hi"}]}""");
    var fromFolder = ModSettings.Of(code.Folder);
    ModSettings.Write(manager.Data, "demo.code", fromFolder, new Dictionary<string, string> { ["weather"] = "", ["amount"] = "7" });
    Require(ModSettings.Read(manager.Data, "demo.code", fromFolder) is var kept && kept["weather"] == "" && kept["amount"] == "7" && kept["say"] == "Hi", "mod settings: the player's choices are kept outside the mod's folder");
    using (var stage = manager.Stage(["demo.code"], "1.0.0"))
        Require(File.ReadAllText(Path.Combine(stage.Mods, "demo.code", "ltd-settings.txt")).StartsWith("weather=\nwhen=Day\namount=7\n"), "mod settings: a visit gives them to the mod");
    File.WriteAllText(Path.Combine(manager.Data, "mod-settings", "demo.code.json"), "[broken");
    Require(ModSettings.Read(manager.Data, "demo.code", fromFolder)["weather"] == "Snow|Fog", "mod settings: a damaged file gives the defaults");
    File.WriteAllText(Path.Combine(code.Folder, "settings.json"), "{\"speed\": 3}");
    using (var stage = manager.Stage(["demo.code"], "1.0.0"))
        Require(ModSettings.Of(code.Folder).Count == 0 && !File.Exists(Path.Combine(stage.Mods, "demo.code", "ltd-settings.txt")) && File.Exists(Path.Combine(stage.Mods, "demo.code", "settings.json")), "a settings.json of a mod's own kind is left alone");
    File.Delete(Path.Combine(code.Folder, "settings.json"));
}
string fixtureStage;
string fixtureSave;
using (var stage = manager.Stage(["demo.code","demo.assets"],"1.0.0"))
{
    fixtureStage = stage.Mods;
    fixtureSave = stage.Save;
    Require(!Directory.Exists(stage.Save), "staging before consent does not create a modded save directory");
    Directory.CreateDirectory(stage.Save); // the native wrapper does this after confirmation
    Require(Directory.GetDirectories(stage.Mods).Length == 2 &&
        File.Exists(Path.Combine(stage.Mods,"demo.code","plugin.dll")) &&
        File.Exists(Path.Combine(stage.Mods,"demo.assets","romfs","npc","fixture.dat")) &&
        !File.Exists(Path.Combine(stage.Mods,"demo.code","mod.json")), "only selected runtime payload staged");
    var modLaunch = native.BuildStartInfo(stage.Mods,stage.Save);
    Require(modLaunch.Environment["TOMO_MODS"] == stage.Mods &&
        modLaunch.ArgumentList[5] == stage.Save && stage.Save != native.Profile, "modded launch args use isolated set and a separate save");
    Require(manager.SaveFolder("1.0.0", stage.Packages.Reverse()) == stage.Save, "the UI finds the same modded save as staging, in any order");
    {
        var profiles = new Profiles(native);
        Require(profiles.Names().Count == 0 && native.Profile == profiles.Legacy, "with no profiles the pre-profile island folder is used");
        var legacySave = Path.Combine(profiles.Legacy, "save");
        Directory.CreateDirectory(legacySave);
        foreach (var f in new[] { "Map.sav", "Mii.sav", "Player.sav" }) File.WriteAllText(Path.Combine(legacySave, f), "old " + f);
        profiles.EnsureOne();
        Require(profiles.Names().SequenceEqual(new[] { "Island" }) && native.Profile == profiles.PathOf("Island")
            && File.ReadAllText(Path.Combine(native.Profile, "save", "Mii.sav")) == "old Mii.sav" && File.Exists(Path.Combine(legacySave, "Mii.sav")),
            "first start: the old island becomes the profile Island (a copy; the old folder stays)");
        var import = Path.Combine(root, "import-fixture", "save");
        Directory.CreateDirectory(Path.Combine(import, "Ugc"));
        foreach (var f in new[] { "Map.sav", "Mii.sav", "Player.sav", Path.Combine("Ugc", "UgcFood000.canvas.zs") }) File.WriteAllText(Path.Combine(import, f), f);
        Require(Profiles.FindSave(Path.Combine(root, "launcher")) is null, "a folder without the three save files is not a save");
        profiles.Import("SecondIsland", Path.Combine(root, "import-fixture"));
        Require(File.ReadAllText(Path.Combine(profiles.PathOf("SecondIsland"), "save", "Ugc", "UgcFood000.canvas.zs")) == Path.Combine("Ugc", "UgcFood000.canvas.zs")
            && native.Profile == profiles.PathOf("Island"), "importing copies the whole save (Ugc too) into a new profile, without switching by itself");
        profiles.SetActive("secondisland");
        Require(native.Profile == profiles.PathOf("SecondIsland") && native.BuildStartInfo().ArgumentList[5] == profiles.PathOf("SecondIsland"),
            "the chosen profile is the save every visit uses");
        bool refused(Action a) { try { a(); return false; } catch (InvalidOperationException) { return true; } }
        Require(refused(() => profiles.Create("SECONDISLAND")) && refused(() => profiles.Create("../x")) && refused(() => profiles.Create("a.")) && refused(() => profiles.Import("Other", Path.Combine(root, "launcher"))),
            "duplicate or unsafe profile names and folders without a save are refused");
        profiles.Create("Fresh");
        Require(Directory.Exists(Path.Combine(profiles.PathOf("Fresh"), "save")) && !Profiles.HasIsland(profiles.PathOf("Fresh")), "a new profile is empty: the game starts a new island");
        string? last = null;
        for (int i = 0; i < 7; i++)
        {
            var b = Path.Combine(profiles.PathOf("SecondIsland"), "save-backups", $"before-mods-2026010{i}-000000");
            Directory.CreateDirectory(b);
        }
        last = profiles.BackupBeforeMods(profiles.PathOf("SecondIsland"));
        var kept = Directory.GetDirectories(Path.Combine(profiles.PathOf("SecondIsland"), "save-backups"), "before-mods-*");
        Require(last is not null && File.ReadAllText(Path.Combine(last, "Mii.sav")) == "Mii.sav" && kept.Length == 5 && kept.Contains(last),
            "a visit with mods backs the profile up first and keeps the last 5 backups");
        Require(profiles.BackupBeforeMods(profiles.PathOf("Fresh")) is null, "an empty profile has nothing to back up");
    }
    // Exercise the real process hop with the same environment, using our own fixture only.
    modLaunch.FileName = Environment.ProcessPath!;
    modLaunch.WorkingDirectory = root;
    modLaunch.ArgumentList.Clear();
    modLaunch.ArgumentList.Add("--mod-fixture");
    var report = Path.Combine(root,"mod-fixture.txt");
    modLaunch.Environment["LTD_TEST_MARKER"] = report;
    using var fixture = Process.Start(modLaunch) ?? throw new InvalidOperationException("No fixture process");
    Require(fixture.WaitForExit(10000) && fixture.ExitCode == 0 && File.ReadAllText(report) == "demo.assets,demo.code",
        "actual child process sees only selected TOMO_MODS folders");
}
Require(!Directory.Exists(fixtureStage) && Directory.Exists(fixtureSave), "session payload released without deleting save");
using (var next = manager.Stage(["demo.assets","demo.code"],"1.0.0"))
    Require(next.Save == fixtureSave, "same ordered mod set reuses only its isolated save");
Reject(() => manager.Stage(["demo.incompatible"],"1.0.0"),"wrong game version cannot stage");
Reject(() => manager.Stage(["../bad"],"1.0.0"),"traversal choice cannot stage");
Package("Clashing asset","demo.clash","1.0.0","romfs","romfs");
Reject(() => manager.Stage(["demo.assets","demo.clash"],"1.0.0"),"overlapping ROMFS files cannot stage silently");

Require(LauncherCore.UsesProject(new LaunchProfile()) &&
        !LauncherCore.UsesProject(new LaunchProfile(Environment.ProcessPath)),
    "existing single-executable profiles retain their old default behavior");
var selectedProject = new LaunchProfile(Environment.ProcessPath, SelectedBuild: "project");
LauncherCore.WriteProfile(settings, selectedProject);
Require(LauncherCore.ReadProfile(settings) == selectedProject && LauncherCore.UsesProject(selectedProject),
    "explicit project selection persists without discarding the external build");
Require(!LauncherCore.UsesProject(selectedProject with { SelectedBuild = "external" }),
    "external selection is explicit and reversible");

Package("Empty source","demo.empty","1.0.0","romfs","romfs");
File.Delete(Path.Combine(manager.Source,"Empty source","romfs","npc","fixture.dat"));
Reject(() => manager.Stage(["demo.empty"],"1.0.0"),"empty ROMFS package cannot create a misleading modded launch");
Package("Empty native","demo.emptycode","1.0.0","native","plugin.dll");
File.WriteAllBytes(Path.Combine(manager.Source,"Empty native","plugin.dll"),[]);
Require(manager.Scan().Issues.Any(x => x.Package=="Empty native" && x.Issue.Contains("empty")),
    "zero-length native plug-in diagnosed at discovery");

var hookFolder = NativeBridgeGate.PackageDirectory(projectRoot);
Directory.CreateDirectory(hookFolder);
var hookManifest = Path.Combine(hookFolder,"mod.json");
var hookDll = Path.Combine(hookFolder,"plugin.dll");
File.WriteAllText(hookManifest,"""{"id":"LTDSDKMenuFocus","name":"LTDSDK Menu Focus Observer","version":"0.1.0","gameVersion":"1.0.0","kind":"native","entryPoint":"plugin.dll"}""");
File.WriteAllText(hookDll,"no executable hook bytes, synthetic QA only");
string Sha(string p) => Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(File.ReadAllBytes(p))).ToLowerInvariant();
var fixtureHead = "b7ba15075e7303f79b2f941f09d30003f49aa80c";
var git = Path.Combine(native.Upstream,".git");
Directory.CreateDirectory(git);
File.WriteAllText(Path.Combine(git,"HEAD"), fixtureHead);
var trustFolder = Path.Combine(projectRoot,"sdk-native");
Directory.CreateDirectory(trustFolder);
var trustPath = Path.Combine(trustFolder,"local-trust.json");
var gameDll = Path.Combine(native.Work,"tomodachi_game.dll");
const string GK = "LTDSDK_PREFLIGHT_GAME_SHA256";
const string RK = "LTDSDK_PREFLIGHT_RUNTIME_SHA256";
var pin = new NativeBridgeGate.ReviewPin(Sha(hookManifest),Sha(hookDll),Sha(gameDll),
    Sha(native.GameExecutable),fixtureHead,"1.0.0");
void Trust(string rev) => File.WriteAllText(trustPath,System.Text.Json.JsonSerializer.Serialize(new {
    schema=1,version="1.0.0",runtime_commit=rev,game_sha256=pin.GameHash,runtime_sha256=pin.RuntimeHash }));
Trust(fixtureHead);
Dictionary<string,string?> Inherited() => new() { ["ltDsdk_preflight_game_sha256"]="stale", [RK]="stale", ["UNRELATED"]="keep" };
var stripped = Inherited();
NativeBridgeGate.RemoveInherited(stripped);
Require(stripped.Count == 1 && stripped["UNRELATED"] == "keep", "preflight keys are stripped case-insensitively, without removing unrelated vars");
Environment.SetEnvironmentVariable(GK,"fixture-inherited");
Environment.SetEnvironmentVariable(RK,"fixture-inherited");
try
{
    var stockBridge = native.BuildStartInfo();
    var externalBridge = LauncherCore.BuildLaunch(profile);
    Require(!stockBridge.Environment.ContainsKey(GK) && !stockBridge.Environment.ContainsKey(RK) &&
            !externalBridge.Environment.ContainsKey(GK) && !externalBridge.Environment.ContainsKey(RK),
        "stock and external child builders strip inherited preflight keys");
}
finally
{
    Environment.SetEnvironmentVariable(GK,null);
    Environment.SetEnvironmentVariable(RK,null);
}
using (var unrelated = manager.Stage(["demo.code"],"1.0.0"))
{
    var unrelatedEnv=Inherited();
    NativeBridgeGate.ApplyPinned(native,unrelated,unrelatedEnv,pin);
    Require(unrelatedEnv.Count==1 && unrelatedEnv.ContainsKey("UNRELATED"),"unreviewed native mod receives no preflight values");
}
using (var one = manager.Stage(["LTDSDKMenuFocus"],"1.0.0"))
{
    Require(one.NativeTitles.SequenceEqual(new[]{"LTDSDK Menu Focus Observer"}),
        "reviewed menu hook is a native mod requiring explicit consent");
    var env = Inherited();
    NativeBridgeGate.ApplyPinned(native,one,env,pin);
    Require(env.Count==3 && env[GK]==pin.GameHash && env[RK]==pin.RuntimeHash,
        "only the exact synthetic reviewed package gets the two verified digest values");
    File.WriteAllText(gameDll,"modified fixture DLL");
    Reject(() => NativeBridgeGate.ApplyPinned(native,one,env,pin),"changed compiled game DLL blocks the hook");
    Require(!env.ContainsKey(GK) && !env.ContainsKey(RK),"gate failure leaves no stale preflight values");
    File.WriteAllText(gameDll,"placeholder");
    Trust(new string('0',40));
    Reject(() => NativeBridgeGate.ApplyPinned(native,one,env,pin),"wrong local trust revision blocks the hook");
    Trust(fixtureHead);
    File.WriteAllText(Path.Combine(git,"HEAD"),"ref: refs/heads/other");
    Reject(() => NativeBridgeGate.ApplyPinned(native,one,env,pin),"unknown source revision blocks the hook");
    File.WriteAllText(Path.Combine(git,"HEAD"),fixtureHead);
    File.AppendAllText(Path.Combine(one.Mods,"LTDSDKMenuFocus","plugin.dll"),"modified after staging");
    Reject(() => NativeBridgeGate.ApplyPinned(native,one,env,pin),"tampered staged hook DLL cannot run");
}
using (var multiple = manager.Stage(["LTDSDKMenuFocus","demo.code"],"1.0.0"))
    Reject(() => NativeBridgeGate.ApplyPinned(native,multiple,Inherited(),pin),"preflight is never shared with another native plugin");

using(var staged = manager.Stage(["LTDSDKMenuFocus"],"1.0.0"))
using(var alternateStage = manager.Stage(["LTDSDKMenuFocus"],"1.0.0"))
{
    Dictionary<string,string?> EnvFor(ModStage s) => new() {["TOMO_MODS"]=s.Mods};
    var no = new NativeConsentAttempt(native,staged);
    Require(!no.RecordDialog(NativeConsentClick.No,false,false), "explicit No cannot authorize native launch");
    Reject(() => no.AuthorizeFixture(native,staged,EnvFor(staged),pin), "spawn guard blocks No");
    var closed = new NativeConsentAttempt(native,staged);
    Require(!closed.RecordDialog(NativeConsentClick.None,false,null), "closed or missing dialog cannot authorize native launch");
    Reject(() => closed.AuthorizeFixture(native,staged,EnvFor(staged),pin), "spawn guard blocks closed dialog");
    var offscreen = new NativeConsentAttempt(native,staged);
    Require(!offscreen.RecordDialog(NativeConsentClick.Yes,false,null), "hidden affirmative callback cannot authorize native launch");
    Reject(() => offscreen.AuthorizeFixture(native,staged,EnvFor(staged),pin), "spawn guard blocks unverified affirmative callback");
    var approved = new NativeConsentAttempt(native,staged);
    Require(approved.RecordDialog(NativeConsentClick.Yes,true,true), "fresh active Yes and true modal result authorize the original attempt");
    Reject(() => approved.AuthorizeFixture(native,alternateStage,EnvFor(alternateStage),pin), "approval cannot be reused for a different staged payload");
    var badEnvironment = EnvFor(alternateStage);
    Reject(() => approved.AuthorizeFixture(native,staged,badEnvironment,pin), "different runtime mod folder cannot use the approval");
    var verifiedEnv = EnvFor(staged);
    approved.AuthorizeFixture(native,staged,verifiedEnv,pin);
    Require(verifiedEnv[GK]==pin.GameHash && verifiedEnv[RK]==pin.RuntimeHash,
        "exact fresh approval plus matching synthetic preflight reaches the spawn boundary");
    Reject(() => approved.AuthorizeFixture(native,staged,EnvFor(staged),pin), "single-use approval cannot dispatch twice");
    var journal = Directory.GetFiles(Path.Combine(manager.Data,"native-consent"),"*.json")
        .Select(File.ReadAllText).ToArray();
    Require(journal.Length==4 && journal.Any(s=>s.Contains("\"decision\":\"explicit-no\"")) &&
        journal.Any(s=>s.Contains("\"decision\":\"not-confirmed\"")) &&
        journal.Any(s=>s.Contains("\"decision\":\"explicit-yes\"") && s.Contains("\"dispatchAuthorized\":true") &&
            s.Contains("\"preflight\":\"matched\"")) &&
        journal.All(s=>!s.Contains("LTDSDKMenuFocus") && !s.Contains("fixture.dll")),
        "local approval records capture denied and allowed attempts without package names or paths");
}

var framingFolder = NativeBridgeGate.PackageDirectory(projectRoot, NativeBridgeGate.FramingId);
Directory.CreateDirectory(framingFolder);
var framingManifest = Path.Combine(framingFolder,"mod.json");
var framingDll = Path.Combine(framingFolder,"plugin.dll");
File.WriteAllText(framingManifest,"""{"id":"LTDSDKMenuFramingDemo","name":"LTDSDK Early Menu Layout Framing Demo","version":"0.1.0","gameVersion":"1.0.0","kind":"native","entryPoint":"plugin.dll"}""");
File.WriteAllText(framingDll,"synthetic framing module; not executable");
var framingPin = pin with {ManifestHash=Sha(framingManifest),PackageHash=Sha(framingDll)};
var flag = NativeBridgeGate.FramingKey;
Environment.SetEnvironmentVariable(flag,"1");
try
{
    Require(!native.BuildStartInfo().Environment.ContainsKey(flag) &&
        !LauncherCore.BuildLaunch(profile).Environment.ContainsKey(flag),
        "stock and external builders strip inherited framing opt-in");
}
finally { Environment.SetEnvironmentVariable(flag,null); }
using (var focus = manager.Stage(["LTDSDKMenuFocus"],"1.0.0"))
{
    var env = Inherited();
    env[flag.ToLowerInvariant()] = "1";
    NativeBridgeGate.ApplyPinned(native,focus,env,pin);
    Require(!env.Keys.Any(k=>k.Equals(flag,StringComparison.OrdinalIgnoreCase)),"focus never receives framing opt-in");
}
Reject(() => manager.Stage([NativeBridgeGate.FramingId],"1.0.4"),"framing is not selectable for an incompatible game version");
foreach (var other in new[]{"LTDSDKMenuFocus","demo.code","demo.assets"})
using (var combo = manager.Stage([NativeBridgeGate.FramingId,other],"1.0.0"))
{
    var env = Inherited();
    env[flag] = "1";
    Reject(() => NativeBridgeGate.ApplyPinned(native,combo,env,framingPin),"framing combo blocked: "+other);
    Require(env.Count==1 && env.ContainsKey("UNRELATED"),"blocked combo gets neither preflight nor opt-in");
}
using (var framing = manager.Stage([NativeBridgeGate.FramingId],"1.0.0"))
{
    Dictionary<string,string?> Env() => new() {["TOMO_MODS"]=framing.Mods,[flag]="inherited"};
    var denied = new NativeConsentAttempt(native,framing);
    denied.RecordDialog(NativeConsentClick.No,false,false);
    var refused = Env();
    Reject(() => denied.AuthorizeFixture(native,framing,refused,framingPin),"No blocks framing before dispatch");
    Require(!refused.ContainsKey(flag) && !refused.ContainsKey(GK),"denied framing gets no opt-in");
    var approved = new NativeConsentAttempt(native,framing);
    approved.RecordDialog(NativeConsentClick.Yes,true,true);
    var exact = Env();
    approved.AuthorizeFixture(native,framing,exact,framingPin);
    Require(exact[flag]=="1" && exact[GK]==pin.GameHash && exact[RK]==pin.RuntimeHash,
        "fresh Yes plus exact synthetic framing preflight is the only route to opt-in");
    var tampered = new NativeConsentAttempt(native,framing);
    tampered.RecordDialog(NativeConsentClick.Yes,true,true);
    File.AppendAllText(framingManifest," ");
    var bad = Env();
    Reject(() => tampered.AuthorizeFixture(native,framing,bad,framingPin),"changed framing manifest blocks dispatch after fresh Yes");
    Require(!bad.ContainsKey(flag) && !bad.ContainsKey(GK),"tampered framing gets no opt-in");
}

// ---------------------------------------------------------------- v0.6.0: game settings, session report, fixed host
{
    var ini = Path.Combine(root, "cfg", "graphics.ini");
    Directory.CreateDirectory(Path.GetDirectoryName(ini)!);
    File.WriteAllText(ini, "; comment kept\r\nwindow = windowed\r\n\r\n; vsync = auto | clock\r\nvsync = auto\r\n");
    var gs = new GameSettings(ini);
    Require(gs.Get("window") == "windowed" && gs.Get("vsync") == "auto" && gs.Get("menu") is null, "graphics.ini values read, commented lines ignored");
    gs.Set("vsync", "clock"); gs.Set("menu", "off"); gs.SetSize("1920x1080");
    var text = File.ReadAllText(ini);
    Require(text.Contains("; comment kept") && text.Contains("; vsync = auto | clock") && text.Contains("vsync = clock") && text.Contains("menu = off")
        && text.Contains("width = 1920") && text.Contains("height = 1080") && !text.Contains("vsync = auto\r\n"),
        "graphics.ini edited in place: comments kept, values replaced, new keys appended");
    Require(new GameSettings(ini).GetSize() == "1920x1080", "window size round trip");
    bool threw = false;
    try { gs.Set("evil", "a\nb"); } catch (ArgumentException) { threw = true; }
    Require(threw && !File.ReadAllText(ini).Contains("evil"), "a value with a line break is refused and nothing is written");
    Require(GameSettings.All.Select(d => d.Key).Distinct().Count() == GameSettings.All.Count
        && GameSettings.All.All(d => d.Kind != "choice" || d.Choices.Any(c => c.Value == d.Default)),
        "every setting has its own key and a default among its choices");
    foreach (var key in new[] { "window", "resolution_scale", "widescreen", "frame_rate", "vsync", "renderer", "volume", "language", "fast_forward", "mouse", "fast_menus" })
        Require(GameSettings.All.Any(d => d.Key == key), "the game's F1 setting is in the launcher: " + key);

    var logs = Path.Combine(root, "logs");
    Directory.CreateDirectory(logs);
    var t0 = DateTime.Now.AddMinutes(-3);
    var clean = Path.Combine(logs, "game_clean.log");
    File.WriteAllLines(clean, new[] { "display: 5000 frames presented", "window closed by the user after 5000 frames", "nvn_vk: shutdown clean: done" });
    var r = SessionReport.Analyze(clean, 0, t0, DateTime.Now, null);
    Require(r.Outcome == SessionOutcome.Clean && r.Details.Any(d => d.Contains("frames shown")), "a clean session is reported as closed normally");
    var froze = Path.Combine(logs, "game_froze.log");
    File.WriteAllLines(froze, new[] { "nvn_vk_watchdog: ======== NO FRAME PRESENTED FOR 1.0 s ========", "nvn_vk_watchdog: ======== NO FRAME PRESENTED FOR 80.3 s ========", "window closed by the user after 100 frames" });
    Require(SessionReport.Analyze(froze, 0, t0, DateTime.Now, null).Outcome == SessionOutcome.Froze, "a stall that never recovered is reported as a freeze");
    var stall = Path.Combine(logs, "game_stall.log");
    File.WriteAllLines(stall, new[] { "nvn_vk_watchdog: ======== NO FRAME PRESENTED FOR 5.0 s ========", "nvn_vk_watchdog: frames reach the window again (the stall lasted between 5.0 and 6.2 s)", "window closed by the user after 100 frames" });
    Require(SessionReport.Analyze(stall, 0, t0, DateTime.Now, null).Outcome == SessionOutcome.Stalls, "a long stall the game recovered from is not called a freeze");
    var rescue = Path.Combine(logs, "game_rescue.log");
    File.WriteAllLines(rescue, new[] { "ltd_vk: pipeline rescue: 0 pipelines sent to the workers from a draw, 0 not ready in time (0 of them finished later), 1 not compiled (this driver's list), 27 draws left out", "window closed by the user after 10 frames" });
    Require(SessionReport.Analyze(rescue, 0, t0, DateTime.Now, null).Details.Any(d => d.StartsWith("AMD fix: 1 known-stuck")), "the AMD fix's work is named in the report");
    var work = Path.Combine(root, "work");
    Directory.CreateDirectory(work);
    File.WriteAllText(Path.Combine(work, "tomodachi_play_crash.txt"), "=== 2026-12-18 06:36:16  HOST EXCEPTION 0xc0000005 at X\r\n");
    var crashed = SessionReport.Analyze(clean, 4, t0, DateTime.Now, work);
    Require(crashed.Outcome == SessionOutcome.Crashed && crashed.Details[0].Contains("HOST EXCEPTION"), "a crash report written during the session is reported as a crash");
    {   // v0.2.0: the file that needs the Visual C++ Runtime, checked before a visit
        var there = Path.Combine(native.Work, GameFiles.Compiler);
        var had = File.Exists(there);
        if (!had) File.WriteAllText(there, "fixture");
        Require(GameFiles.Check(native, _ => 0) == GameFiles.Trouble.None && GameFiles.Check(native, _ => 126) == GameFiles.Trouble.Runtime
            && GameFiles.Check(native, _ => 127) == GameFiles.Trouble.Runtime && GameFiles.Check(native, _ => 193) == GameFiles.Trouble.Damaged, "a missing or old Visual C++ Runtime is told apart from a damaged file");
        if (!had)
        {
            Require(GameFiles.Check(native) == GameFiles.Trouble.Damaged, "a file that is no library is reported as damaged, without a message box of Windows");
            File.Delete(there);
            Require(GameFiles.Check(native, _ => 0) == GameFiles.Trouble.Missing, "a shader compiler that was removed is reported as missing");
            var spare = Path.Combine(native.Build, "runtime", GameFiles.Compiler);
            Directory.CreateDirectory(Path.GetDirectoryName(spare)!);
            File.WriteAllText(spare, "fixture");
            Require(GameFiles.Check(native, _ => 0) == GameFiles.Trouble.None && File.Exists(there), "a removed shader compiler is put back from the runtime package");
            File.Delete(spare); File.Delete(there);
        }
        Require(GameFiles.RuntimeDownload.StartsWith("https://aka.ms/"), "the runtime comes from Microsoft's own address");
    }
    var fatal = Path.Combine(logs, "game_fatal.log");
    File.WriteAllLines(fatal, new[] { "display: window made", "nvn_vk: FATAL: ssbu_glslang.dll cannot be loaded (build_glslang.bat makes it)" });
    var stopped = SessionReport.Analyze(fatal, 3, t0, DateTime.Now, null);
    Require(stopped.Outcome == SessionOutcome.Failed && stopped.Details[0].StartsWith(GameFiles.RuntimeText), "a game without the Visual C++ Runtime is reported in plain words");
    File.WriteAllLines(fatal, new[] { "nvn_vk: FATAL: no Vulkan device" });
    Require(SessionReport.Analyze(fatal, 3, t0, DateTime.Now, null).Details[0] == "no Vulkan device", "any other fatal line of the game comes first in the report");
    Require(!SessionReport.Analyze(fatal, 3, t0, DateTime.Now, null).LostCard, "no card was lost there");
    File.WriteAllLines(fatal, new[] { "display: window made", "nvn_vk: vkQueueSubmit2 failed: VK_ERROR_DEVICE_LOST" });
    Require(SessionReport.Analyze(fatal, 5, t0, DateTime.Now, null) is { LostCard: true, Outcome: SessionOutcome.Failed }, "a lost graphics card is noticed (then an NVIDIA card gets OpenGL)");
    Require(GraphicsCards.Ids().Any(id => id.Contains("VEN_")), "the PC's graphics cards can be listed");
    Require(SessionReport.FindLog(logs, t0) is not null && SessionReport.FindLog(logs, DateTime.Now.AddMinutes(5)) is null, "the session's own log is found by its time");
}
{
    var fixes = new FixesHost(native);
    Require(!fixes.Available, "no fixed host: the AMD fixes are offered only where it is built");
    Directory.CreateDirectory(Path.GetDirectoryName(fixes.Source)!);
    File.WriteAllBytes(fixes.Source, new byte[1_100_000]);      // a placeholder of the fixed host (never started)
    var stockBefore = File.ReadAllText(native.GameExecutable);
    fixes.Deploy();
    Require(File.Exists(fixes.Deployed) && File.ReadAllText(native.GameExecutable) == stockBefore && fixes.Deployed != native.GameExecutable,
        "deploying the fixed host adds tomodachi_fixes.exe beside the stock exe and never touches it");
    if (fixes.Available)
    {
        var (fx, log) = fixes.BuildStartInfo();
        Require(fx.Environment["LTD_VK_PIPE_RESCUE"] == "1" && fx.Environment["LTD_VK_BC3_SUBST"] == "1" && fx.Environment["SSBU_RENDERER"] == "vk"
            && fx.Environment["TOMO_MODS"] == native.EmptyMods && fx.WorkingDirectory == native.Work && fx.Arguments.Contains(FixesHost.ExeName)
            && log.StartsWith(Path.Combine(native.Build, "logs")), "fixed-host start: fixes on, same work folder and stock mods folder, its own log (nothing launched)");
        Require(!fx.Environment.ContainsKey("LTD_QA_REPLAY_TAIL") && !fx.Environment.ContainsKey("SSBU_SEQ"), "the fixed-host start carries no test input");
        Require(fx.Environment["SSBU_MENU"] == "0", "the fixed-host start turns the in-game F1 page and its start-up card off");
        Require(fx.Arguments.Contains("\"" + fixes.Deployed + "\"") && fx.Arguments.StartsWith("/d /s /c \"\""), "the fixed-host command line quotes a project path with spaces for cmd.exe");
    }
    else Console.WriteLine("SKIP: the fixed host is not built on this PC");
    var stock = native.BuildStartInfo();
    Require(stock.ArgumentList.Contains("SSBU_MENU=0"), "normal starts turn the F1 page off (buttons are changed on the Controls page)");
    {   // v0.3: the Controls page's program and what it reads from it
        var pad = PadLink.Prepare(native, fixes, gameRunning: false); var busy = PadLink.Prepare(native, fixes, gameRunning: true);
        Require(File.Exists(pad.FileName) && Path.GetFileName(pad.FileName) == "tomodachi_pads.exe" && pad.WorkingDirectory == native.Work && pad.ArgumentList.SequenceEqual(new[] { "--pad-serve" })
            && pad.Environment["SSBU_CONFIG"] == native.ControllersIni && !pad.Environment.ContainsKey("SSBU_SWITCH2") && busy.Environment["SSBU_SWITCH2"] == "0",
            "Controls page: a program of its own name, the game's controllers.ini, and a running game keeps its Switch 2 controller (nothing launched)");
        var link = new PadLink();
        Require(link.Take("nn::pad: log line") is null && link.Take("@pads\t2") is null && link.Take("@pad\t0\t0\tswitch\tPro Controller\t-1") is null
            && link.Take("@pad\t3\t1\txbox\tXbox Controller\t-1") is { What: "pads" } && link.Pads.Count == 2 && link.Pads[1] == new PadLink.Pad(3, 1, "xbox", "Xbox Controller"), "Controls page: the list of controllers is complete before it is shown");
        Require(link.Take("@map\t3\t0\t0\tB") is null && link.Take("@map\t3\t8\t1\tLT or Up") is null && link.Take("@map\t3\t99\t1\tx") is null && link.Take("@mapend\t3") is { What: "map" }
            && link.Maps[3][0] == new PadLink.Binding("B", false) && link.Maps[3][8] == new PadLink.Binding("LT or Up", true), "Controls page: which button does what, and which were changed");
        Require(link.Take("@state\t3\t101\t32767\t0\t-32767\t16384") is { What: "state" } && link.States[3].Pressed == 0x101 && link.States[3].LX == 1 && link.States[3].RX == -1 && link.Take("@state\t3\tzz\tx") is not null, "Controls page: pressed buttons and sticks, a broken line does no harm");
        Require(link.Take("@key\t0\tENTER / SPACE") is null && link.Take("@keyend") is { What: "keys" } && link.Keys[0] == "ENTER / SPACE", "Controls page: the keys");
        Require(link.Take("@pads\t0") is { What: "pads" } && link.Pads.Count == 0 && link.Maps.Count == 0 && link.States.Count == 0, "Controls page: an unplugged controller is forgotten");
        Require(PadLink.ConnectText("switch2", "paired", "Joy-Con 2 (L)")!.StartsWith("Joy-Con 2 (L) is connected!") && PadLink.ConnectText("switch2", "off", "") is null && PadLink.ConnectText("pair", "stopped", "") is null, "Controls page: what connecting tells");
        Require(PadLink.GameKey(0xA1) == 0x10 && PadLink.GameKey(0xA2) == 0x11 && PadLink.GameKey(0x41) == 0x41, "Controls page: both Shift keys are one key for the game");
    }
    Require(!stock.Environment.ContainsKey("LTD_VK_PIPE_RESCUE") && !stock.Environment.ContainsKey("LTD_VK_BC3_SUBST"), "a normal start never carries the fixes");
}
{
    // v0.6.1: resource size tables of several mods are merged (largest entry wins) instead of refusing the shared path.
    byte[] Table(params (uint Crc, uint Size)[] entries)
    {
        var ms = new MemoryStream(); var w = new BinaryWriter(ms);
        w.Write(System.Text.Encoding.ASCII.GetBytes("RESTBL")); w.Write(1u); w.Write(160u); w.Write((uint)entries.Length); w.Write(1u);
        foreach (var (c, s) in entries.OrderBy(e => e.Crc)) { w.Write(c); w.Write(s); }
        var name = new byte[160]; System.Text.Encoding.UTF8.GetBytes("Collide/Name.bin").CopyTo(name, 0); w.Write(name); w.Write(entries.Length == 3 ? 900u : 500u);
        w.Flush(); return SizeTable.WriteRawZstd(ms.ToArray());
    }
    void TablePackage(string id, string file, byte[] table)
    {
        Package(id, id, "1.0.0", "romfs", "romfs");
        var romfs = Path.Combine(manager.Source, id, "romfs");
        File.Move(Path.Combine(romfs, "npc", "fixture.dat"), Path.Combine(romfs, "npc", file));
        var t = Path.Combine(romfs, SizeTable.RomfsPath);
        Directory.CreateDirectory(Path.GetDirectoryName(t)!);
        File.WriteAllBytes(t, table);
    }
    TablePackage("demo.tableA", "a.dat", Table((1, 100), (2, 700), (3, 50)));
    TablePackage("demo.tableB", "b.dat", Table((1, 300), (2, 200)));
    Require(SizeTable.ReadRawZstd(SizeTable.WriteRawZstd(new byte[300_000])).Length == 300_000 && SizeTable.ReadRawZstd(SizeTable.WriteRawZstd([])).Length == 0,
        "uncompressed zstd frames round-trip, over several blocks and empty");
    using (var both = manager.Stage(["demo.tableA", "demo.tableB"], "1.0.0"))
    {
        var a = SizeTable.ReadRawZstd(File.ReadAllBytes(Path.Combine(both.Mods, "demo.tableA", "romfs", SizeTable.RomfsPath)));
        var b = File.ReadAllBytes(Path.Combine(both.Mods, "demo.tableB", "romfs", SizeTable.RomfsPath));
        uint U(int at) => BitConverter.ToUInt32(a, at);
        Require(U(14) == 3 && U(22) == 1 && U(26) == 300 && U(30) == 2 && U(34) == 700 && U(38) == 3 && U(42) == 50 && U(46 + 160) == 900
            && SizeTable.ReadRawZstd(b).SequenceEqual(a), "two mods' size tables merge: every entry takes the largest size, both copies identical");
        Require(File.Exists(Path.Combine(both.Mods, "demo.tableA", "romfs", "npc", "a.dat")) && File.Exists(Path.Combine(both.Mods, "demo.tableB", "romfs", "npc", "b.dat")),
            "mods sharing only the size table still stage all their own files");
    }
    using (var one = manager.Stage(["demo.tableB"], "1.0.0"))
        Require(File.ReadAllBytes(Path.Combine(one.Mods, "demo.tableB", "romfs", SizeTable.RomfsPath)).SequenceEqual(Table((1, 300), (2, 200))),
            "a single mod's size table is staged unchanged");
    var compressed = Table((1, 1));
    compressed[9] = (byte)(compressed[9] | 4);                    // block type 2: compressed
    File.WriteAllBytes(Path.Combine(manager.Source, "demo.tableB", "romfs", SizeTable.RomfsPath), compressed);
    Reject(() => manager.Stage(["demo.tableA", "demo.tableB"], "1.0.0"), "a compressed size table that would need merging is refused with a hint");
    Reject(() => manager.Stage(["demo.tableA", "demo.clash", "demo.assets"], "1.0.0"), "other overlapping files are still refused");
    var fixtures = Environment.GetEnvironmentVariable("LTD_TABLE_FIXTURES");
    if (!string.IsNullOrEmpty(fixtures))
    {
        var parts = fixtures.Split('|');
        File.WriteAllBytes(parts[^1], SizeTable.Merge(parts[..^1].Select(File.ReadAllBytes).ToArray()));
        Console.WriteLine("PASS: merged " + (parts.Length - 1) + " real size tables into " + parts[^1]);
    }
    foreach (var id in new[] { "demo.tableA", "demo.tableB" }) Directory.Delete(Path.Combine(manager.Source, id), true);
}
{   // v0.2.0: the mods an island was visited with, asked about when one of them is off
    var island = Directory.CreateTempSubdirectory("ltd-visited-").FullName;
    LocalMod Mod(string id, string extra)
    {
        var dir = Path.Combine(manager.Source, id);
        Directory.CreateDirectory(Path.Combine(dir, "romfs"));
        File.WriteAllText(Path.Combine(dir, "romfs", "a.txt"), "x");
        File.WriteAllText(Path.Combine(dir, "mod.json"), "{\"id\":\"" + id + "\",\"name\":\"" + id + " name\",\"version\":\"0.1.0\",\"gameVersion\":\"1.0.0\",\"kind\":\"romfs\",\"entryPoint\":\"romfs\"" + extra + "}");
        var found = manager.Scan().Available.Single(m => m.Manifest.Id == id);
        Directory.Delete(dir, true);
        return found;
    }
    var hat = Mod("demo.hat", ",\"clothes\":[{\"key\":\"ClothHeadwearMine\",\"index\":1100,\"colors\":2,\"give\":3}]");
    var words = Mod("demo.words", "");
    Require(hat.Manifest.Clothes is [{ Key: "ClothHeadwearMine", Index: 1100, Colors: 2, Give: 3 }] && ProjectMods.ClothesOf([hat, words]).Count == 1, "a mod's clothes are read from mod.json");
    Require(VisitMemory.Missing(island, []).Count == 0, "a new island asks nothing");
    VisitMemory.Remember(island, [hat, words]);
    Require(VisitMemory.Missing(island, ["demo.hat", "DEMO.WORDS"]).Count == 0, "nothing is asked with the same mods on");
    Require(VisitMemory.Missing(island, ["demo.words"]) is [{ Id: "demo.hat", Name: "demo.hat name", Clothes: true, Places: false }], "a mod that is off now is asked about, with what it means");
    Require(VisitMemory.Outcome([new("a", "A", true, false)]).Contains("for good") && !VisitMemory.Outcome([new("a", "A", false, true)]).Contains("for good")
        && VisitMemory.Outcome([new("a", "A", false, false)]).Contains("normal game"), "only buildings are said to be lost for good");
    VisitMemory.Remember(island, []);
    Require(VisitMemory.Read(island) is [{ Id: "demo.hat" }], "after a visit without them, only mods that left something on the island are still asked about");
    VisitMemory.Forget(island, ["Demo.Hat"]);
    Require(VisitMemory.Missing(island, []).Count == 0 && !File.Exists(Path.Combine(island, "visited-with.json")), "\"don't ask again\" is kept");
    VisitMemory.Remember(island, [hat]);
    Require(VisitMemory.Missing(island, []).Count == 1, "a visit with the mod starts the asking again");
    VisitMemory.Forget(island, ["demo.hat"]);
    const string eyeParts = ",\"parts\":[{\"key\":\"EyeMine\",\"type\":\"Eye\",\"index\":151}]";
    LocalMod eyes = Mod("demo.eyes", eyeParts), same = Mod("demo.same", eyeParts.Replace("EyeMine", "EyeTheirs")), nose = Mod("demo.nose", eyeParts.Replace("Eye", "Nose"));
    Require(eyes.Manifest.Parts is [{ Key: "EyeMine", Type: "Eye", Index: 151 }], "a mod's Mii parts are read from mod.json");
    ProjectMods.CheckParts([eyes, nose, hat]);
    var twice = "";
    try { ProjectMods.CheckParts([eyes, same]); } catch (Exception e) { twice = e.Message; }
    Require(twice.Contains("demo.eyes name") && twice.Contains("demo.same name"), "two mods with a part of the same type and number cannot be on together, and both are named: " + twice);
    VisitMemory.Remember(island, [eyes]);
    Require(VisitMemory.Missing(island, []) is [{ Id: "demo.eyes", Parts: true, Clothes: false, Places: false }] gone && VisitMemory.Outcome(gone).Contains("for good"), "a mod with Mii parts that is off is asked about: they are lost for good");
    VisitMemory.Remember(island, []);
    Require(VisitMemory.Read(island) is [{ Id: "demo.eyes", Parts: true }], "and it is asked again until the player says otherwise");
    var shop = Mod("demo.shop", ",\"unlocks\":[{\"key\":\"ObjSDKFountain\",\"like\":\"ObjDrinkingFountain\"}]");
    Require(VisitMemory.KeyHash("ObjSDKFountain") == 0xe3f02f80, "the save's number for a key");
    Require(VisitMemory.OnIsland(island, [hat, shop, words]).Count == 0, "an island without a save has no mod buildings");
    Directory.CreateDirectory(Path.Combine(island, "save"));
    File.WriteAllBytes(Path.Combine(island, "save", "Map.sav"), [1, 0, 0, 0, .. BitConverter.GetBytes(0xe3f02f80u), 9]);
    Require(VisitMemory.OnIsland(island, [hat, shop, words]) is [{ Id: "demo.shop", Places: true, Clothes: false }], "a mod's building is found in the save itself");
    File.WriteAllBytes(Path.Combine(island, "save", "Map.sav"), [1, 0, 0, 0, 2, 0, 0, 0]);
    Require(VisitMemory.OnIsland(island, [shop]).Count == 0, "a mod whose buildings are gone is not named");
    foreach (var bad in new[] { "{", "[]", "null", "{\"mods\":null}", "{\"mods\":[null,{\"id\":\"\"},{\"name\":\"x\"},{\"id\":\"a\",\"name\":\"x\\u0007\"}]}" })
    {
        File.WriteAllText(Path.Combine(island, "visited-with.json"), bad);
        Require(VisitMemory.Missing(island, []).Count == 0, "a damaged list of visits is ignored: " + bad);
    }
    Directory.Delete(island, true);
}
Console.WriteLine("mods of earlier visits: all checks above passed");
{   // v0.9: mods declare unlocks; profiles refuse mods on request, list backups and restore them
    var dir = Path.Combine(manager.Source, "demo.unlocks");
    Directory.CreateDirectory(Path.Combine(dir, "romfs"));
    File.WriteAllText(Path.Combine(dir, "romfs", "u.dat"), "fixture");
    string M(string unlocks) => "{\"id\":\"demo.unlocks\",\"name\":\"Unlocks fixture\",\"version\":\"0.1.0\",\"gameVersion\":\"1.0.0\",\"kind\":\"romfs\",\"entryPoint\":\"romfs\"" + unlocks + "}";
    File.WriteAllText(Path.Combine(dir, "mod.json"), M(",\"unlocks\":[{\"key\":\"ObjMine\",\"like\":\"ObjDrinkingFountain\"}]"));
    var mine = manager.Scan().Available.Single(m => m.Manifest.Id == "demo.unlocks");
    Require(mine.Manifest.Unlocks is [{ Key: "ObjMine", Like: "ObjDrinkingFountain" }] && ProjectMods.UnlocksOf([mine]).Count == 1, "a mod's unlocks are read from mod.json");
    File.WriteAllText(Path.Combine(dir, "mod.json"), M(",\"unlocks\":[{\"key\":\"../x\",\"like\":\"ObjA\"}]"));
    Require(manager.Scan().Issues.Any(i => i.Issue.Contains("unlocks")), "an unsafe unlock key rejects the package");
    var other = mine with { Manifest = mine.Manifest with { Id = "demo.other", Name = "Other" } };
    Reject(() => ProjectMods.UnlocksOf([mine, other]), "two mods adding the same key are refused");
    Directory.Delete(dir, true);

    var profiles = new Profiles(native);
    var p = profiles.PathOf("SecondIsland");
    Require(!Profiles.NoMods(p), "profiles allow mods by default");
    Profiles.SetNoMods(p, true);
    Require(Profiles.NoMods(p), "a profile can refuse mods");
    Profiles.SetNoMods(p, false);
    File.WriteAllText(Path.Combine(p, "save", "Mii.sav"), "edited");
    var whole = Profiles.Backups(p).First(b => b.WholeSave);
    Directory.CreateDirectory(Path.Combine(p, "save-backups"));
    File.WriteAllText(Path.Combine(p, "save-backups", "Player.sav.20260101-000000"), "player backup");
    Require(Profiles.Backups(p).Any(b => !b.WholeSave && b.Label.StartsWith("Player.sav")), "single-file SDK backups are listed");
    var kept = profiles.Restore(p, whole);
    Require(File.ReadAllText(Path.Combine(p, "save", "Mii.sav")) == File.ReadAllText(Path.Combine(whole.Path, "Mii.sav"))
            && File.ReadAllText(Path.Combine(kept, "Mii.sav")) == "edited", "restoring a whole-save backup keeps the current save first");
    profiles.Restore(p, Profiles.Backups(p).First(b => !b.WholeSave));
    Require(File.ReadAllText(Path.Combine(p, "save", "Player.sav")) == "player backup", "restoring a single-file backup puts that file back");
}
Console.WriteLine("profiles and unlocks: all checks above passed");
{   // v0.11: .ltdlmod files are read without unpacking; code is flagged; other formats are refused
    string Make(string name, string manifest, string recipe, params string[] extra)
    {
        var f = Path.Combine(Path.GetTempPath(), "ltdl-test-" + name + ".ltdlmod");
        if (File.Exists(f)) File.Delete(f);
        using var z = System.IO.Compression.ZipFile.Open(f, System.IO.Compression.ZipArchiveMode.Create);
        void Put(string n, string text) { using var w = new StreamWriter(z.CreateEntry(n).Open()); w.Write(text); }
        Put("mod.json", manifest);
        Put("recipe.json", recipe);
        foreach (var e in extra) Put(e, "x");
        return f;
    }
    const string Ok = "{\"id\":\"t.data\",\"name\":\"Data fixture\",\"version\":\"0.1.0\",\"gameVersion\":\"1.0.0\",\"author\":\"me\",\"ltdlmod\":1}";
    var data = ModFileInstall.Read(Make("data", Ok, "{\"steps\":[{\"do\":\"data build\",\"dir\":\"data\"}]}", "data/x.rows.json"));
    Require(data.Id == "t.data" && data.Author == "me" && !data.HasCode && data.Steps.SequenceEqual(["data build"]), "a data .ltdlmod is read and has no code");
    var code = ModFileInstall.Read(Make("code", Ok, "{\"steps\":[{\"do\":\"code build\"}]}", "code/src/m.c"));
    Require(code.HasCode && ModFileInstall.Describe(code).Contains("CONTAINS CODE"), "a .ltdlmod with code is flagged before install");
    Reject(() => ModFileInstall.Read(Make("old", Ok.Replace("\"ltdlmod\":1", "\"ltdlmod\":9"), "{\"steps\":[]}")), "an unknown .ltdlmod format is refused");
    Reject(() => ModFileInstall.Read(Make("nomanifest", "{}", "{}")), "a file without the ltdlmod marker is refused");
    string Pack(string name, params string[] files)
    {   // v0.3.2: the .zip of a mod page
        var f = Path.Combine(Path.GetTempPath(), "ltdl-test-" + name + ".zip");
        if (File.Exists(f)) File.Delete(f);
        using var z = System.IO.Compression.ZipFile.Open(f, System.IO.Compression.ZipArchiveMode.Create);
        using (var w = new StreamWriter(z.CreateEntry("README.txt").Open())) w.Write("hello");
        for (int i = 0; i < files.Length; i++) System.IO.Compression.ZipFileExtensions.CreateEntryFromFile(z, files[i], $"mods/{i}.ltdlmod");
        return f;
    }
    var one = Make("inzip", Ok, "{\"steps\":[{\"do\":\"data build\",\"dir\":\"data\"}]}", "data/x.rows.json");
    var page = Pack("page", one);
    int before = Directory.GetFiles(Path.GetTempPath(), "ltdl-mod-*").Length;
    Require(ModFileInstall.IsMod(page) && ModFileInstall.Read(page).Id == "t.data", "a mod is read out of the .zip of a mod page");
    Require(ModFileInstall.IsMod(one) && !ModFileInstall.IsMod(Pack("save")) && !ModFileInstall.IsMod(Path.Combine(Path.GetTempPath(), "ltdl-test-none.zip")), "a .zip without a mod stays a save");
    Reject(() => ModFileInstall.Read(Pack("two", one, one)), "a .zip with several mods is refused with a reason");
    Require(Directory.GetFiles(Path.GetTempPath(), "ltdl-mod-*").Length == before, "nothing of the .zip stays in the temp folder");
}
Console.WriteLine(".ltdlmod files: all checks above passed");
{   // v0.12: the first-run setup: the installer's progress lines and the checks before it starts
    var g = new SetupProgress();
    Require(!g.Apply("plain text") && g.Fraction == 0, "an ordinary line is left for the log");
    g.Apply("##ssbu {\"ev\":\"plan\",\"steps\":[{\"id\":\"dump\",\"title\":\"Prepare\",\"est_s\":100},{\"id\":\"compile\",\"title\":\"Compile the game\",\"est_s\":300}]}");
    g.Apply("##ssbu {\"ev\":\"step\",\"id\":\"dump\",\"state\":\"done\",\"secs\":9,\"msg\":\"\"}");
    g.Apply("##ssbu {\"ev\":\"step\",\"id\":\"compile\",\"state\":\"start\",\"secs\":0,\"msg\":\"\"}");
    Require(g.Current == "Compile the game" && Math.Abs(g.Fraction - 0.25) < 0.001, "steps count by their expected time");
    g.Apply("##ssbu {\"ev\":\"progress\",\"id\":\"compile\",\"done\":50,\"total\":100}");
    g.Apply("##ssbu {\"ev\":\"progress\",\"id\":\"compile\",\"done\":10,\"total\":100}");
    Require(Math.Abs(g.Fraction - 0.625) < 0.001, "progress never goes backwards");
    g.Apply("##ssbu {\"ev\":\"step\",\"id\":\"compile\",\"state\":\"done\"}");
    Require(g.Fraction < 1 && g.Finished is null, "not complete until the installer says so");
    Require(g.Apply("##ssbu {broken") && g.Finished is null, "a damaged progress line is ignored");
    g.Apply("##ssbu {\"ev\":\"error\",\"msg\":\"disk full\",\"hint\":\"free some space\"}");
    Require(g.Finished == false && g.Error == "disk full" && g.Hint == "free some space", "an installer error reaches the screen");
    var d = Directory.CreateTempSubdirectory("ltd-setup-").FullName;
    string F(string n, string text) { var f = Path.Combine(d, n); File.WriteAllText(f, text); return f; }
    string nsp = F("game.nsp", "x"), keys = F("prod.keys", "x");
    Require(GameSetup.Check(nsp, keys) is null, "a game file and a keys file are accepted");
    Require(GameSetup.Check(F("game.zip", "x"), keys) is not null && GameSetup.Check(nsp, null) is not null && GameSetup.Check(nsp, F("empty.keys", "")) is not null, "wrong or missing files are refused before anything starts");
    Directory.CreateDirectory(Path.Combine(d, "native-test")); Directory.CreateDirectory(Path.Combine(d, "launcher"));
    var fresh = NativeProject.Discover(Path.Combine(d, "launcher"))!;
    var begin = new GameSetup(fresh).BuildStart(nsp, keys);
    Require(!new GameSetup(fresh).Available && fresh.Inspect().Version is null, "a folder without the setup files does not offer it");
    Require(begin.ArgumentList.Contains(keys) && begin.ArgumentList.Contains(fresh.Build) && !begin.ArgumentList.Contains("--update"), "the installer gets the keys' path, this build folder and no update");
    Directory.Delete(d, true);
}
Console.WriteLine("first-run setup: all checks above passed");

{   // the Discord status, against a stand-in for the Discord app
    var pipeName = "ltd-test-" + Guid.NewGuid().ToString("N") + "-";
    using var app = new System.IO.Pipes.NamedPipeServerStream(pipeName + "0", System.IO.Pipes.PipeDirection.InOut, 1, System.IO.Pipes.PipeTransmissionMode.Byte, System.IO.Pipes.PipeOptions.Asynchronous);
    using var limit = new CancellationTokenSource(10000);
    async Task<(int, string)> Read()
    {
        var head = new byte[8]; await app.ReadExactlyAsync(head, limit.Token);
        var body = new byte[BitConverter.ToInt32(head, 4)]; await app.ReadExactlyAsync(body, limit.Token);
        return (BitConverter.ToInt32(head, 0), System.Text.Encoding.UTF8.GetString(body));
    }
    async Task Write(int kind, string text)
    {
        var body = System.Text.Encoding.UTF8.GetBytes(text);
        await app.WriteAsync(BitConverter.GetBytes(kind).Concat(BitConverter.GetBytes(body.Length)).Concat(body).ToArray(), limit.Token);
    }
    var status = DiscordStatus.Start(3, () => " Party Island ", pipeName, 200);
    await app.WaitForConnectionAsync(limit.Token);
    var (kind, hello) = await Read();
    Require(kind == 0 && hello.Contains("\"client_id\":\"" + DiscordStatus.AppId + "\"") && hello.Contains("\"v\":1"), "Discord is greeted with the launcher's number");
    await Write(3, "{\"a\":1}");
    Require(await Read() is (4, "{\"a\":1}"), "a ping from Discord is answered");
    await Write(1, "{\"cmd\":\"DISPATCH\",\"evt\":\"READY\",\"data\":{}}");
    var (frame, activity) = await Read();
    Require(frame == 1 && activity.Contains("SET_ACTIVITY") && activity.Contains("3 mods") && activity.Contains("\"On Party Island\"") && activity.Contains("\"Download\"") && activity.Contains("gamebanana.com/tools/25569"), "then it gets the status with the number of mods");
    status.Dispose();
    int left = 1;
    try { left = await app.ReadAsync(new byte[1], limit.Token); } catch (IOException) { left = 0; }
    Require(left == 0, "the status goes away when the game closes");
    Require(DiscordStatus.Activity(0, DateTimeOffset.UnixEpoch, 1) is var hidden && hidden.Contains("\"On the island\"") && hidden.Contains("No mods") && DiscordStatus.Activity(1, DateTimeOffset.UnixEpoch, 1).Contains("\"1 mod\""), "no mods and one mod are said right");
}
Console.WriteLine("Discord status: all checks above passed");

// ---- the marketplace's list
{
    var shop = Path.Combine(Path.GetTempPath(), "ltdl-market-" + Guid.NewGuid().ToString("N"));
    Directory.CreateDirectory(Path.Combine(shop, "pictures"));
    try
    {
        Require(Environment.GetEnvironmentVariable("LTD_MARKET") is not null || Market.FromEnvironment() is null, "without a list the marketplace is not open");
        Require(MarketSite.Ours is { Open: true, Accounts: true } ours && MarketSite.Safe(ours.List) && MarketSite.Safe(ours.Files) && MarketSite.Safe(ours.Server) && ours.List.EndsWith('/') && ours.Files.EndsWith('/')
            && ours.Key.StartsWith("sb_publishable_"), "the marketplace's own place, with the public key only");
        Require(Market.Load(shop) is null, "a folder without a list is no marketplace");
        var list = Path.Combine(shop, "catalogue.json");
        foreach (var bad in new[] { "{", "[]", "{\"format\":2,\"mods\":[]}", "{\"format\":1}", "{\"format\":1,\"mods\":{}}" })
        { File.WriteAllText(list, bad); Require(Market.Load(shop) is null, "a broken list is no marketplace: " + bad); }
        File.WriteAllBytes(Path.Combine(shop, "pictures", "a.jpg"), new byte[] { 1, 2, 3 });
        File.WriteAllText(Path.Combine(shop, "secret.txt"), "x");
        File.WriteAllText(list, """
            {"format":1,"preview":true,"featured":["gone","swim"],"mods":[
             {"id":"swim","name":"Let Mii Swim","author":"WeirdMM","category":"gameplay","version":"1.0","short":"Into the sea","about":"One\n\nTwo","pictures":["pictures/a.jpg","../secret.png","C:/a.png","/a.png","pictures/../a.png","secret.txt",5],"size":210000,"downloads":10,"updated":"2027-01-02","code":true},
             {"id":"SWIM","name":"The same again","category":"Miis"},
             {"id":"../evil","name":"No"}, {"id":"noname","category":"Miis"}, 7,
             {"id":"radio","name":"Island\nRadio","author":"Dune","category":"Nonsense","downloads":-4,"size":"big","updated":"soon","short":"Calm music"},
             {"id":"cafe","name":"Corner Café","author":"Clover","category":"Island","downloads":500,"updated":"2026-12-25"}]}
            """);
        var m = Market.Load(shop) ?? throw new Exception("the list is read");
        Require(m.Preview && m.Mods.Select(x => x.Id).SequenceEqual(["swim", "radio", "cafe"]), "mods without a proper id or name, and doubles, are left out");
        var swim = m.Mods[0];
        Require(swim.Category == "Gameplay" && swim.Code && swim.About == "One\n\nTwo" && swim.Updated == new DateOnly(2027, 1, 2), "a mod's texts, category and date are read");
        Require(swim.Pictures.SequenceEqual(["pictures/a.jpg"]), "pictures only from inside the list's own folder");
        Require(m.Picture("pictures/a.jpg")?.Length == 3 && m.Picture("../secret.png") is null && m.Picture("pictures/none.jpg") is null, "only those are opened, and a missing one is no error");
        Require(m.Mods[1] is { Name: "Island Radio", Category: Market.Other, Downloads: 0, Size: 0, Updated: null }, "odd values become harmless ones");
        Require(m.Shelves().SequenceEqual([Market.All, "Island", "Gameplay", Market.Other]), "only categories with mods are shown, in a fixed order");
        Require(m.Window()?.Id == "swim", "the first featured mod that is there stands in the window");
        string Found(string shelf, string words, string order) => string.Join(",", m.Find(shelf, words, order).Select(x => x.Id));
        Require(Found(Market.All, "", "Newest") == "swim,cafe,radio" && Found(Market.All, "", "Most downloaded") == "cafe,swim,radio" && Found(Market.All, "", "Name") == "cafe,radio,swim", "the three orders");
        Require(Found(Market.All, "sea weird", "Newest") == "swim" && Found(Market.All, "CAFÉ", "Newest") == "cafe" && Found("Island", "swim", "Newest") == "", "search looks for every word, in the chosen category");
        Require(Market.SizeText(0) == "" && Market.SizeText(210000) == "210 KB" && Market.SizeText(4200000).EndsWith("MB") && Market.SizeText(59000000) == "59 MB", "sizes are easy to read");
    }
    finally { Directory.Delete(shop, true); }
}
Console.WriteLine("Marketplace list: all checks above passed");
await MarketTests.Run(Require);
