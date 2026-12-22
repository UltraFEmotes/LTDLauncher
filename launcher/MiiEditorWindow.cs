using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace LTDLauncher;

/// <summary>v0.10: the Mii editor of the Miis tab. Tabs in the order of the game's editor; each part list in the game's order
/// with the game's icons (ltdkit mii editor-data); colours by number until the game's full palette is decoded; sliders.
/// Saving writes only the fields that changed, through ltdkit mii set (refused while the game runs, Mii.sav backed up first).</summary>
public sealed class MiiEditorWindow : Window
{
    /// <summary>Parked (19 Dec 2026, owner: not in releases until it is finished): on only with LTD_MII_EDITOR=1.</summary>
    public static bool Enabled => Environment.GetEnvironmentVariable("LTD_MII_EDITOR") == "1";

    readonly JsonElement data;
    readonly string iconFolder;
    readonly Dictionary<string, int> original, current;
    readonly Func<IReadOnlyDictionary<string, int>, string> save;
    readonly ContentControl page = new();
    readonly TextBlock status = new() { TextWrapping = TextWrapping.Wrap, FontSize = 13, VerticalAlignment = VerticalAlignment.Center };
    readonly Dictionary<string, ImageSource?> iconCache = new();
    readonly List<Button> tabButtons = new();
    static readonly Brush Picked = new SolidColorBrush(Color.FromRgb(0xFF, 0x8A, 0x1F));
    static readonly Brush Plain = new SolidColorBrush(Color.FromRgb(0xFF, 0xFB, 0xEE));
    static readonly Brush Edge = new SolidColorBrush(Color.FromRgb(0xE2, 0xB4, 0x5A));

