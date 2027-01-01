using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Microsoft.Win32;

namespace LTDLauncher;

public partial class MainWindow : Window
{
    private LaunchProfile profile = new();
    private Process? runningGame;
    private bool projectSelected;
    private NativeProject? project;
    private List<ProjectCard> projectCards = [];
    private string? selectionRoot;
    private string? selectionVersion;
    private bool projectUi;
    private sealed class ProjectCard(LocalMod mod, bool compatible, bool selected, Action onChanged) : INotifyPropertyChanged
    {
        public LocalMod Mod => mod;
        public string Name => mod.Manifest.Name;
        public string ToggleName => "Enable " + Name;
        public bool Compatible => compatible;
        private bool selectedNow = compatible && selected;
        public event PropertyChangedEventHandler? PropertyChanged;
        public bool Selected
        {
            get => selectedNow;
            set
            {
                bool next = compatible && value;
                if (next == selectedNow) return;
                selectedNow = next;
                PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(nameof(Selected)));
                onChanged();
            }
        }
        public Visibility ChoiceVisibility => Visibility.Visible;
        public IReadOnlyList<ModSetting> Settings { get; } = ModSettings.Of(mod.Folder);
        public Visibility GearVisibility => mod.HasCode && Settings.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
        public string GearName => "Settings of " + Name;
        public string Initial => FirstLetter(Name);
        public System.Windows.Media.Brush? Icon { get; } = ModIcon(mod.Folder);
        public string About => mod.Manifest.DescriptionText;
        public Visibility AboutVisibility => About.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
        public string Contents => $"v{mod.Manifest.Version}" + (mod.Manifest.AuthorText is { Length: > 0 } by ? $"  by {by}" : "")
            + "  /  " + (mod.HasCode ? (mod.HasAssets ? "Native code + assets" : "Native code") : "Asset files") + (compatible ? "" : $"  /  Needs game {mod.Manifest.GameVersion}")
            + (NativeBridgeGate.IsFraming(mod.Manifest.Id)
                ? "  /  Makes the first-run date/time layout slightly larger. Other screens stay stock. Not a graphics fix; enable by itself."
                : "");
    }
    private sealed record ExternalCard(string Name, string Contents)
    {
        public bool Selected { get; set; }
        public bool Compatible => false;
        public Visibility ChoiceVisibility => Visibility.Collapsed;
        public string ToggleName => Name;
        public string Initial => FirstLetter(Name);
        public System.Windows.Media.Brush? Icon => null;
        public string About => "";
        public Visibility AboutVisibility => Visibility.Collapsed;
        public Visibility GearVisibility => Visibility.Collapsed;
        public string GearName => Name;
    }
    private static string FirstLetter(string name) => name.Trim() is { Length: > 0 } n ? System.Globalization.StringInfo.GetNextTextElement(n).ToUpperInvariant() : "?";
    /// <summary>v0.3.3: a mod's icon.png (up to 1 MB); null without one, or when it is not a picture.</summary>
    private static System.Windows.Media.Brush? ModIcon(string folder)
    {
        try
        {
            var file = new FileInfo(Path.Combine(folder, "icon.png"));
            if (!file.Exists || file.LinkTarget is not null || file.Length > 1 << 20) return null;
            var picture = new System.Windows.Media.Imaging.BitmapImage();
            picture.BeginInit();
            picture.CacheOption = System.Windows.Media.Imaging.BitmapCacheOption.OnLoad;
            picture.DecodePixelWidth = 156;
            picture.StreamSource = new MemoryStream(File.ReadAllBytes(file.FullName));
            picture.EndInit();
            picture.Freeze();
            var brush = new System.Windows.Media.ImageBrush(picture) { Stretch = System.Windows.Media.Stretch.UniformToFill };
            brush.Freeze();
            return brush;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or NotSupportedException or FormatException or ArgumentException
            or InvalidOperationException or OverflowException or System.Runtime.InteropServices.ExternalException) { return null; }
    }
    private readonly string profilePath = LauncherCore.ProfilePath;
    private readonly bool previewOnly;
    private DispatcherTimer? readinessWatch;
    private NativeProject.BuildCheck? lastBuildCheck;
    private bool lastOccupied;
    // v0.6.0: the game's PC settings, the AMD fixes, the last session's report
    private GameSettings? gameSettings;
    private bool settingsBuilt, loadingSettings;
    private readonly Dictionary<string, FrameworkElement> settingControls = new();
    private readonly Dictionary<string, Border> sectionCards = new();
    private SessionReport? lastReport;

    public MainWindow() : this(false, null) { }

    public MainWindow(bool previewOnly, LaunchProfile? fixtureProfile)
    {
        this.previewOnly = previewOnly;
        look = previewOnly ? new() : FirstLook();
        LookTheme.Apply(look, Application.Current.Resources);     // (before the window reads its first brush)
        InitializeComponent();
        {   // v0.11.1: the title bar shows this build's own version (it said v0.7.0 since 0.7.0: written by hand)
            var v = typeof(MainWindow).Assembly.GetName().Version;
            VersionLabel.Text = v is null ? "" : $"v{v.Major}.{v.Minor}.{v.Build}";
        }
        BuildLookUi();
        BuildSectionButtons();
        BuildControlsUi();
        LoadLocalTheme();
        ApplyGameFont();
        ShowLook(look);
        if (!previewOnly) LoadGameCursor();
        try { profile = fixtureProfile ?? LauncherCore.ReadProfile(profilePath); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException)
        { SetStatus("Could not read the saved profile. Choose a game to create a new one."); }
        projectSelected = LauncherCore.UsesProject(profile);
        ShowPage("play", moveFocus: false);
        Refresh();
        if (!previewOnly) Loaded += async (_, _) =>
        {
            if (readinessWatch is not null) return;
            readinessWatch = new DispatcherTimer { Interval = TimeSpan.FromSeconds(2) };
            readinessWatch.Tick += (_, _) => ObserveRuntime();
            readinessWatch.Start();
            // v0.11: opened with .ltdlmod files (double-click, or dropped on the exe): offer to install them
            var modFiles = Environment.GetCommandLineArgs().Skip(1)
                .Where(a => File.Exists(a) && ModFileInstall.IsMod(a)).ToArray();
            if (modFiles.Length > 0) await InstallModFiles(modFiles);
            StartWalking();
            var given = Environment.GetCommandLineArgs();                 // v0.3.2: an island's own shortcut
            int island = Array.IndexOf(given, "--island");
            if (island > 0 && island + 1 < given.Length) OpenIsland(given[island + 1]);
        };
        if (!previewOnly)
        {
            AllowDrop = true;
            DragOver += ModFiles_DragOver;
            Drop += ModFiles_Drop;
        }
        Closed += (_, _) => { readinessWatch?.Stop(); SaveLook(); };
    }

    private void ObserveRuntime()
    {
        if (!projectSelected || project is null || runningGame is not null) return;
        if (project.Inspect() != lastBuildCheck || project.AlreadyRunning() != lastOccupied) Refresh();
    }

    // ---------------------------------------------------------------- v0.6.2: the themed title bar and the game's pointer
    // ---------------------------------------------------------------- v0.7: Miis
    public sealed record MiiRow(int Slot, string Name, string Detail, string Initial, bool WritesOn, string WriteHint)
    {
        public Visibility CopyVisibility => WritesOn ? Visibility.Visible : Visibility.Collapsed;
        /// <summary>The Mii editor (v0.10) is parked until it is finished: its button shows only with LTD_MII_EDITOR=1.</summary>
        public Visibility EditVisibility => MiiEditorWindow.Enabled ? Visibility.Visible : Visibility.Collapsed;
    }

    private MiiManager? Miis => project is null ? null : new MiiManager(project);

    private void LoadMiiSaves()
    {
        var m = Miis;
        if (m is null) { MiiStatus.Text = "Miis need the project build (Versions)."; return; }
        var saves = m.Saves();
        var previous = (MiiSaveChoice.SelectedItem as MiiSave)?.Profile;
        MiiSaveChoice.ItemsSource = saves;
        MiiSaveChoice.SelectedItem = saves.FirstOrDefault(s => s.Profile == previous) ?? saves.FirstOrDefault();
        if (saves.Count == 0) { MiiList.ItemsSource = null; MiiStatus.Text = "No island save yet: play once to make one."; }
        MiiImportButton.IsEnabled = saves.Count > 0;
    }

    private void MiiSave_Changed(object sender, SelectionChangedEventArgs e) => RefreshMiis();
    private void MiiRefresh_Click(object sender, RoutedEventArgs e) => RefreshMiis();

    private async void RefreshMiis(string? done = null)
    {
        var m = Miis;
        if (m is null || MiiSaveChoice.SelectedItem is not MiiSave save) return;
        MiiStatus.Text = "Reading the save…";
        try
        {
            var miis = await System.Threading.Tasks.Task.Run(() => m.List(save.Profile));
            string hint = MiiManager.WritesEnabled ? "" : "Coming soon: a copied Mii is not yet proven safe to load.";
            MiiList.ItemsSource = miis.Select(x => new MiiRow(x.Slot, x.Name.Length > 0 ? x.Name : "(no name)", $"Slot {x.Slot + 1} of 70",
                (x.Name.Length > 0 ? x.Name[..1] : "?").ToUpperInvariant(), MiiManager.WritesEnabled, hint)).ToArray();
            MiiStatus.Text = done ?? (miis.Count == 0 ? "No Miis on this island yet." : $"{miis.Count} Mii(s) on this island, {70 - miis.Count} free.");
        }
        catch (Exception ex) when (ex is InvalidOperationException or IOException or JsonException or System.ComponentModel.Win32Exception)
        { MiiStatus.Text = "Could not read the Miis: " + ex.Message; MiiList.ItemsSource = null; }
    }

    private void MiiExport_Click(object sender, RoutedEventArgs e)
    {
        if (Miis is not { } m || sender is not FrameworkElement { Tag: MiiRow row } || MiiSaveChoice.SelectedItem is not MiiSave save) return;
        var dialog = new Microsoft.Win32.SaveFileDialog { Title = "Export a Mii", FileName = Safe(row.Name) + ".ltdmii", Filter = "LTDLauncher Mii (*.ltdmii)|*.ltdmii|ShareMii file (*.ltd)|*.ltd" };
        if (dialog.ShowDialog(this) != true) return;
        try { m.Export(save.Profile, row.Slot, dialog.FileName); MiiStatus.Text = $"Exported {row.Name} to {dialog.FileName}"; }
        catch (InvalidOperationException ex) { MiiStatus.Text = "Export failed: " + ex.Message; }
    }

    private void MiiDuplicate_Click(object sender, RoutedEventArgs e)
    {
        if (Miis is not { } m || sender is not FrameworkElement { Tag: MiiRow row } || MiiSaveChoice.SelectedItem is not MiiSave save || !MiiManager.WritesEnabled) return;
        if (project?.AlreadyRunning() == true) { MiiStatus.Text = "Close the game first."; return; }
        try { MiiStatus.Text = m.Duplicate(save.Profile, row.Slot).Split('\n').Last(); RefreshMiis(); }
        catch (InvalidOperationException ex) { MiiStatus.Text = "Duplicate failed: " + ex.Message; }
    }

    private async void MiiEditLook_Click(object sender, RoutedEventArgs e)
    {
        if (!MiiEditorWindow.Enabled || Miis is not { } m || sender is not FrameworkElement { Tag: MiiRow row } || MiiSaveChoice.SelectedItem is not MiiSave save) return;
        if (project?.AlreadyRunning() == true || runningGame is not null) { MiiStatus.Text = "Close the game first: it would overwrite the change."; return; }
        try
        {
            bool first = !File.Exists(Path.Combine(m.EditorFolder, "mii-editor.json"));
            MiiStatus.Text = first ? "Preparing the Mii editor: taking the part icons from your game files (the first time only, about a minute)..." : "Opening the Mii editor...";
            var editor = await System.Threading.Tasks.Task.Run(() => m.EditorData());
            var look = await System.Threading.Tasks.Task.Run(() => m.Look(save.Profile, row.Slot));
            var window = new MiiEditorWindow(this, row.Name, editor.RootElement, Path.Combine(m.EditorFolder, "icons"), look,
                changes => m.SetLook(save.Profile, row.Slot, changes));
            MiiStatus.Text = "";
            if (window.ShowDialog() == true) { MiiStatus.Text = $"Saved {row.Name}'s new look. The save was backed up first (Open backups)."; RefreshMiis(); }
        }
        catch (Exception ex) when (ex is InvalidOperationException or IOException or JsonException)
        {
            MiiStatus.Text = "The Mii editor could not open: " + ex.Message.Split('\n').Last();
        }
    }

    private void MiiBackups_Click(object sender, RoutedEventArgs e)
    {
        if (MiiSaveChoice.SelectedItem is not MiiSave save) return;
        var dir = Path.Combine(save.Profile, "save-backups");
        Directory.CreateDirectory(dir);
        OpenPath(dir, true);
    }

    private static string Safe(string name) => string.Concat(name.Select(c => Path.GetInvalidFileNameChars().Contains(c) ? '_' : c)).Trim() is { Length: > 0 } s ? s : "Mii";

    private void Minimize_Click(object sender, RoutedEventArgs e) => WindowState = WindowState.Minimized;
    private void Maximize_Click(object sender, RoutedEventArgs e) =>
        WindowState = WindowState == WindowState.Maximized ? WindowState.Normal : WindowState.Maximized;
    private void Close_Click(object sender, RoutedEventArgs e) => Close();

    private void Window_StateChanged(object? sender, EventArgs e)
    {
        bool max = WindowState == WindowState.Maximized;
        Frame.Margin = max ? new Thickness(7) : new Thickness(0);      // a frameless maximised window reaches past the screen edge
        MaxButton.Content = max ? "\uE923" : "\uE922";
        MaxButton.ToolTip = max ? "Restore" : "Maximise";
        WatchBackdrop();
    }

    private static string? ThemeFolder()
    {
        var native = NativeProject.Discover(AppContext.BaseDirectory);
        return native is null ? null : Path.Combine(native.ProjectRoot, "launcher", "local-theme");
    }

    private void ApplyGameFont()
    {
        var theme = ThemeFolder();
        var font = theme is null ? null : GameFont.Load(theme);
        gameFont = font;
        if (theme is not null) Backdrop.UsePattern(theme);
    }

    private void LoadGameCursor()
    {
        var native = NativeProject.Discover(AppContext.BaseDirectory);
        if (native is null) return;
        var theme = Path.Combine(native.ProjectRoot, "launcher", "local-theme");
        System.Threading.Tasks.Task.Run(() =>
        {
            bool font = GameFont.Load(theme) is null && GameFont.Extract(native, theme);
            bool pattern = !File.Exists(Path.Combine(theme, MenuPattern.FileName)) && MenuPattern.Extract(native, theme);
            if (font || pattern) Dispatcher.BeginInvoke(() => { ApplyGameFont(); ShowLook(look); });
            if (!File.Exists(Path.Combine(theme, MenuPattern.LogoName)) && MenuPattern.ExtractLogo(native, theme)) Dispatcher.BeginInvoke(LoadLocalTheme);
            if (!GameCursor.Extract(native, theme)) return;
            Dispatcher.BeginInvoke(() =>
            {
                var cursor = GameCursor.Load(theme);
                if (cursor is null) return;
                gamePointer = cursor;
                ShowLook(look);
            });
        });
    }

    private void LoadLocalTheme()
    {
        var native = NativeProject.Discover(AppContext.BaseDirectory);
        if (native is null) return;
        var theme = Path.Combine(native.ProjectRoot, "launcher", "local-theme");
        if (!Directory.Exists(theme) || (File.GetAttributes(theme) & FileAttributes.ReparsePoint) != 0) return;
        var logo = ReadThemeImage(Path.Combine(theme, MenuPattern.LogoName), 3_000_000);
        var scene = ReadThemeImage(Path.Combine(theme, "island.jpg"), 8_000_000);
        if (logo is not null)
        {
            GameLogo.Source = logo;
            GameLogo.Visibility = Visibility.Visible;
            FallbackLogo.Visibility = Visibility.Collapsed;
        }
        if (scene is not null)
        {
            HeroImage.Source = scene;
            HeroImage.Visibility = HeroCaption.Visibility = Visibility.Visible;
        }
    }

    private static BitmapImage? ReadThemeImage(string path, long maxBytes)
    {
        try
        {
            var info = new FileInfo(path);
            if (!info.Exists || info.Length <= 0 || info.Length > maxBytes ||
                (info.Attributes & FileAttributes.ReparsePoint) != 0) return null;
            using var stream = info.OpenRead();
            var image = new BitmapImage();
            image.BeginInit();
            image.StreamSource = stream;
            image.CacheOption = BitmapCacheOption.OnLoad;
            image.DecodePixelWidth = 1680;
            image.EndInit();
            image.Freeze();
            return image;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or NotSupportedException or ArgumentException or FormatException or System.Runtime.InteropServices.COMException)
        {
            return null;
        }
    }

    private void SetStatus(string message)
    {
        Status.Text = message;
        SessionLog.Items.Insert(0, $"{DateTime.Now:HH:mm:ss}   {message}");
        if (SessionLog.Items.Count > 30) SessionLog.Items.RemoveAt(30);
    }

    private void Refresh()
    {
        project = NativeProject.Discover(AppContext.BaseDirectory);
        var buildStatus = project?.Inspect();
        var version = buildStatus?.Version;
        lastBuildCheck = buildStatus;
        lastOccupied = !previewOnly && projectSelected && project is not null && project.AlreadyRunning();
        var hasProject = projectSelected && project is not null;
        bool externalReady = LauncherCore.CanLaunch(profile);
        bool busy = runningGame is not null;
        WatchBackdrop();
        projectUi = hasProject;
        ChooseExe.IsEnabled = !busy;
        UseProject.IsEnabled = version is not null && !projectSelected && !busy;
        UseExternal.IsEnabled = externalReady && projectSelected && !busy;
        UseProject.Content = projectSelected ? "Selected" : "Use project build";
        UseExternal.Content = projectSelected ? "Use this build" : "Selected";
        ProjectModControls.Visibility = hasProject ? Visibility.Visible : Visibility.Collapsed;
        ProjectModControls.IsEnabled = !busy;
        ProfileRow.Visibility = ProjectModControls.Visibility;
        ProfileRow.IsEnabled = !busy;
        if (hasProject) LoadProfiles();
        Cards.IsEnabled = !busy;
        ExternalModsFolder.IsEnabled = externalReady && !busy;
        ResetModsFolder.IsEnabled = !busy && profile.ModsFolder is not null;
        ExternalModsHint.Text = !externalReady ? "Choose an external build on Versions first."
            : profile.ModsFolder is null ? "Preview uses the default mods folder next to the external build."
            : "Using a custom preview folder. Reset only clears the launcher choice.";
        bool ready = projectSelected ? version is not null : externalReady;
        Visit.IsEnabled = ready && !busy && !lastOccupied;
        Visit.Content = busy || lastOccupied ? "Island open..." : "Visit Island";      // v0.11.1: greyed until the game is closed
        if (NeedsSetup) Visit.IsEnabled = true;        // v0.12: no finished build yet: the button starts the setup
        ProjectVersionCard.SetResourceReference(Border.BackgroundProperty, projectSelected ? "Picked" : "Cream");
        ExternalVersionCard.SetResourceReference(Border.BackgroundProperty, projectSelected ? "Cream" : "Picked");
        string externalName = profile.Executable is null ? "No executable chosen" : Path.GetFileName(profile.Executable);
        string nativeDetail = version is null
            ? "Not ready. The project runtime is missing or incomplete."
            : $"Game {version} - Native Windows build - Vulkan";
        ProjectVersionInfo.Text = (projectSelected ? "Active - " : "") + nativeDetail;
        ExternalVersionInfo.Text = (projectSelected ? "" : "Active - ") + (externalReady
            ? externalName + " - Game version not checked by launcher"
            : profile.Executable is null ? "No compatible build selected yet." : externalName + " - File not available");
        GamePath.Text = projectSelected ? "Project build / " + nativeDetail : "External build / " + externalName;
        PlayBuild.Text = projectSelected ? "Project build" : externalReady ? externalName : "External build";
        PlayGate.Text = busy ? "Game running" : projectSelected
            ? version is null ? NeedsSetup ? "Not set up yet: choose your game file and keys." : "Build not ready. Check Versions." : $"Game {version} - Native Vulkan - Ready"
            : externalReady ? "Local executable - Version not checked" : "No available executable. Check Versions.";
        // v0.3.3: a project build that is ready needs no words
        PlayCard.Visibility = projectSelected && version is not null && !busy ? Visibility.Collapsed : Visibility.Visible;
        var mods = LauncherCore.GetModsPath(profile);
        ModIntro.Text = hasProject ? (version is null ? "Build not ready. Mods cannot run yet." : $"Compatible with game {version}. Install a .ltdlmod with Install, or drop it on this window.")
            : "External mod folder preview. This launcher does not change an external game's mods.";
        try
        {
            if (hasProject)
            {
                var manager = new ProjectMods(project!.ProjectRoot);
                // The ticks of this window; after a start of the launcher, the ones it was closed with (project-mods.json).
                var picked = selectionRoot == project.Root && selectionVersion == version
                    ? ActiveMods().Select(c => c.Mod.Manifest.Id).ToArray()
                    : RememberedMods(manager);
                var catalog = manager.Scan();
                projectCards = catalog.Available.Select(m => new ProjectCard(m,
                    m.Manifest.GameVersion == version,
                    m.Manifest.GameVersion == version && picked.Contains(m.Manifest.Id, StringComparer.OrdinalIgnoreCase),
                    ModToggled)).ToList();
                selectionRoot = project.Root;
                selectionVersion = version;
                Cards.ItemsSource = projectCards;
                ModStatus.Text = catalog.Available.Count == 0 ? "No mods yet."
                    : $"{catalog.Available.Count} mod{(catalog.Available.Count == 1 ? "" : "s")} installed.";
                ModIssues.Visibility = catalog.Rejected > 0 ? Visibility.Visible : Visibility.Collapsed;
                IssueText.Text = string.Join(Environment.NewLine,
                    catalog.Issues.Take(16).Select(issue => issue.Package + ": " + issue.Issue));
                if (catalog.Rejected > 0) ModStatus.Text += $" Skipped {catalog.Rejected} package folder(s).";
                if (savedModsUnreadable) ModStatus.Text += " Your saved mod choices could not be read.";
                if (picked.Length > projectCards.Count(c => c.Selected))
                    ModStatus.Text += " A previously selected package is missing or incompatible.";
            }
            else
            {
                ModIssues.Visibility = Visibility.Collapsed;
                var cards = LauncherCore.ScanMods(mods);
                Cards.ItemsSource = cards.Select(c => new ExternalCard(c.Name,c.Contents)).ToArray();
                ModStatus.Text = cards.Count == 0
                    ? (mods is not null && Directory.Exists(mods) ? "No mod folders yet." : "No mods folder found.")
                    : $"{cards.Count} local mod folder{(cards.Count == 1 ? "" : "s")} found.";
            }
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException or JsonException or InvalidOperationException)
        {
            projectCards = [];
            Cards.ItemsSource = null;
            ModIssues.Visibility = Visibility.Collapsed;
            ModStatus.Text = "Could not read the mods folder. Stock launch remains available." ;
        }
        if (!hasProject)
        {
            ModsPath.Text = mods is null ? "Mods folder not set" : "Mods: " + mods;
            Visit.Content = "Visit Island";
            ModeBadge.Text = projectSelected ? "Mods off - No project runtime" : "External profile - Own mods and saves";
        }
        else UpdateModSummary();
        RefreshPcSettings(hasProject, busy);
    }

    // ---------------------------------------------------------------- v0.12: the first-run setup
    /// <summary>The project is chosen, holds no finished build, and this launcher came with the setup.</summary>
    private bool NeedsSetup => !previewOnly && projectSelected && project is not null && runningGame is null
        && lastBuildCheck?.Version is null && new GameSetup(project).Available;

    private void RunSetup()
    {
        if (new SetupWindow(this, project!).ShowDialog() == true)
        {
            Save(profile with { AmdFixes = Fixes?.Available == true }, "The game is ready. Press Visit Island.");      // (the renderer with the fixes, when it came along)
            LoadGameCursor();                                 // the game's logo, background, font and pointer can be read now
        }
        Refresh();
    }

    // ---------------------------------------------------------------- v0.6.0: Settings > the game's PC settings
    private FixesHost? Fixes => project is null ? null : new FixesHost(project);
    private bool FixesActive => projectSelected && profile.AmdFixes && Fixes?.Available == true;

    private void RefreshPcSettings(bool hasProject, bool busy)
    {
        var fixes = Fixes;
        bool fixesAvailable = fixes?.Available == true;
        loadingSettings = true;
        AmdFixesToggle.IsChecked = profile.AmdFixes;
        loadingSettings = false;
        AmdFixesToggle.IsEnabled = hasProject && fixesAvailable && !busy;
        AmdFixesStatus.Text = !hasProject ? "Only for the project build (Versions)."
            : !fixesAvailable ? "This copy of the launcher came without them."
            : profile.AmdFixes ? "On. Your settings, controls and island are the same with and without them."
            : "Off: Visit Island starts the normal renderer.";
        FixesBadge.Visibility = FixesActive ? Visibility.Visible : Visibility.Collapsed;

        if (!hasProject || project is null)
        {
            GameSettingsPanel.Visibility = Visibility.Collapsed;
            GameSettingsNote.Text = "The game's settings are shown for the project build (Versions).";
            OpenSettingsFile.IsEnabled = RestoreDefaults.IsEnabled = false;
            return;
        }
        GameSettingsPanel.Visibility = Visibility.Visible;
        try { gameSettings = new GameSettings(project.GraphicsIni); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException)
        {
            gameSettings = null;
            GameSettingsNote.Text = "Could not read the game's settings file: " + e.Message;
            GameSettingsPanel.IsEnabled = false;
            return;
        }
        if (!settingsBuilt) BuildSettingsUi();
        LoadSettingValues();
        GameSettingsPanel.IsEnabled = !busy;
        OpenSettingsFile.IsEnabled = !busy;
        RestoreDefaults.IsEnabled = !busy && !previewOnly;
        GameSettingsNote.Text = busy ? "The game is running: close it to change its settings (it writes this file too)."
            : gameSettings.Exists ? "The game's PC settings. They are saved at once and apply the next time the game starts."
            : "The game has not written its settings file yet: the defaults are shown. A change here creates the file.";
    }

    private void BuildSettingsUi()
    {
        settingsBuilt = true;
        foreach (var section in GameSettings.Sections)
        {
            var rows = new StackPanel();
            rows.Children.Add(new TextBlock { Text = section, Style = (Style)FindResource("CardTitle"), Margin = new Thickness(0, 0, 0, 4) });
            foreach (var def in GameSettings.All.Where(d => d.Section == section))
                rows.Children.Add(BuildRow(def));
            var card = new Border { Style = (Style)FindResource("SettingsCard"), Child = rows };
            System.Windows.Automation.AutomationProperties.SetName(card, section + " settings");
            sectionCards[section] = card;
            GameSettingsPanel.Children.Add(card);
        }
        ShowSection(shownSection);
    }

    // v0.3.3: the Settings page shows one section at a time: Look, the groups of the game's settings, Renderer fixes, Launcher
    private string shownSection = "Look";

    private void BuildSectionButtons()
    {
        foreach (var section in new[] { "Look" }.Concat(GameSettings.Sections).Append("Renderer fixes").Append("Launcher"))
        {
            var button = new Button { Content = section == "Performance and shaders" ? "Performance" : section, Uid = section, FontSize = 13, MinHeight = 34, Padding = new Thickness(6, 4, 6, 4), Margin = new Thickness(3, 0, 3, 6) };
            button.Click += (_, _) => { ShowSection(section); SettingsView.ScrollToTop(); };
            SettingsJump.Children.Add(button);
        }
        ShowSection(shownSection);
    }

    private void ShowSection(string section)
    {
        static Visibility When(bool shown) => shown ? Visibility.Visible : Visibility.Collapsed;
        shownSection = section;
        foreach (Button button in SettingsJump.Children) MarkTab(button, button.Uid == section);
        LookCard.Visibility = When(section == "Look");
        GameSettingsCard.Visibility = When(GameSettings.Sections.Contains(section));
        foreach (var (name, card) in sectionCards) card.Visibility = When(name == section);
        FixesCard.Visibility = When(section == "Renderer fixes");
        LauncherCard.Visibility = DiagnosticsCard.Visibility = When(section == "Launcher");
    }

    private FrameworkElement BuildRow(SettingDef def)
    {
        var grid = new Grid { Margin = new Thickness(0, 7, 0, 0) };
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(250) });
        var text = new StackPanel { Margin = new Thickness(0, 0, 12, 0) };
        text.Children.Add(new TextBlock { Text = def.Label, Style = (Style)FindResource("SettingLabel") });
        text.Children.Add(new TextBlock { Text = def.Hint, Style = (Style)FindResource("CardHint") });
        grid.Children.Add(text);
        FrameworkElement control;
        switch (def.Kind)
        {
            case "toggle":
            {
                var box = new CheckBox { Content = "On", VerticalAlignment = VerticalAlignment.Center };
                box.Checked += (_, _) => { box.Content = "On"; SettingChanged(def, "on"); };
                box.Unchecked += (_, _) => { box.Content = "Off"; SettingChanged(def, "off"); };
                control = box;
                break;
            }
            case "slider":
            {
                var panel = new DockPanel { VerticalAlignment = VerticalAlignment.Center };
                var value = new TextBlock { Width = 42, TextAlignment = TextAlignment.Right, FontWeight = FontWeights.Bold, VerticalAlignment = VerticalAlignment.Center };
                DockPanel.SetDock(value, Dock.Right);
                var slider = new Slider { Minimum = 0, Maximum = 100, TickFrequency = 10, IsSnapToTickEnabled = true, SmallChange = 10, LargeChange = 10, Tag = value };
                slider.ValueChanged += (_, e) => { value.Text = $"{e.NewValue:0}"; SettingChanged(def, $"{e.NewValue:0}"); };
                panel.Children.Add(value);
                panel.Children.Add(slider);
                control = panel;
                settingControls[def.Key + "#slider"] = slider;
                break;
            }
            case "text":
            {
                var panel = new DockPanel { VerticalAlignment = VerticalAlignment.Center };
                var apply = new Button { Content = "Apply", FontSize = 13, MinHeight = 34, Height = 38, Width = 78, Padding = new Thickness(6, 2, 6, 2), Margin = new Thickness(6, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center };
                DockPanel.SetDock(apply, Dock.Right);
                var box = new TextBox { MaxLength = 64, Height = 34, VerticalAlignment = VerticalAlignment.Center };
                apply.Click += (_, _) => SettingChanged(def, string.IsNullOrWhiteSpace(box.Text) ? def.Default : box.Text.Trim());
                panel.Children.Add(apply);
                panel.Children.Add(box);
                control = panel;
                settingControls[def.Key + "#text"] = box;
                break;
            }
            default:                                   // "choice" and "size"
            {
                var combo = new ComboBox { DisplayMemberPath = nameof(SettingChoice.Label), VerticalAlignment = VerticalAlignment.Center };
                combo.ItemsSource = def.Choices.ToList();
                combo.SelectionChanged += (_, _) => { if (combo.SelectedItem is SettingChoice c) SettingChanged(def, c.Value); };
                control = combo;
                break;
            }
        }
        System.Windows.Automation.AutomationProperties.SetName(control, def.Label);
        Grid.SetColumn(control, 1);
        grid.Children.Add(control);
        settingControls[def.Key] = control;
        return grid;
    }

    private void LoadSettingValues()
    {
        if (gameSettings is null) return;
        loadingSettings = true;
        try
        {
            foreach (var def in GameSettings.All)
            {
                var current = def.Kind == "size" ? gameSettings.GetSize() : gameSettings.GetOr(def);
                switch (settingControls.GetValueOrDefault(def.Key))
                {
                    case CheckBox box:
                        bool on = current.Equals("on", StringComparison.OrdinalIgnoreCase) || current == "1";
                        box.IsChecked = on; box.Content = on ? "On" : "Off";
                        break;
                    case ComboBox combo:
                    {
                        var list = (List<SettingChoice>)combo.ItemsSource;
                        var match = list.FirstOrDefault(c => string.Equals(c.Value, current, StringComparison.OrdinalIgnoreCase))
                            ?? list.FirstOrDefault(c => double.TryParse(c.Value, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var a)
                                && double.TryParse(current, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var b) && Math.Abs(a - b) < 0.01);
                        if (match is null)
                        {                              // a value the file holds that the list does not name: kept and shown as it is
                            match = new SettingChoice(current, current + (def.Kind == "size" ? " (custom)" : " (from the file)"));
                            list.Add(match);
                            combo.ItemsSource = null; combo.ItemsSource = list;
                        }
                        combo.SelectedItem = match;
                        break;
                    }
                }
                if (settingControls.GetValueOrDefault(def.Key + "#slider") is Slider slider)
                {
                    slider.Value = int.TryParse(current, out int v) ? Math.Clamp(v, 0, 100) : 100;
                    ((TextBlock)slider.Tag).Text = $"{slider.Value:0}";
                }
                if (settingControls.GetValueOrDefault(def.Key + "#text") is TextBox text) text.Text = current;
            }
        }
        finally { loadingSettings = false; }
    }

    private void SettingChanged(SettingDef def, string value)
    {
        if (loadingSettings || gameSettings is null) return;
        if (runningGame is not null) { SetStatus("Close the game before changing its settings."); LoadSettingValues(); return; }
        if (previewOnly) return;                       // the UI probe never writes the real settings file
        try
        {
            gameSettings.Load();                       // (the game may have written the file since it was read)
            var before = def.Kind == "size" ? gameSettings.GetSize() : gameSettings.GetOr(def);
            if (string.Equals(before, value, StringComparison.OrdinalIgnoreCase) && (def.Kind == "size" || gameSettings.Get(def.Key) is not null)) return;
            if (def.Kind == "size") gameSettings.SetSize(value); else gameSettings.Set(def.Key, value);
            var label = def.Choices.FirstOrDefault(c => c.Value == value)?.Label ?? value;
            SetStatus($"{def.Label}: {label}. Applies the next time the game starts.");
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException or InvalidOperationException)
        {
            SetStatus($"Could not save {def.Label}: {e.Message}");
            LoadSettingValues();
        }
    }

    private void RestoreDefaults_Click(object sender, RoutedEventArgs e)
    {
        if (previewOnly || gameSettings is null || runningGame is not null) return;
        if (MessageBox.Show(this, "Put every game setting on this page back to its default? Controls and saves are not changed.",
                "Restore defaults", MessageBoxButton.YesNo, MessageBoxImage.Question, MessageBoxResult.No) != MessageBoxResult.Yes) return;
        try
        {
            gameSettings.Load();
            gameSettings.SetMany(GameSettings.All.Where(d => d.Kind != "size").Select(d => (d.Key, d.Default))
                .Concat(new[] { ("width", "1280"), ("height", "720") }));
            LoadSettingValues();
            SetStatus("Game settings restored to their defaults. They apply the next time the game starts.");
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
        { SetStatus("Could not restore the defaults: " + ex.Message); }
    }

    private void OpenPath(string path, bool folder)
    {
        if (previewOnly) return;
        try
        {
            if (folder) Directory.CreateDirectory(path);
            else if (!File.Exists(path)) { SetStatus("That file does not exist yet: the game writes it at its first start."); return; }
            Process.Start(new ProcessStartInfo(folder ? "explorer.exe" : path) { UseShellExecute = true, Arguments = folder ? $"\"{path}\"" : "" })?.Dispose();
        }
        catch (Exception ex) when (ex is Win32Exception or IOException or UnauthorizedAccessException or InvalidOperationException)
        { SetStatus("Could not open it: " + ex.Message); }
    }

    private void OpenSettingsFile_Click(object sender, RoutedEventArgs e) { if (project is not null) OpenPath(project.GraphicsIni, false); }
    private void OpenControllers_Click(object sender, RoutedEventArgs e) { if (project is not null) OpenPath(project.ControllersIni, false); }
    private void OpenLogs_Click(object sender, RoutedEventArgs e) { if (project is not null) OpenPath(project.LogsFolder, true); }
    private void OpenLastLog_Click(object sender, RoutedEventArgs e) { if (lastReport?.LogPath is string log) OpenPath(log, false); }

    private void AmdFixes_Changed(object sender, RoutedEventArgs e)
    {
        if (loadingSettings || runningGame is not null) return;
        bool on = AmdFixesToggle.IsChecked == true;
        if (on == profile.AmdFixes) return;
        Save(profile with { AmdFixes = on }, on ? "Renderer fixes on, from the next visit." : "Renderer fixes off, from the next visit.");
    }

    /// <summary>v0.2.0: what the game cannot start without, told before the start instead of at the end of its log.</summary>
    private bool GameFilesReady(NativeProject native)
    {
        var trouble = native.Inspect().Version is null ? GameFiles.Trouble.None : GameFiles.Check(native);     // (not built yet: PrepareLaunch says so)
        if (trouble == GameFiles.Trouble.None) return true;
        var text = GameFiles.Describe(trouble);
        SetStatus(text);
        if (trouble != GameFiles.Trouble.Runtime) MessageBox.Show(this, text, "The game cannot start yet", MessageBoxButton.OK, MessageBoxImage.Warning);
        else if (MessageBox.Show(this, text + "\n\nIt is free. Download it from Microsoft now? Install it, then press Visit Island again.", "The game cannot start yet",
                     MessageBoxButton.YesNo, MessageBoxImage.Information, MessageBoxResult.Yes) == MessageBoxResult.Yes)
            Process.Start(new ProcessStartInfo(GameFiles.RuntimeDownload) { UseShellExecute = true })?.Dispose();
        return false;
    }

    private void ShowReport(SessionReport report)
    {
        lastReport = report;
        LastSessionCard.Visibility = Visibility.Visible;
        LastSessionTitle.Text = "Last session: " + report.Title;
        LastSessionDetails.Text = string.Join("  /  ", report.Details);
        LastSessionDot.Background = new SolidColorBrush(report.Outcome switch
        {
            SessionOutcome.Clean => Color.FromRgb(0x5E, 0x9A, 0x3C),
            SessionOutcome.Stalls or SessionOutcome.Unknown => Color.FromRgb(0xE0, 0x9A, 0x1A),
            _ => Color.FromRgb(0xC8, 0x3A, 0x1E)
        });
        OpenLastLog.IsEnabled = report.LogPath is not null;
        DiagnosticsLast.Text = $"{DateTime.Now:HH:mm} - {report.Title}. " + string.Join(". ", report.Details) + ".";
    }

    static string DiscordChoice(NativeProject native)
    {
        try { return (new GameSettings(native.GraphicsIni).Get("discord_status") ?? "name").Trim().ToLowerInvariant(); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException) { return "off"; }
    }

    private ProjectCard[] ActiveMods() => projectCards.Where(c => c.Compatible && c.Selected).ToArray();

    private bool savedModsUnreadable;
    private string[] RememberedMods(ProjectMods manager)
    {
        var (ids, unreadable) = manager.RestoreSelection();
        savedModsUnreadable = unreadable;
        return ids;
    }

    /// <summary>A mod was switched on or off: kept for the next start of the launcher.</summary>
    private void ModToggled()
    {
        UpdateModSummary();
        if (previewOnly || project is null) return;
        try { new ProjectMods(project.ProjectRoot).WriteSelection(ActiveMods().Select(c => c.Mod.Manifest.Id)); savedModsUnreadable = false; }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException or InvalidOperationException)
        { SetStatus("Your mod choices could not be saved: " + e.Message); }
    }

    private void UpdateModSummary()
    {
        if (!projectUi || ModsPath is null || ModPickSummary is null) return;
        int count = ActiveMods().Length;
        string noun = count == 1 ? "mod" : "mods";
        bool enabled = count > 0;
        var name = ProfileName;
        ModsPath.Text = enabled ? $"Mods play on your profile {name}. Its save is backed up before each visit with mods (the last 5 are kept)."
            : $"Mods are off. You play on your profile {name}.";
        Visit.Content = NeedsSetup ? "Set Up the Game" : enabled ? "Visit Island with Mods" : "Visit Island";
        ModeBadge.Text = enabled ? $"{count} {noun} on - Profile {name}" : $"Mods off - Profile {name}";
        ModPickSummary.Text = enabled ? $"{count} {noun} enabled" : "No mods enabled";
        ClearMods.IsEnabled = enabled && runningGame is null;
    }

    // ---- v0.8 profiles: the island save every visit uses (see Profiles)
    private bool loadingProfiles;
    private string ProfileName => project is null ? "" : new Profiles(project).Active ?? "Island";

    private void LoadProfiles()
    {
        if (project is null || ProfileChoice is null) return;
        var profiles = new Profiles(project);
        try { profiles.EnsureOne(); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException) { SetStatus("Profiles: " + e.Message); }
        var names = profiles.Names();
        var shown = ProfileChoice.ItemsSource as IReadOnlyList<string>;
        loadingProfiles = true;
        if (shown is null || !shown.SequenceEqual(names)) ProfileChoice.ItemsSource = names;
        ProfileChoice.SelectedItem = profiles.Active;
        loadingProfiles = false;
    }

    private void Profile_Changed(object sender, SelectionChangedEventArgs e)
    {
        if (loadingProfiles || project is null || ProfileChoice.SelectedItem is not string name) return;
        if (runningGame is not null || project.AlreadyRunning()) { SetStatus("Close the game before switching profiles."); LoadProfiles(); return; }
        try { new Profiles(project).SetActive(name); }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or InvalidOperationException) { SetStatus(ex.Message); }
        UpdateModSummary();
        LoadMiiSaves();
        var dir = new Profiles(project).PathOf(name);
        SetStatus(Profiles.HasIsland(dir) ? $"Profile {name}: every visit plays on this island." : $"Profile {name}: no island yet, the game starts a new one.");
    }

    private void ManageProfile_Click(object sender, RoutedEventArgs e)
    {
        if (project is null) return;
        var profiles = new Profiles(project);
        if (profiles.Active is not { } name) { NewProfile_Click(sender, e); return; }
        ProfileDialog.Show(this, profiles, name, runningGame is not null || project.AlreadyRunning(),
            () => NewProfile_Click(sender, e), () => SaveImportNew_Click(sender, e));
        LoadMiiSaves();
    }

    private void NewProfile_Click(object sender, RoutedEventArgs e)
    {
        if (project is null) return;
        if (NamePrompt.Ask(this, "New profile", "A name for the new profile. The game starts a new island in it.", "") is not { } name) return;
        AddProfile(p => p.Create(name), name);
    }

    private void AddProfile(Func<Profiles, string> make, string name)
    {
        if (project is null) return;
        try
        {
            var profiles = new Profiles(project);
            make(profiles);
            if (runningGame is null && !project.AlreadyRunning()) profiles.SetActive(name);
            LoadProfiles();
            UpdateModSummary();
            LoadMiiSaves();
            SetStatus($"Profile {name} added" + (new Profiles(project).Active == name ? " and chosen." : ". Close the game to switch to it."));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or InvalidOperationException)
        {
            SetStatus("Profile not added: " + ex.Message);
        }
    }

    private void UntickMods()
    {
        foreach (var card in projectCards) card.Selected = false;
        UpdateModSummary();
    }

    /// <summary>v0.3.3: the gear on a mod's card: the settings its author made for it.</summary>
    private void ModGear_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not FrameworkElement { DataContext: ProjectCard card } || project is null || previewOnly) return;
        var (data, id, settings) = (new ProjectMods(project.ProjectRoot).Data, card.Mod.Manifest.Id, card.Settings);
        var now = ModSettings.Read(data, id, settings);
        try
        {
            if (ValueEditor.Show(this, card.Name, runningGame is null ? "Settings of this mod, for all your islands." : "The game is running: changes count from the next visit.", ModSettings.Rows(settings, now), changes =>
                {
                    ModSettings.Write(data, id, settings, now.ToDictionary(x => x.Key, x => changes.GetValueOrDefault(x.Key) ?? x.Value));
                    return Task.CompletedTask;
                }, settings.ToDictionary(s => s.Id, s => s.Default)))
                SetStatus($"Saved the settings of {card.Name}.");
        }
        catch (Exception x) when (x is IOException or UnauthorizedAccessException) { SetStatus("Could not save the settings: " + x.Message); }
    }

    private void ClearMods_Click(object sender, RoutedEventArgs e)
    {
        if (projectUi && runningGame is null) UntickMods();
    }

    private void Nav_Click(object sender, RoutedEventArgs e)
    {
        if (sender is System.Windows.Controls.Button { CommandParameter: string page }) ShowPage(page);
    }

    private void ShowPage(string page, bool moveFocus = true)
    {
        var items = new (string Id, System.Windows.Controls.Button Tab, System.Windows.Controls.ScrollViewer View)[]
        {
            ("play", TabPlay, HomeView), ("mods", TabInstalled, ModsView), ("market", TabMarket, MarketView), ("miis", TabMiis, MiisView), ("saves", TabSaves, SavesView),
            ("settings", TabGeneral, SettingsView), ("controls", TabControls, ControlsView), ("versions", TabVersions, VersionsView)
        };
        bool mods = page is "mods" or "market";
        ModsSwitch.Visibility = mods ? Visibility.Visible : Visibility.Collapsed;
        MarkTab(TabMods, mods);
        bool island = page is "miis" or "saves", settings = page is "settings" or "controls" or "versions";
        IslandSwitch.Visibility = island ? Visibility.Visible : Visibility.Collapsed;
        SettingsSwitch.Visibility = settings ? Visibility.Visible : Visibility.Collapsed;
        MarkTab(TabIsland, island);
        MarkTab(TabSettings, settings);
        if (page != "controls") StopPads();
        shownPage = page;
        foreach (var (id, tab, view) in items)
        {
            bool active = id == page;
            view.Visibility = active ? Visibility.Visible : Visibility.Collapsed;
            MarkTab(tab, active);
            if (active)
            {
                if (id == "miis") LoadMiiSaves();
                if (id == "saves") LoadSaves();
                if (id == "controls") StartPads();
                view.ScrollToTop();
                if (moveFocus) tab.Focus();
            }
        }
    }

    private static void MarkTab(System.Windows.Controls.Button tab, bool active)
    {
        tab.SetResourceReference(BackgroundProperty, active ? "Gold" : "Cream");
        tab.SetResourceReference(ForegroundProperty, active ? "GoldInk" : "Ink");
        tab.Tag = active ? "wave" : null;
        System.Windows.Automation.AutomationProperties.SetItemStatus(tab, active ? "Selected" : "");
    }

    protected override void OnPreviewKeyDown(System.Windows.Input.KeyEventArgs e)
    {
        if (PadKey(e)) return;
        if (e.Key == System.Windows.Input.Key.Escape && HomeView.Visibility != Visibility.Visible && !ListOpen)      // (an open list closes first)
        {
            ShowPage("play");
            e.Handled = true;
        }
        base.OnPreviewKeyDown(e);
    }

    private void Save(LaunchProfile next, string success)
    {
        try
        {
            if (!previewOnly) LauncherCore.WriteProfile(profilePath, next);
            profile = next;
            projectSelected = LauncherCore.UsesProject(profile);
            SetStatus(success);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        { SetStatus("Could not save that profile. The previous selection was kept."); }
        Refresh();
    }

    private void UseProject_Click(object sender, RoutedEventArgs e)
    {
        if (runningGame is not null || project?.ReadyVersion() is null) return;
        Save(profile with { SelectedBuild = "project" }, "Project build selected.");
    }

    private void UseExternal_Click(object sender, RoutedEventArgs e)
    {
        if (runningGame is not null || !LauncherCore.CanLaunch(profile)) return;
        Save(profile with { SelectedBuild = "external" }, "External build selected.");
    }

    private void Choose_Click(object sender, RoutedEventArgs e)
    {
        if (previewOnly || runningGame is not null) return;
        var dialog = new OpenFileDialog { Filter = "Windows applications (*.exe)|*.exe", CheckFileExists = true,
            Title = "Choose your existing native game executable" };
        if (dialog.ShowDialog(this) != true) return;
        var next = new LaunchProfile(dialog.FileName, SelectedBuild: projectSelected ? "project" : "external");
        if (!LauncherCore.CanLaunch(next)) { SetStatus("Choose a local EXE, not a network path."); return; }
        Save(next, projectSelected ? "Local build added. Use this build to make it active." : "Updated your active local build.");
    }

    private void ChooseMods_Click(object sender, RoutedEventArgs e)
    {
        if (previewOnly || runningGame is not null || !LauncherCore.CanLaunch(profile)) return;
        var dialog = new OpenFolderDialog { Title = "Choose a local read-only external mods folder" };
        if (dialog.ShowDialog(this) != true) return;
        if (dialog.FolderName.StartsWith(@"\\", StringComparison.Ordinal))
        { SetStatus("Choose a local mods folder, not a network path."); return; }
        Save(profile with { ModsFolder = dialog.FolderName }, "Saved the external build's mods folder.");
    }

    private void ResetModsFolder_Click(object sender, RoutedEventArgs e)
    {
        if (previewOnly || runningGame is not null || profile.ModsFolder is null) return;
        Save(profile with { ModsFolder = null }, "Using the default external mods preview folder. No mod files were changed.");
    }

    private void Refresh_Click(object sender, RoutedEventArgs e) => Refresh();

    // ---------------------------------------------------------------- v0.11: .ltdlmod files (install = build on this PC)
    private bool installingMods;

    private async void InstallModFile_Click(object sender, RoutedEventArgs e)
    {
        var pick = new OpenFileDialog { Filter = "LTDLauncher mods (*.ltdlmod, *.zip)|*.ltdlmod;*.zip", Multiselect = true, Title = "Install mod files" };
        if (pick.ShowDialog(this) == true) await InstallModFiles(pick.FileNames);
    }

    private void ModFiles_DragOver(object sender, DragEventArgs e)
    {
        bool ok = e.Data.GetDataPresent(DataFormats.FileDrop) && e.Data.GetData(DataFormats.FileDrop) is string[] files
            && files.Any(Droppable);
        e.Effects = ok ? DragDropEffects.Copy : DragDropEffects.None;
        e.Handled = true;
    }

    private async void ModFiles_Drop(object sender, DragEventArgs e)
    {
        if (e.Data.GetData(DataFormats.FileDrop) is string[] files)
        {
            var mods = files.Where(ModFileInstall.IsMod).ToArray();
            if (mods.Length > 0) await InstallModFiles(mods);
            else if (files.FirstOrDefault(Droppable) is { } other) await TakeDropped(other);
        }
    }

    private async System.Threading.Tasks.Task InstallModFiles(IEnumerable<string> files)
    {
        if (installingMods) { SetStatus("A mod is already being installed."); return; }
        if (project is null)
        {
            MessageBox.Show(this, "Mod files need the project build (Versions): it is what they are built against.", "Install mod", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }
        installingMods = true;
        InstallModFile.IsEnabled = false;
        try
        {
            ShowPage("mods");
            int done = 0;
            foreach (var file in files)
            {
                ModFileInfo info;
                try { info = ModFileInstall.Read(file); }
                catch (Exception ex) when (ex is IOException or InvalidDataException or JsonException or InvalidOperationException or UnauthorizedAccessException)
                {
                    MessageBox.Show(this, $"{Path.GetFileName(file)} could not be read:\n\n{ex.Message}", "Install mod", MessageBoxButton.OK, MessageBoxImage.Warning);
                    continue;
                }
                var answer = MessageBox.Show(this, ModFileInstall.Describe(info), "Install mod", MessageBoxButton.YesNo,
                    info.HasCode ? MessageBoxImage.Warning : MessageBoxImage.Question, MessageBoxResult.No);
                if (answer != MessageBoxResult.Yes) continue;
                SetStatus($"Building {info.Name} from your game files...");
                ModStatus.Text = $"Building {info.Name}... (this can take a minute)";
                try
                {
                    var target = project;
                    await System.Threading.Tasks.Task.Run(() => ModFileInstall.Install(target, file));
                    done++;
                    SetStatus($"Installed {info.Name}. Tick it below to bring it to your island.");
                }
                catch (Exception ex) when (ex is IOException or InvalidOperationException or UnauthorizedAccessException or System.ComponentModel.Win32Exception)
                {
                    MessageBox.Show(this, $"{info.Name} could not be built:\n\n{ex.Message}", "Install mod", MessageBoxButton.OK, MessageBoxImage.Warning);
                }
            }
            Refresh();
            if (done > 0) OfferModFileAssociation();
        }
        finally
        {
            installingMods = false;
            InstallModFile.IsEnabled = true;
        }
    }

    /// <summary>Once: make double-clicking a .ltdlmod open this launcher (current Windows user only).</summary>
    private void OfferModFileAssociation()
    {
        var exe = Environment.ProcessPath;
        if (exe is null || project is null) return;
        var asked = Path.Combine(project.ProjectRoot, "launcher", "local-data", "ltdlmod-association-asked.txt");
        try
        {
            if (ModFileInstall.Associated(exe) || File.Exists(asked)) return;
            Directory.CreateDirectory(Path.GetDirectoryName(asked)!);
            File.WriteAllText(asked, DateTime.Now.ToString("s"));
            if (MessageBox.Show(this, "Open .ltdlmod files with LTDLauncher when you double-click them?", "Mod files",
                    MessageBoxButton.YesNo, MessageBoxImage.Question) == MessageBoxResult.Yes)
                ModFileInstall.Associate(exe);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or System.Security.SecurityException) { }
    }

    protected override void OnClosing(CancelEventArgs e)
    {
        if (runningGame is not null)
        {
            e.Cancel = true;
            SetStatus("Close the game first so this launcher can finish the session cleanly.");
        }
        base.OnClosing(e);
    }

    /// <summary>The mods to visit with, after asking about the ones this profile was visited with before; null: cancelled.</summary>
    private ProjectCard[]? AskAboutMissingMods(NativeProject native, ProjectCard[] selected)
    {
        var island = native.Profile;
        var chosen = selected.Select(c => c.Mod.Manifest.Id).ToArray();
        var missing = VisitMemory.OnIsland(island, projectCards.Select(c => c.Mod).Where(m => !chosen.Contains(m.Manifest.Id, StringComparer.OrdinalIgnoreCase)))
            .Concat(VisitMemory.Missing(island, chosen)).DistinctBy(m => m.Id, StringComparer.OrdinalIgnoreCase).ToArray();
        if (missing.Length == 0 || Profiles.NoMods(island)) return selected;
        var here = projectCards.Where(c => c.Compatible && missing.Any(m => m.Id.Equals(c.Mod.Manifest.Id, StringComparison.OrdinalIgnoreCase))).ToArray();
        var dialog = new MissingModsDialog(ProfileName, missing, here.Select(c => c.Mod.Manifest.Id).ToArray()) { Owner = this };
        dialog.ShowDialog();
        if (dialog.Choice == MissingModsChoice.Cancel) return null;
        if (dialog.Choice == MissingModsChoice.With) foreach (var card in here) card.Selected = true;
        else if (missing.Any(m => m.Adds)) new Profiles(native).BackupBeforeMods(island);
        if (dialog.DontAskAgain) VisitMemory.Forget(island, missing.Select(m => m.Id));
        return ActiveMods();
    }

    private async void Visit_Click(object sender, RoutedEventArgs e)
    {
        var after = visitEnded; visitEnded = null;                          // a shortcut's wish counts for this visit only
        if (previewOnly || runningGame is not null) return;
        if (projectSelected && project is null) { SetStatus("Project build is not available."); return; }
        if (NeedsSetup) { RunSetup(); return; }
        Process? process = null;
        Mutex? launchLock = null;
        bool ownsLock = false;
        ModStage? stage = null;
        NativeConsentAttempt? nativeAttempt = null;
        var native = projectSelected ? project : null;
        string? fixesLog = null;
        DiscordStatus? discord = null;
        var started = DateTime.Now;
        int? exitCode = null;
        try
        {
            if (native is not null)
            {
                launchLock = new Mutex(false, native.LockName);
                try { ownsLock = launchLock.WaitOne(0); }
                catch (AbandonedMutexException) { ownsLock = true; }
                if (!ownsLock) { SetStatus("A project launch is already open."); return; }
                if (!GameFilesReady(native)) return;
                if (pads is null) StopWalk();          // the controller belongs to the game now
                await PadLink.WaitUntilFree(native);   // (the Controls page may have just let a controller go)
            }
            ProcessStartInfo start;
            var selected = native is null ? Array.Empty<ProjectCard>() : ActiveMods();
            if (native is not null)                    // a mod of an earlier visit is off: with it, without it, or not at all
            {
                if (AskAboutMissingMods(native, selected) is not { } answer) { SetStatus("Not started."); return; }
                selected = answer;
            }
            bool useFixes = native is not null && FixesActive;
            // v0.11: code mods (plugin.dll, LTDSDK ltdkit code) run with the fixed renderer too: it has the same plugin loader
            // (tomo.c, plugin api 2). Only the reviewed SDK packages stay pinned to the normal renderer's runtime hash.
            if (useFixes && selected.Any(c => NativeBridgeGate.IsReservedId(c.Mod.Manifest.Id)))
                throw new InvalidOperationException("The reviewed SDK packages are checked against the normal renderer only. Turn off the renderer fixes (Settings) for that visit, or untick them.");
            if (native is null) start = LauncherCore.BuildLaunch(profile);
            else if (selected.Length == 0)
            {
                start = native.PrepareLaunch();        // (its checks: build ready, not running, the stock mods folder empty)
                if (useFixes)
                {
                    var fixes = new FixesHost(native);
                    fixes.Deploy();
                    (start, fixesLog) = fixes.BuildStartInfo();
                }
            }
            else
            {
                var build = native.Inspect();
                var version = build.Version ?? throw new InvalidOperationException(build.Detail);
                if (native.AlreadyRunning()) throw new InvalidOperationException("A native game is already running. Close it first.");
                NativeBridgeGate.RequireExclusive(selected.Select(c => c.Mod).ToArray());
                SetStatus("Preparing the mods...");
                var merger = new MiiManager(native);
                stage = new ProjectMods(native.ProjectRoot).Stage(selected.Select(c => c.Mod.Manifest.Id), version, dir =>
                {   // v0.11.1: mods that change the same game file are combined (ltdkit merge-stage), or the clash is named
                    var (code, output) = merger.RunFor(5 * 60 * 1000, "merge-stage", dir);
                    return code == 0 ? null : output.Split('\n').LastOrDefault(l => l.Trim().Length > 0)?.Trim() ?? "The mods could not be combined.";
                });
                var nativeNames = stage.NativeTitles;
                if (nativeNames.Count > 0)
                {
                    nativeAttempt = new NativeConsentAttempt(native, stage);
                    var consent = new NativeModDialog(nativeNames) { Owner = this };
                    bool? result;
                    try { result = consent.ShowDialog(); }
                    catch
                    {
                        nativeAttempt.RecordDialog(NativeConsentClick.None, false, null);
                        throw;
                    }
                    if (!nativeAttempt.RecordDialog(consent.Choice, consent.AffirmedInActiveDialog, result))
                    { SetStatus("Native mods were not started."); return; }
                    SetStatus("Native code approved for this launch.");
                }
                if (native.AlreadyRunning()) throw new InvalidOperationException("A native game opened while this visit was being prepared. Nothing was launched.");
                var island = native.Profile;           // v0.8: the chosen profile, backed up first (mods may change the island)
                if (Profiles.NoMods(island))
                    throw new InvalidOperationException($"The profile {ProfileName} is set to \"no mods\" (Profile > Manage). Untick the mods, or choose another profile.");
                var unlocks = ProjectMods.UnlocksOf(stage.Packages);
                new Profiles(native).BackupBeforeMods(island);
                var wardrobe = ProjectMods.ClothesOf(stage.Packages);
                ProjectMods.CheckParts(stage.Packages);
                if (unlocks.Count > 0 && Profiles.HasIsland(island))       // v0.9: the places and objects the mods add, put in the island's unlock list
                {
                    SetStatus($"Unlocking {unlocks.Count} place(s) / object(s) from the mods on {ProfileName}...");
                    var args = new List<string> { "place", "unlock", "--profile", island };
                    foreach (var u in unlocks) { args.Add("--pair"); args.Add(u.Key + "=" + u.Like); }
                    var (code, output) = await System.Threading.Tasks.Task.Run(() => new MiiManager(native).Run(args.ToArray()));
                    var problems = output.Split('\n').Where(l => l.StartsWith("PROBLEM:")).Select(l => l[8..].Trim()).ToArray();
                    if (code != 0 && code != 2) throw new InvalidOperationException("The mods' unlocks could not be applied: " + output.Split('\n').Last());
                    if (problems.Length > 0)
                        MessageBox.Show(this, "Some things the mods add are not unlocked yet:\n\n" + string.Join("\n", problems) + "\n\nThe visit goes on without them.",
                            "Mod unlocks", MessageBoxButton.OK, MessageBoxImage.Information);
                    if (native.AlreadyRunning()) throw new InvalidOperationException("A native game opened while the unlocks were applied. Nothing was launched.");
                }
                if (wardrobe.Count > 0 && Profiles.HasIsland(island))      // the clothes the mods add, put in the wardrobe once
                {
                    SetStatus($"Putting the mods' clothes in the wardrobe of {ProfileName}...");
                    var args = new List<string> { "cloth", "unlock", "--profile", island };
                    foreach (var folder in wardrobe) { args.Add("--mod"); args.Add(folder); }
                    var (code, output) = await System.Threading.Tasks.Task.Run(() => new MiiManager(native).Run(args.ToArray()));
                    if (code != 0) throw new InvalidOperationException("The mods' clothes could not be added: " + (output.Split('\n').LastOrDefault(l => l.Trim().Length > 0)?.Trim() ?? "no reason given"));
                    if (native.AlreadyRunning()) throw new InvalidOperationException("A native game opened while the clothes were added. Nothing was launched.");
                }
                start = native.BuildStartInfo(stage.Mods, island);
                if (useFixes)                          // the fixed renderer with the same staged folder and save (code mods included)
                {
                    var fixes = new FixesHost(native);
                    fixes.Deploy();
                    (start, fixesLog) = fixes.BuildStartInfo(stage.Mods, island);
                }
                if (stage.Packages.Any(mod => mod.HasCode || NativeBridgeGate.IsReservedId(mod.Manifest.Id)))
                    (nativeAttempt ?? throw new InvalidOperationException("Native code needs explicit approval."))
                        .AuthorizeSpawn(native, stage, start.Environment);
                if (native.AlreadyRunning()) throw new InvalidOperationException("A native game opened during preflight. Nothing was launched.");
            }
            if (native is not null)                              // graphics.ini agrees with SSBU_MENU=0, so no other way of starting the game shows its F1 page
                try { new GameSettings(native.GraphicsIni).Set("menu", "off"); }
                catch (Exception iniError) when (iniError is IOException or UnauthorizedAccessException or InvalidOperationException) { }
            started = DateTime.Now;
            process = Process.Start(start);
            if (process is null) { SetStatus("Windows did not start the game."); return; }
            runningGame = process;
            if (native is not null && DiscordChoice(native) is var shows and not "off")
            {
                var kit = new MiiManager(native);
                var save = native.Profile;
                discord = DiscordStatus.Start(stage is null ? 0 : selected.Length,
                    shows == "plain" ? null : () => kit.SaveValues(save).FirstOrDefault(v => v.Key == "island")?.Value);
            }
            if (native is not null) VisitMemory.Remember(native.Profile, selected.Select(c => c.Mod));
            nativeAttempt?.RecordChildStarted();
            Visit.IsEnabled = false;
            Refresh();
            WindowState = WindowState.Minimized;          // v0.11.1: out of the way while the island is open; back when it closes (below)
            if (native is not null)
            {
                // Drain local wrapper pipes without disclosing its potentially sensitive output.
                process.OutputDataReceived += (_, _) => { };
                process.ErrorDataReceived += (_, _) => { };
                try { process.BeginOutputReadLine(); process.BeginErrorReadLine(); }
                catch (InvalidOperationException) { /* A rapid exit may already have closed the wrapper pipes. */ }
            }
            SetStatus(native is null ? "Game started. The launcher is waiting for it to exit."
                : stage is null ? (fixesLog is null ? "Native launch started. Mods are off and saves stay in the project." : "Native launch started with the renderer fixes. Mods are off.")
                : "Modded launch started with its separate island save.");
            await process.WaitForExitAsync();
            exitCode = process.ExitCode;
            if (WindowState == WindowState.Minimized) WindowState = WindowState.Normal;      // v0.11.1: the launcher comes back with the session's report
            Activate();
            SetStatus(process.ExitCode == 0 ? "Game closed." : $"Game exited with code {process.ExitCode}.");
            if (native is not null)
            {
                var ended = DateTime.Now;
                var log = fixesLog ?? SessionReport.FindLog(native.LogsFolder, started);
                var report = await Task.Run(() => SessionReport.Analyze(log, exitCode, started, ended, native.Work));
                ShowReport(report);
                SetStatus("Last session: " + report.Summary);
            }
        }
        catch (Exception ex) when (ex is InvalidOperationException or Win32Exception or IOException or UnauthorizedAccessException)
        { SetStatus("Could not start the game: " + ex.Message); }
        finally
        {
            // If Windows cannot confirm a quit, leave the staged data alone.
            bool ended = process is null;
            if (process is not null)
            {
                try { ended = process.HasExited; }
                catch (InvalidOperationException) { ended = false; }
                catch (Win32Exception) { ended = false; }
                process.Dispose();
            }
            discord?.Dispose();
            if (ended) stage?.Dispose();
            else if (stage is not null) SetStatus("Could not confirm exit. The session's mod files were kept.");
            if (ownsLock) launchLock?.ReleaseMutex();
            launchLock?.Dispose();
            runningGame = null;
            Refresh();
            after?.Invoke(exitCode);
        }
    }
}
