using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Shapes;
using System.Windows.Threading;
using Microsoft.Win32;
using Path = System.IO.Path;

namespace LTDLauncher;

/// <summary>v0.2: Settings > Look (LookSettings, LookTheme, MenuBackground): every change shows and is saved at once.</summary>
public partial class MainWindow
{
    LookSettings look = new();
    readonly List<Action> lookRows = [];
    DispatcherTimer? lookSave;
    bool loadingLook;
    FontFamily? gameFont;
    Cursor? gamePointer;

    public LookSettings CurrentLook => look;

    static LookSettings FirstLook() => File.Exists(LookSettings.FilePath) ? LookSettings.Read(LookSettings.FilePath)
        : new() { Animate = SystemParameters.ClientAreaAnimation };       // (Windows' own "Animation effects" switch, until the user chooses here)

    public void ShowLook(LookSettings next)
    {
        look = next.Checked();
        var r = Application.Current.Resources;
        LookTheme.Apply(look, r);
        Backdrop.Show(look);
        KeepPage();
        if (Backdrop.PictureColour() is { } under) r["BackInk"] = new SolidColorBrush(LookTheme.Best(under));
        r["MenuFont"] = look.Font == "game" && gameFont is not null ? gameFont
            : look.Font is "game" or "launcher" ? LauncherFont : new FontFamily(look.Font + ", Segoe UI");
        r["PointerCursor"] = look.GamePointer && gamePointer is not null ? gamePointer : Cursors.Arrow;
        r["HandCursor"] = look.GamePointer && gamePointer is not null ? gamePointer : Cursors.Hand;
        Page.LayoutTransform = look.TextSize == 100 ? Transform.Identity : new ScaleTransform(look.TextSize / 100.0, look.TextSize / 100.0);
        LogoArea.Visibility = look.Logo ? Visibility.Visible : Visibility.Collapsed;
        loadingLook = true;
        foreach (var row in lookRows) row();
        loadingLook = false;
    }

    static readonly FontFamily LauncherFont = new("Arial Rounded MT Bold, Segoe UI Variable Display, Segoe UI");