    public MiiEditorWindow(Window owner, string miiName, JsonElement editorData, string icons, Dictionary<string, int> look,
                           Func<IReadOnlyDictionary<string, int>, string> saveChanges)
    {
        data = editorData; iconFolder = icons; original = new(look); current = new(look); save = saveChanges;
        Owner = owner; Title = "Edit look - " + miiName; Width = 1000; Height = 700; MinWidth = 760; MinHeight = 520;
        WindowStartupLocation = WindowStartupLocation.CenterOwner; ShowInTaskbar = false; FontFamily = owner.FontFamily;
        Background = owner.TryFindResource("Cream") as Brush ?? new SolidColorBrush(Color.FromRgb(0xFF, 0xF8, 0xE1));

        var tabs = new StackPanel { Margin = new Thickness(12) };
        foreach (var tab in data.GetProperty("tabs").EnumerateArray())
        {
            var name = tab.GetProperty("name").GetString()!;
            var b = new Button { Content = name, Height = 44, Margin = new Thickness(0, 0, 0, 6), FontSize = 16, Tag = tab };
            b.Click += (_, _) => ShowTab(b);
            tabButtons.Add(b); tabs.Children.Add(b);
        }
        var bottom = new DockPanel { Margin = new Thickness(12, 6, 12, 12) };
        var saveBtn = new Button { Content = "Save", Width = 120, Height = 42, Margin = new Thickness(8, 0, 0, 0), IsDefault = true };
        var cancel = new Button { Content = "Cancel", Width = 110, Height = 42, Margin = new Thickness(8, 0, 0, 0), IsCancel = true };
        var undo = new Button { Content = "Undo all", Width = 110, Height = 42, Margin = new Thickness(8, 0, 0, 0) };
        undo.Click += (_, _) => { foreach (var kv in original) current[kv.Key] = kv.Value; Redraw(); status.Text = "Back to how the Mii looked."; };
        saveBtn.Click += async (_, _) =>
        {
            var changes = current.Where(kv => !original.TryGetValue(kv.Key, out var o) || o != kv.Value).ToDictionary(kv => kv.Key, kv => kv.Value);
            if (changes.Count == 0) { Close(); return; }
            saveBtn.IsEnabled = false; status.Text = "Saving...";
            try { await System.Threading.Tasks.Task.Run(() => save(changes)); DialogResult = true; }
            catch (InvalidOperationException e) { status.Text = "Not saved: " + e.Message.Split('\n').Last(); saveBtn.IsEnabled = true; }
        };
        DockPanel.SetDock(saveBtn, Dock.Right); DockPanel.SetDock(cancel, Dock.Right); DockPanel.SetDock(undo, Dock.Right);
        bottom.Children.Add(saveBtn); bottom.Children.Add(cancel); bottom.Children.Add(undo); bottom.Children.Add(status);

        var grid = new Grid();
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(170) });
        grid.ColumnDefinitions.Add(new ColumnDefinition());
        grid.RowDefinitions.Add(new RowDefinition());
        grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        var scroll = new ScrollViewer { Content = page, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Margin = new Thickness(0, 12, 12, 0) };
        Grid.SetColumn(scroll, 1);
        Grid.SetRow(bottom, 1); Grid.SetColumnSpan(bottom, 2);
        grid.Children.Add(tabs); grid.Children.Add(scroll); grid.Children.Add(bottom);
        Content = grid;
        status.Text = "Changes are saved into the island save when you press Save (the save is backed up first).";
        if (tabButtons.Count > 0) ShowTab(tabButtons[0]);
    }

    Button? shownTab;
    void ShowTab(Button b)
    {
        shownTab = b;
        foreach (var t in tabButtons) t.Background = t == b ? Picked : Plain;
        Redraw();
    }

    static string Label(string field) => char.ToUpper(field[0]) + field[1..].Replace('_', ' ');

    void Redraw()
    {
        if (shownTab?.Tag is not JsonElement tab) return;
        var panel = new StackPanel { Margin = new Thickness(4, 0, 4, 12) };
        var fields = data.GetProperty("fields");
        foreach (var f in tab.GetProperty("fields").EnumerateArray())
        {
            var field = f.GetProperty("field").GetString()!;
            var cat = f.GetProperty("category").ValueKind == JsonValueKind.String ? f.GetProperty("category").GetString() : null;
            bool sure = field == "mole" || fields.GetProperty(field).GetProperty("sure").GetBoolean();
            var head = new TextBlock { Text = Label(field) + (sure ? "" : "   (likely)"), ToolTip = sure ? null : "Mapped from the pattern of the confirmed fields; not yet confirmed in the game.", FontWeight = FontWeights.Bold,
                                       FontSize = 15, Margin = new Thickness(0, 10, 0, 4) };
            panel.Children.Add(head);
            if (cat is not null) panel.Children.Add(PartGrid(field, cat));
            else if (field == "mole")
            {
                var c = new CheckBox { Content = "Mole", IsChecked = current.GetValueOrDefault("mole") != 0, FontSize = 14 };
                c.Click += (_, _) => current["mole"] = c.IsChecked == true ? 1 : 0;
                panel.Children.Add(c);
            }
            else
            {
                var spec = fields.GetProperty(field);
                int min = spec.GetProperty("min").GetInt32(), max = spec.GetProperty("max").GetInt32();
                var kind = spec.GetProperty("kind").GetString();
                var value = new TextBlock { Width = 60, FontSize = 14, VerticalAlignment = VerticalAlignment.Center };
                var slider = new Slider { Minimum = min, Maximum = max, IsSnapToTickEnabled = true, TickFrequency = 1, Width = 420,
                                          Value = Math.Clamp(current.GetValueOrDefault(field), min, max), VerticalAlignment = VerticalAlignment.Center };
                value.Text = current.GetValueOrDefault(field).ToString();
                slider.ValueChanged += (_, e) => { current[field] = (int)e.NewValue; value.Text = ((int)e.NewValue).ToString(); };
                var row = new StackPanel { Orientation = Orientation.Horizontal };
                row.Children.Add(slider); row.Children.Add(value);
                if (kind == "colour")
                    row.Children.Add(new TextBlock { Text = "colour no. (the full palette is not decoded yet)", FontSize = 12, Foreground = Brushes.Gray, VerticalAlignment = VerticalAlignment.Center });
                panel.Children.Add(row);
            }
        }
        page.Content = panel;
    }

    UIElement PartGrid(string field, string cat)
    {
        var wrap = new WrapPanel();
        if (!data.GetProperty("categories").TryGetProperty(cat, out var parts)) return wrap;
        int pos = 0;
        foreach (var p in parts.EnumerateArray())
        {
            pos++;
            int index = p.GetProperty("index").GetInt32();
            var icon = Icon(p.GetProperty("icon").GetString() ?? "");
            var content = icon is not null ? (UIElement)new Image { Source = icon, Width = 64, Height = 64 }
                                           : new TextBlock { Text = "#" + pos, FontSize = 14, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center };
            var b = new Button { Content = content, Width = 76, Height = 76, Margin = new Thickness(0, 0, 6, 6), Tag = index,
                                 Background = current.GetValueOrDefault(field) == index ? Picked : Plain, BorderBrush = Edge,
                                 ToolTip = $"{pos}. {p.GetProperty("name").GetString()} (part {index})" };
            b.Click += (_, _) => { current[field] = index; foreach (var o in wrap.Children.OfType<Button>()) o.Background = (int)o.Tag == index ? Picked : Plain; };
            wrap.Children.Add(b);
        }
        return wrap;
    }

    ImageSource? Icon(string name)
    {
        if (name.Length == 0) return null;
        if (iconCache.TryGetValue(name, out var cached)) return cached;
        ImageSource? img = null;
        var file = Path.Combine(iconFolder, name + ".png");
        if (File.Exists(file))
        {
            var bmp = new BitmapImage();
            bmp.BeginInit(); bmp.UriSource = new Uri(file); bmp.DecodePixelWidth = 64; bmp.CacheOption = BitmapCacheOption.OnLoad; bmp.EndInit(); bmp.Freeze();
            img = bmp;
        }
        return iconCache[name] = img;
    }
}
