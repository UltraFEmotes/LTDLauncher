using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace LTDLauncher;

/// <summary>v0.2: the save editor: an island's values (money, names, hemisphere) or one Mii's (names, personality, voice, birthday).
/// Only what was changed is written, by ltdkit, which backs the whole save up first and refuses while the game runs.</summary>
public static class ValueEditor
{
    /// <param name="defaults">A mod's settings: a button puts these values back.</param>
    /// <param name="save">Writes the changes; throws InvalidOperationException with a message for the user.</param>
    public static bool Show(Window owner, string title, string note, IReadOnlyList<SaveValue> values, Func<IReadOnlyDictionary<string, string>, Task> save,
        IReadOnlyDictionary<string, string>? defaults = null)
    {
        var read = new Dictionary<string, Func<string>>();
        var rows = new StackPanel();
        foreach (var v in values)
        {
            var grid = new Grid { Margin = new Thickness(0, 9, 0, 0) };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(230) });
            var text = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0), Children = { new TextBlock { Text = v.Label, Style = (Style)owner.FindResource("SettingLabel") } } };
            if (v.Hint.Length > 0) text.Children.Add(new TextBlock { Text = v.Hint, Style = (Style)owner.FindResource("CardHint") });
            FrameworkElement control;
            if (v.Kind == "enum")
            {
                var list = v.Choices.Select(c => new SettingChoice(c.Key, c.Label)).ToList();
                if (list.All(c => c.Value != v.Value)) list.Insert(0, new SettingChoice(v.Value, "(not set)"));
                var combo = new ComboBox { DisplayMemberPath = nameof(SettingChoice.Label), ItemsSource = list, SelectedItem = list.First(c => c.Value == v.Value) };
                read[v.Key] = () => ((SettingChoice)combo.SelectedItem).Value;
                control = combo;
            }
            else if (v.Kind == "toggle")
            {
                var tick = new CheckBox { IsChecked = v.Value == "on", Content = v.Value == "on" ? "On" : "Off" };
                tick.Click += (_, _) => tick.Content = tick.IsChecked == true ? "On" : "Off";
                read[v.Key] = () => tick.IsChecked == true ? "on" : "off";
                control = tick;
            }
            else if (v.Kind == "multi")
            {
                var on = v.Value.Split('|');
                var ticks = v.Choices.Select(c => new CheckBox { Content = c.Label, IsChecked = on.Contains(c.Key), Margin = new Thickness(0, 2, 0, 2) }).ToArray();
                var list = new StackPanel();
                foreach (var t in ticks) list.Children.Add(t);
                read[v.Key] = () => string.Join('|', v.Choices.Where((_, i) => ticks[i].IsChecked == true).Select(c => c.Key));
                control = list;
            }
            else if (v.Kind == "color")
            {
                var colour = (Color)ColorConverter.ConvertFromString(v.Value);
                var chip = new Border { Width = 34, Height = 22, CornerRadius = new CornerRadius(6), BorderThickness = new Thickness(1.5), Margin = new Thickness(0, 0, 9, 0) };
                chip.SetResourceReference(Border.BorderBrushProperty, "FieldEdge");
                var code = new TextBlock { VerticalAlignment = VerticalAlignment.Center };
                void Use(Color c) { chip.Background = new SolidColorBrush(c); code.Text = $"#{c.R:X2}{c.G:X2}{c.B:X2}"; }
                Use(colour);
                var pick = new Button { MinHeight = 36, Padding = new Thickness(8, 4, 8, 4), Content = new StackPanel { Orientation = Orientation.Horizontal, Children = { chip, code } } };
                pick.Click += (_, _) => Use(colour = ColourPicker.Ask(Window.GetWindow(pick)!, v.Label, colour, Use) ?? colour);
                read[v.Key] = () => code.Text;
                control = pick;
            }
            else if (v.Kind is "int" or "slider" && (v.Kind == "slider" || v.Max - v.Min <= 200) && int.TryParse(v.Value, out int now) && now >= v.Min && now <= v.Max)
            {
                var number = new TextBlock { MinWidth = 40, Text = v.Value, TextAlignment = TextAlignment.Right, FontWeight = FontWeights.Bold, VerticalAlignment = VerticalAlignment.Center };
                DockPanel.SetDock(number, Dock.Right);
                var slider = new Slider { Minimum = v.Min, Maximum = v.Max, Value = now, TickFrequency = v.Step, IsSnapToTickEnabled = true, SmallChange = v.Step, LargeChange = Math.Max(v.Step, (v.Max - v.Min) / 10) };
                slider.ValueChanged += (_, e) => number.Text = e.NewValue.ToString("0", CultureInfo.InvariantCulture);
                System.Windows.Automation.AutomationProperties.SetName(slider, v.Label);
                read[v.Key] = () => slider.Value.ToString("0", CultureInfo.InvariantCulture);
                control = new DockPanel { Children = { number, slider } };
            }
            else
            {
                var box = new TextBox { Text = v.Value, MaxLength = v.Kind == "text" ? Math.Max(v.Max, v.Value.Length) : 12, FontSize = 15 };
                read[v.Key] = () => v.Kind == "text" ? box.Text : box.Text.Trim().Replace(",", "").Replace(" ", "");
                control = box;
                if (v.Kind == "money")
                {
                    var most = new Button { Content = "Max", FontSize = 13, Width = 58, Height = 36, MinHeight = 34, Padding = new Thickness(4), Margin = new Thickness(6, 0, 0, 0) };
                    DockPanel.SetDock(most, Dock.Right);
                    most.Click += (_, _) => box.Text = v.Max.ToString(CultureInfo.InvariantCulture);
                    control = new DockPanel { Children = { most, box } };
                }
                System.Windows.Automation.AutomationProperties.SetName(box, v.Label);
            }
            control.VerticalAlignment = VerticalAlignment.Center;
            System.Windows.Automation.AutomationProperties.SetName(control, v.Label);
            Grid.SetColumn(control, 1);
            grid.Children.Add(text); grid.Children.Add(control);
            rows.Children.Add(grid);
        }

        var problem = new TextBlock { FontSize = 13, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 10, 0, 0) };
        problem.SetResourceReference(TextBlock.ForegroundProperty, "Problem");
        var ok = new Button { Content = "Save", Width = 110, Height = 40, Tag = "wave", Margin = new Thickness(0, 0, 8, 0) };
        ok.SetResourceReference(Control.BackgroundProperty, "Gold"); ok.SetResourceReference(Control.ForegroundProperty, "GoldInk");
        var cancel = new Button { Content = "Cancel", Width = 110, Height = 40, IsCancel = true };
        var buttons = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Children = { ok, cancel } };
        var foot = new DockPanel { Margin = new Thickness(0, 12, 0, 0) };
        Button? reset = null;
        if (defaults is not null)
        {
            reset = new Button { Content = "Reset to default", Width = 160, Height = 40, IsEnabled = values.Any(v => v.Value != defaults[v.Key]) };
            DockPanel.SetDock(reset, Dock.Left);
            foot.Children.Add(reset);
        }
        foot.Children.Add(buttons);
        var bottom = new StackPanel { Margin = new Thickness(0, 4, 0, 0), Children = { problem, foot } };
        DockPanel.SetDock(bottom, Dock.Bottom);
        var top = new StackPanel { Children = { new TextBlock { Text = title, FontSize = 22, FontWeight = FontWeights.Bold, TextWrapping = TextWrapping.Wrap }, new TextBlock { Text = note, Style = (Style)owner.FindResource("CardHint") } } };
        DockPanel.SetDock(top, Dock.Top);
        var window = new Window
        {
            Title = title, Owner = owner, Width = 560, SizeToContent = SizeToContent.Height, MaxHeight = Math.Max(420, SystemParameters.WorkArea.Height - 60), ResizeMode = ResizeMode.NoResize,
            WindowStartupLocation = WindowStartupLocation.CenterOwner, ShowInTaskbar = false,
            Content = new DockPanel { Margin = new Thickness(22), Children = { top, bottom, new ScrollViewer { Content = new Border { Child = rows, Padding = new Thickness(0, 0, 10, 0) }, VerticalScrollBarVisibility = ScrollBarVisibility.Auto } } }
        };
        LookTheme.Dress(window);
        bool busy = false;
        window.Closing += (_, e) => e.Cancel = busy;
        ok.Click += async (_, _) => await Finish(v => read[v.Key]());
        if (reset is not null) reset.Click += async (_, _) => await Finish(v => defaults![v.Key]);
        async Task Finish(Func<SaveValue, string> value)
        {
            var changes = values.Select(v => (v.Key, Now: value(v), v.Value)).Where(x => x.Now != x.Value).ToDictionary(x => x.Key, x => x.Now);
            if (changes.Count == 0) { window.DialogResult = false; return; }
            busy = true; ok.IsEnabled = cancel.IsEnabled = rows.IsEnabled = false; problem.Text = "";
            try { await save(changes); busy = false; window.DialogResult = true; }
            catch (Exception e) when (e is InvalidOperationException or System.IO.IOException or System.ComponentModel.Win32Exception) { problem.Text = e.Message.Trim().Split('\n').Last(); }
            finally { busy = false; ok.IsEnabled = cancel.IsEnabled = rows.IsEnabled = true; }
        }
        return window.ShowDialog() == true;
    }
}