    void ChangeLook(LookSettings next, bool own = true)
    {
        if (loadingLook) return;
        ShowLook(own ? next with { Theme = "My own" } : next);
        if (previewOnly) return;
        if (lookSave is null)
        {
            lookSave = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(400) };       // (a slider being dragged is one save, not fifty)
            lookSave.Tick += (_, _) => SaveLook();
        }
        lookSave.Stop(); lookSave.Start();
    }

    void SaveLook()
    {
        if (lookSave?.IsEnabled != true) return;
        lookSave.Stop();
        try { look.Write(LookSettings.FilePath); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { SetStatus("The look could not be saved: " + e.Message); }
    }

    /// <summary>The background moves only where somebody can see it.</summary>
    void WatchBackdrop()
    {
        Backdrop.Running = !previewOnly && WindowState != WindowState.Minimized && runningGame is null && !lastOccupied;
        KeepPage();
    }

    /// <summary>While the background moves, the page over it is kept as a picture (redrawn only when it changes): without that,
    /// every step drew all of it again (89% of a processor core, 7% with it).</summary>
    void KeepPage()
    {
        if (Backdrop.Moving == Page.CacheMode is not null) return;
        double scale = VisualTreeHelper.GetDpi(this).DpiScaleX;
        Page.CacheMode = Backdrop.Moving ? new BitmapCache(scale) { SnapsToDevicePixels = true } : null;
        TitleBar.CacheMode = Backdrop.Moving ? new BitmapCache(scale) { SnapsToDevicePixels = true } : null;
    }

    void PickColour(string title, Color now, Func<Color, LookSettings> with)
    {
        var before = look;
        if (ColourPicker.Ask(this, title, now, c => ShowLook(with(c))) is { } c) ChangeLook(with(c));
        else ShowLook(before);
    }

    void BuildLookUi()
    {
        LookHost.Children.Add(new TextBlock { Text = "Look", Style = (Style)FindResource("CardTitle") });
        LookHost.Children.Add(new TextBlock { Text = "How the launcher looks. Everything here shows and is saved at once.", Style = (Style)FindResource("CardHint") });

        var themes = new System.Windows.Controls.Primitives.UniformGrid { Columns = 4, Margin = new Thickness(-3, 9, -3, 0) };
        foreach (var t in LookSettings.Themes)
        {
            var dot = new Ellipse { Width = 20, Height = 20, StrokeThickness = 4, Margin = new Thickness(0, 0, 7, 0), Stroke = new SolidColorBrush(LookSettings.Of(t.Buttons)),
                Fill = t.Fill == "two" ? new LinearGradientBrush(LookSettings.Of(t.Backdrop), LookSettings.Of(t.Backdrop2), 90) : new SolidColorBrush(LookSettings.Of(t.Backdrop)) };
            var b = new Button { Content = new StackPanel { Orientation = Orientation.Horizontal, Children = { dot, new TextBlock { Text = t.Theme, VerticalAlignment = VerticalAlignment.Center } } },
                FontSize = 13, Height = 42, Padding = new Thickness(6, 4, 6, 7), Margin = new Thickness(3, 0, 3, 6) };
            System.Windows.Automation.AutomationProperties.SetName(b, "Theme " + t.Theme);
            b.Click += (_, _) => ChangeLook(look with { Theme = t.Theme, Fill = t.Fill, Backdrop = t.Backdrop, Backdrop2 = t.Backdrop2, Pattern = t.Pattern, Buttons = t.Buttons, Panels = t.Panels, Text = t.Text }, own: false);
            lookRows.Add(() => { b.Tag = look.Theme == t.Theme ? "wave" : null; b.SetResourceReference(BackgroundProperty, look.Theme == t.Theme ? "Gold" : "Cream"); b.SetResourceReference(ForegroundProperty, look.Theme == t.Theme ? "GoldInk" : "Ink"); });
            themes.Children.Add(b);
        }
        LookHost.Children.Add(themes);

        var actions = new WrapPanel { Margin = new Thickness(0, 4, 0, 2) };
        void Action(string text, double width, string tip, Action run)
        {
            var b = new Button { Content = text, Width = width, Height = 42, ToolTip = tip, FontSize = 13, Padding = new Thickness(6, 4, 6, 7), Margin = new Thickness(0, 0, 6, 6) };
            b.Click += (_, _) => run();
            actions.Children.Add(b);
        }
        Action("One colour for all...", 164, "Pick one colour; the background, buttons and panels follow it.", () => PickColour("One colour for all", LookSettings.Of(look.Backdrop), c => look.FromColour(c)));
        Action("Surprise me", 116, "A new look at random.", () =>
        {
            var r = Random.Shared;
            ChangeLook(look.FromColour(LookTheme.FromHsl(r.Next(360), 0.45 + r.NextDouble() * 0.5, r.Next(4) == 0 ? 0.14 + r.NextDouble() * 0.06 : 0.5 + r.NextDouble() * 0.22)));
        });
        Action("Save look...", 112, "Keep this look as a file, to share it or load it later.", SaveLookFile);
        Action("Load look...", 112, "A .ltdllook file.", () =>
        {
            var pick = new OpenFileDialog { Title = "Load a look", Filter = "LTDLauncher look (*.ltdllook)|*.ltdllook" };
            if (pick.ShowDialog(this) == true) LoadLookFile(pick.FileName);
        });
        Action("Reset", 82, "The launcher's normal look.", () => ChangeLook(new(), own: false));
        LookHost.Children.Add(actions);

        Colour("Background", "", () => LookSettings.Of(look.Backdrop),
            c => look with { Backdrop = LookSettings.Hex(c), Pattern = LookSettings.Themes.Any(t => t.Pattern == look.Pattern) ? "auto" : look.Pattern });
        var second = Colour("Second background colour", "", () => LookSettings.Of(look.Backdrop2), c => look with { Backdrop2 = LookSettings.Hex(c) });
        lookRows.Add(() => second.Visibility = look.Fill == "two" ? Visibility.Visible : Visibility.Collapsed);
        Colour("Pattern", "Automatic: a shade of the background.", () => look.PatternColour(), c => look with { Pattern = LookSettings.Hex(c) }, () => look.Pattern == "auto", () => look with { Pattern = "auto" });
        Colour("Buttons", "", () => LookSettings.Of(look.Buttons), c => look with { Buttons = LookSettings.Hex(c) });
        Colour("Panels", "", () => LookSettings.Of(look.Panels), c => look with { Panels = LookSettings.Hex(c) });
        Colour("Text", "Automatic: dark or light, whichever reads best.", () => LookTheme.Ink(look), c => look with { Text = LookSettings.Hex(c) }, () => look.Text == "auto", () => look with { Text = "auto" });

        var more = new StackPanel();
        var top = LookHost;
        LookHost.Children.Add(new Expander { Header = "Background, movement, font and more", FontSize = 15, FontWeight = FontWeights.Bold, Margin = new Thickness(0, 12, 0, 0), Content = more });
        lookInto = more;
        Choice("Background", "", [("colour", "One colour"), ("two", "Two colours"), ("picture", "A picture")], () => look.Fill, v =>
        {
            if (v == "picture" && look.Picture is null) { if (!PickPicture()) ShowLook(look); }
            else ChangeLook(look with { Fill = v });
        });
        var picture = new Button { Content = "Choose picture...", FontSize = 13, Height = 42, Padding = new Thickness(6, 4, 6, 7) };
        picture.Click += (_, _) => PickPicture();
        var pictureRow = LookRow("Picture", "", picture);
        lookRows.Add(() => pictureRow.Visibility = look.Fill == "picture" ? Visibility.Visible : Visibility.Collapsed);
        var dim = Number("Colour over the picture", "Lays the background colour over it, so text stays easy to read.", 0, 80, 5, "%", () => look.PictureDim, v => look with { PictureDim = v });
        lookRows.Add(() => dim.Visibility = pictureRow.Visibility);
        Toggle("Pattern", "The menu pattern of the game.", () => look.ShowPattern, v => look with { ShowPattern = v });
        Toggle("Moving", "The pattern slides along, as in the game. It rests while the game runs.", () => look.Animate, v => look with { Animate = v });
        Choice("Direction", "", LookSettings.Directions.Select(d => (d.Key, d.Label)).ToArray(), () => look.Direction, v => ChangeLook(look with { Direction = v }));
        Number("Speed", "100% is the game's.", 10, 500, 10, "%", () => look.Speed, v => look with { Speed = v });
        Number("Pattern size", "", 40, 300, 10, "%", () => look.PatternSize, v => look with { PatternSize = v });
        Number("Pattern strength", "", 5, 100, 5, "%", () => look.PatternStrength, v => look with { PatternStrength = v });
        Number("Pattern tilt", "", -180, 180, 5, "\u00B0", () => look.Tilt, v => look with { Tilt = v });
        Choice("Font", "", new (string, string)[] { ("game", "The game's"), ("launcher", "The launcher's") }.Concat(Fonts.SystemFontFamilies.Select(f => f.Source).Order(StringComparer.CurrentCultureIgnoreCase).Select(f => (f, f))).ToArray(),
            () => look.Font, v => ChangeLook(look with { Font = v }));
        Number("Size of everything", "", 80, 140, 5, "%", () => look.TextSize, v => look with { TextSize = v });
        Toggle("The game's pointer", "The pointing hand; off: the Windows pointer.", () => look.GamePointer, v => look with { GamePointer = v });
        Toggle("Logo on the Play page", "", () => look.Logo, v => look with { Logo = v });
        lookInto = top;
    }

    StackPanel? lookInto;

    FrameworkElement LookRow(string label, string hint, FrameworkElement control)
    {
        var grid = new Grid { Margin = new Thickness(0, 9, 0, 0) };
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(250) });
        var text = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0), Children = { new TextBlock { Text = label, Style = (Style)FindResource("SettingLabel") } } };
        if (hint.Length > 0) text.Children.Add(new TextBlock { Text = hint, Style = (Style)FindResource("CardHint"), FontWeight = FontWeights.Normal });
        System.Windows.Automation.AutomationProperties.SetName(control, label);
        Grid.SetColumn(control, 1);
        grid.Children.Add(text); grid.Children.Add(control);
        (lookInto ?? LookHost).Children.Add(grid);
        return grid;
    }

    FrameworkElement Colour(string label, string hint, Func<Color> get, Func<Color, LookSettings> with, Func<bool>? isAuto = null, Func<LookSettings>? auto = null)
    {
        var chip = new Border { Width = 34, Height = 22, CornerRadius = new CornerRadius(6), BorderThickness = new Thickness(1.5), Margin = new Thickness(0, 0, 9, 0) };
        chip.SetResourceReference(Border.BorderBrushProperty, "FieldEdge");
        var code = new TextBlock { VerticalAlignment = VerticalAlignment.Center };
        var pick = new Button { Content = new StackPanel { Orientation = Orientation.Horizontal, Children = { chip, code } }, FontSize = 13, Height = 42, Padding = new Thickness(6, 4, 6, 7), Width = auto is null ? 250 : 138 };
        pick.Click += (_, _) => PickColour(label, get(), with);
        FrameworkElement control = pick;
        Button? automatic = null;
        if (auto is not null)
        {
            automatic = new Button { Content = "Automatic", FontSize = 13, Height = 42, Padding = new Thickness(4, 4, 4, 7), Margin = new Thickness(4, 0, 0, 0), Width = 108 };
            automatic.Click += (_, _) => ChangeLook(auto());
            control = new StackPanel { Orientation = Orientation.Horizontal, Children = { pick, automatic } };
        }
        lookRows.Add(() =>
        {
            chip.Background = new SolidColorBrush(get());
            code.Text = LookSettings.Hex(get());
            if (automatic is not null) automatic.IsEnabled = !isAuto!();
        });
        var row = LookRow(label, hint, control);
        System.Windows.Automation.AutomationProperties.SetName(pick, label + " colour");
        return row;
    }

    void Toggle(string label, string hint, Func<bool> get, Func<bool, LookSettings> with)
    {
        var box = new CheckBox { Content = "On", VerticalAlignment = VerticalAlignment.Center };
        box.Click += (_, _) => ChangeLook(with(box.IsChecked == true));
        lookRows.Add(() => { box.IsChecked = get(); box.Content = get() ? "On" : "Off"; });
        LookRow(label, hint, box);
    }

    FrameworkElement Number(string label, string hint, int min, int max, int step, string unit, Func<int> get, Func<int, LookSettings> with)
    {
        var value = new TextBlock { Width = 52, TextAlignment = TextAlignment.Right, FontWeight = FontWeights.Bold, VerticalAlignment = VerticalAlignment.Center };
        DockPanel.SetDock(value, Dock.Right);
        var slider = new Slider { Minimum = min, Maximum = max, TickFrequency = step, IsSnapToTickEnabled = true, SmallChange = step, LargeChange = step * 2 };
        slider.ValueChanged += (_, e) => ChangeLook(with((int)Math.Round(e.NewValue)));
        lookRows.Add(() => { slider.Value = get(); value.Text = get() + unit; });
        var row = LookRow(label, hint, new DockPanel { VerticalAlignment = VerticalAlignment.Center, Children = { value, slider } });
        System.Windows.Automation.AutomationProperties.SetName(slider, label);
        return row;
    }

    void Choice(string label, string hint, (string Key, string Label)[] choices, Func<string> get, Action<string> set)
    {
        var list = choices.Select(c => new SettingChoice(c.Key, c.Label)).ToList();
        var combo = new ComboBox { DisplayMemberPath = nameof(SettingChoice.Label), VerticalAlignment = VerticalAlignment.Center, ItemsSource = list };
        combo.SelectionChanged += (_, _) => { if (!loadingLook && combo.SelectedItem is SettingChoice c && c.Value != get()) set(c.Value); };
        lookRows.Add(() => combo.SelectedItem = list.FirstOrDefault(c => c.Value == get()));
        LookRow(label, hint, combo);
    }

    bool PickPicture()
    {
        var pick = new OpenFileDialog { Title = "A picture for the background", Filter = "Pictures (*.png;*.jpg;*.jpeg;*.bmp;*.gif)|*.png;*.jpg;*.jpeg;*.bmp;*.gif" };
        if (pick.ShowDialog(this) != true) return false;
        try
        {   // the launcher keeps its own copy: the look survives the picture being moved
            var kept = Path.Combine(Path.GetDirectoryName(LookSettings.FilePath)!, "background-" + DateTime.Now.ToString("yyyyMMdd-HHmmss") + Path.GetExtension(pick.FileName).ToLowerInvariant());
            Directory.CreateDirectory(Path.GetDirectoryName(kept)!);
            File.Copy(pick.FileName, kept, overwrite: true);
            var old = look.Picture;
            ChangeLook(look with { Fill = "picture", Picture = kept });
            if (Backdrop.PictureColour() is null)
            {
                ChangeLook(look with { Fill = "colour", Picture = null });
                File.Delete(kept);
                SetStatus("That picture could not be read.");
                return false;
            }
            if (old is not null && Path.GetFileName(old).StartsWith("background-", StringComparison.Ordinal) && Path.GetDirectoryName(old) == Path.GetDirectoryName(kept)) File.Delete(old);
            return true;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { SetStatus("That picture could not be used: " + e.Message); return false; }
    }

    void SaveLookFile()
    {
        var to = new SaveFileDialog { Title = "Save this look", FileName = Safe(look.Theme) + ".ltdllook", Filter = "LTDLauncher look (*.ltdllook)|*.ltdllook" };
        if (to.ShowDialog(this) != true) return;
        try
        {   // (a picture stays on this PC: its path would mean nothing to anybody else, and shows the user's name)
            (look with { Picture = null, Fill = look.Fill == "picture" ? "colour" : look.Fill, Theme = Path.GetFileNameWithoutExtension(to.FileName) }).Write(to.FileName);
            SetStatus($"Saved the look to {to.FileName}." + (look.Fill == "picture" ? " The background picture is not part of it." : ""));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { SetStatus("The look could not be saved: " + e.Message); }
    }

    void LoadLookFile(string file)
    {
        try
        {
            if (new FileInfo(file).Length > 100_000) throw new JsonException();
            var loaded = LookSettings.Parse(File.ReadAllText(file));
            ChangeLook(loaded with { Picture = look.Picture, Fill = loaded.Fill == "picture" ? "colour" : loaded.Fill }, own: false);
            SetStatus($"Loaded the look {look.Theme}.");
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException) { SetStatus("That file is not a look of this launcher."); }
    }
}
