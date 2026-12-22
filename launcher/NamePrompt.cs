using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace LTDLauncher;

/// <summary>A small "name this" dialog in the launcher's look (profile names).</summary>
public static class NamePrompt
{
    public static string? Ask(Window owner, string title, string message, string suggestion)
    {
        var box = new TextBox { Text = suggestion, FontSize = 16, Height = 36, VerticalContentAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 10, 0, 4) };
        var problem = new TextBlock { Foreground = new SolidColorBrush(Color.FromRgb(0xB0, 0x3A, 0x1E)), FontSize = 13, TextWrapping = TextWrapping.Wrap };
        var ok = new Button { Content = "OK", Width = 96, Height = 38, IsDefault = true, Margin = new Thickness(0, 0, 8, 0) };
        var cancel = new Button { Content = "Cancel", Width = 96, Height = 38, IsCancel = true };
        var buttons = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 12, 0, 0) };
        buttons.Children.Add(ok); buttons.Children.Add(cancel);
        var panel = new StackPanel { Margin = new Thickness(20) };
        panel.Children.Add(new TextBlock { Text = message, TextWrapping = TextWrapping.Wrap, FontSize = 14 });
        panel.Children.Add(box); panel.Children.Add(problem); panel.Children.Add(buttons);
        var window = new Window
        {
            Title = title, Owner = owner, Content = panel, Width = 420, SizeToContent = SizeToContent.Height, ResizeMode = ResizeMode.NoResize,
            WindowStartupLocation = WindowStartupLocation.CenterOwner, ShowInTaskbar = false,
            Background = owner.TryFindResource("Cream") as Brush ?? new SolidColorBrush(Color.FromRgb(0xFF, 0xF8, 0xE1)),
            FontFamily = owner.FontFamily
        };
        string? result = null;
        ok.Click += (_, _) =>
        {
            var name = box.Text.Trim();
            if (Profiles.CheckName(name) is { } why) { problem.Text = why; box.Focus(); return; }
            result = name;
            window.DialogResult = true;
        };
        window.Loaded += (_, _) => { box.Focus(); box.SelectAll(); Keyboard.Focus(box); };
        return window.ShowDialog() == true ? result : null;
    }
}