/// <summary>v0.2: choose one of an island's Miis (whom a Mii file replaces).</summary>
public static class MiiPicker
{
    public static MiiEntry? Ask(Window owner, string title, string message, IReadOnlyList<MiiEntry> miis)
    {
        var list = new ListBox { MaxHeight = 340, FontSize = 16, Margin = new Thickness(0, 12, 0, 0), Padding = new Thickness(4) };
        foreach (var m in miis) list.Items.Add(new ListBoxItem { Content = m.Name.Length > 0 ? m.Name : "(no name)", Tag = m, Padding = new Thickness(10, 6, 10, 6) });
        var ok = new Button { Content = "Replace", Width = 120, Height = 40, IsDefault = true, IsEnabled = false, Margin = new Thickness(0, 0, 8, 0) };
        var cancel = new Button { Content = "Cancel", Width = 110, Height = 40, IsCancel = true };
        var panel = new StackPanel { Margin = new Thickness(22), Children =
        {
            new TextBlock { Text = title, FontSize = 22, FontWeight = FontWeights.Bold, TextWrapping = TextWrapping.Wrap }, new TextBlock { Text = message, Style = (Style)owner.FindResource("CardHint") }, list,
            new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 14, 0, 0), Children = { ok, cancel } }
        } };
        var window = new Window { Title = title, Owner = owner, Width = 440, SizeToContent = SizeToContent.Height, ResizeMode = ResizeMode.NoResize, WindowStartupLocation = WindowStartupLocation.CenterOwner, ShowInTaskbar = false, Content = panel };
        LookTheme.Dress(window);
        list.SelectionChanged += (_, _) => ok.IsEnabled = list.SelectedItem is not null;
        list.MouseDoubleClick += (_, _) => { if (list.SelectedItem is not null) window.DialogResult = true; };
        ok.Click += (_, _) => window.DialogResult = true;
        return window.ShowDialog() == true ? (list.SelectedItem as ListBoxItem)?.Tag as MiiEntry : null;
    }
}
