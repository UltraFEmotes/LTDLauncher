using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace LTDLauncher;

/// <summary>v0.9: Profile > Manage. New / Import a profile, "no mods on this profile", and the profile's backups with Restore.</summary>
public static class ProfileDialog
{
    public static void Show(Window owner, Profiles profiles, string name, bool gameRunning, Action newProfile, Action importProfile)
    {
        var dir = profiles.PathOf(name);
        var panel = new StackPanel { Margin = new Thickness(20) };
        var window = new Window
        {
            Title = "Profile " + name, Owner = owner, Content = new ScrollViewer { Content = panel, VerticalScrollBarVisibility = ScrollBarVisibility.Auto },
            Width = 540, Height = 590, ResizeMode = ResizeMode.CanResize, WindowStartupLocation = WindowStartupLocation.CenterOwner, ShowInTaskbar = false
        };
        LookTheme.Dress(window);
        TextBlock Heading(string t) => new() { Text = t, FontWeight = FontWeights.Bold, FontSize = 17, Margin = new Thickness(0, 12, 0, 4) };
        var status = new TextBlock { TextWrapping = TextWrapping.Wrap, FontSize = 13, Margin = new Thickness(0, 8, 0, 0), Foreground = (Brush)Application.Current.Resources["Muted"] };

        panel.Children.Add(new TextBlock { Text = Profiles.HasIsland(dir) ? "An island save." : "No island yet: the game starts a new one.", FontSize = 13 });
        var top = new WrapPanel { Margin = new Thickness(0, 10, 0, 0) };
        Button Btn(string t, double w) => new() { Content = t, Width = w, Height = 40, FontSize = 14, Padding = new Thickness(6, 4, 6, 7), Margin = new Thickness(0, 0, 8, 6) };
        var bNew = Btn("New profile...", 152); var bImport = Btn("Import save...", 152); var bOpen = Btn("Open folder", 134);
        bNew.Click += (_, _) => { window.Close(); newProfile(); };
        bImport.Click += (_, _) => { window.Close(); importProfile(); };
        bOpen.Click += (_, _) => { try { Process.Start(new ProcessStartInfo("explorer.exe", "\"" + dir + "\"") { UseShellExecute = false }); } catch (Exception) { } };
        top.Children.Add(bNew); top.Children.Add(bImport); top.Children.Add(bOpen);
        panel.Children.Add(top);

        panel.Children.Add(Heading("Mods"));
        var noMods = new CheckBox { Content = new TextBlock { Text = "No mods on this profile (visits with mods ticked are refused)", TextWrapping = TextWrapping.Wrap }, IsChecked = Profiles.NoMods(dir), FontSize = 14 };
        noMods.Click += (_, _) =>
        {
            try { Profiles.SetNoMods(dir, noMods.IsChecked == true); status.Text = noMods.IsChecked == true ? "This profile now refuses mods." : "Mods are allowed on this profile again."; }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { status.Text = e.Message; }
        };
        panel.Children.Add(noMods);

        panel.Children.Add(Heading("Backups"));
        panel.Children.Add(new TextBlock { Text = "Made before each visit with mods (the last 5), and before each change to the save (Miis, save editor, import). Restoring keeps the current save as a backup first.",
                                           TextWrapping = TextWrapping.Wrap, FontSize = 13 });
        var list = new ListBox { Height = 180, Margin = new Thickness(0, 6, 0, 6), FontSize = 13 };
        void Fill()
        {
            list.Items.Clear();
            foreach (var b in Profiles.Backups(dir))
                list.Items.Add(new ListBoxItem { Content = $"{b.Time:d MMM yyyy HH:mm:ss}   {b.Label}", Tag = b });
            if (list.Items.Count == 0) list.Items.Add(new ListBoxItem { Content = "(no backups yet)", IsEnabled = false });
        }
        Fill();
        panel.Children.Add(list);
        var restore = Btn("Restore", 110);
        restore.IsEnabled = !gameRunning;
        if (gameRunning) status.Text = "Close the game to restore a backup.";
        restore.Click += (_, _) =>
        {
            if (list.SelectedItem is not ListBoxItem { Tag: Profiles.Backup b }) { status.Text = "Pick a backup first."; return; }
            if (MessageBox.Show(window, $"Put this backup back into {name}?\n\n{b.Time:d MMM yyyy HH:mm:ss}  {b.Label}\n\nThe current save is kept as a backup first.",
                    "Restore backup", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
            try { var kept = profiles.Restore(dir, b); status.Text = "Restored. The save from before is in " + kept; Fill(); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException) { status.Text = "Restore failed: " + e.Message; }
        };
        panel.Children.Add(restore);
        panel.Children.Add(status);
        window.ShowDialog();
    }
}
