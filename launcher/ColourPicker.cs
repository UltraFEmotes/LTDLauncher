using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Shapes;

namespace LTDLauncher;

/// <summary>v0.2: pick a colour: a square (strength across, brightness down), a hue bar and a #RRGGBB box. The launcher shows
/// the colour while it is being picked; Cancel puts the old one back.</summary>
public static class ColourPicker
{
    const double W = 260, H = 190, Bar = 22;
    static readonly string[] Quick = ["#FFC300", "#FF8A3D", "#EE5A47", "#FFA9C6", "#C65BCF", "#8C6BD8", "#4F6BED", "#2FA8E0", "#2BB6A8", "#4CC9A0", "#8BC34A", "#E9ECEF", "#8D99A6", "#3A3F4B", "#1B1B1B"];

    public static Color? Ask(Window owner, string title, Color start, Action<Color> preview)
    {
        var (h, s, v) = LookTheme.Hsv(start);
        var picked = start;
        bool typing = false;

        var pure = new Rectangle { Width = W, Height = H, RadiusX = 10, RadiusY = 10 };
        Rectangle Fade(Color from, Color to, double angle) => new() { Width = W, Height = H, RadiusX = 10, RadiusY = 10, Fill = new LinearGradientBrush(from, to, angle) };
        var knob = new Ellipse { Width = 16, Height = 16, StrokeThickness = 3, Stroke = Brushes.White, Effect = new System.Windows.Media.Effects.DropShadowEffect { BlurRadius = 4, ShadowDepth = 0, Opacity = 0.7 } };
        var square = new Canvas { Width = W, Height = H, Cursor = Cursors.Cross, Background = Brushes.Transparent, Children = { pure, Fade(Colors.White, Color.FromArgb(0, 255, 255, 255), 0), Fade(Color.FromArgb(0, 0, 0, 0), Colors.Black, 90), knob } };
        var rainbow = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(1, 0) };
        for (int i = 0; i <= 6; i++) rainbow.GradientStops.Add(new GradientStop(LookTheme.FromHsv(i * 60 % 360, 1, 1), i / 6.0));
        var mark = new Border { Width = 8, Height = Bar + 6, CornerRadius = new CornerRadius(4), BorderBrush = Brushes.White, BorderThickness = new Thickness(2.5), Effect = new System.Windows.Media.Effects.DropShadowEffect { BlurRadius = 4, ShadowDepth = 0, Opacity = 0.7 } };
        var hue = new Canvas { Width = W, Height = Bar, Margin = new Thickness(0, 14, 0, 0), Cursor = Cursors.Cross, Background = Brushes.Transparent,
            Children = { new Rectangle { Width = W, Height = Bar, RadiusX = 8, RadiusY = 8, Fill = rainbow }, mark } };
        var sample = new Border { Width = 58, Height = 36, CornerRadius = new CornerRadius(9), BorderThickness = new Thickness(1.5) };
        sample.SetResourceReference(Border.BorderBrushProperty, "FieldEdge");
        var hex = new TextBox { Width = 104, Height = 36, FontSize = 16, MaxLength = 7, Margin = new Thickness(9, 0, 0, 0) };
        System.Windows.Automation.AutomationProperties.SetName(hex, "Colour as #RRGGBB");

        void Show(bool writeHex)
        {
            pure.Fill = new SolidColorBrush(LookTheme.FromHsv(h, 1, 1));
            Canvas.SetLeft(knob, s * W - 8); Canvas.SetTop(knob, (1 - v) * H - 8);
            Canvas.SetLeft(mark, h / 360 * W - 4); Canvas.SetTop(mark, -3);
            sample.Background = new SolidColorBrush(picked);
            if (writeHex) { typing = true; hex.Text = LookSettings.Hex(picked); typing = false; }
            preview(picked);
        }
        void Set() { picked = LookTheme.FromHsv(h, s, v); Show(true); }
        void Drag(Canvas c, Action<Point> to)
        {
            c.MouseLeftButtonDown += (_, e) => { c.CaptureMouse(); to(e.GetPosition(c)); Set(); e.Handled = true; };
            c.MouseMove += (_, e) => { if (c.IsMouseCaptured) { to(e.GetPosition(c)); Set(); } };
            c.MouseLeftButtonUp += (_, _) => c.ReleaseMouseCapture();
        }
        Drag(square, p => { s = Math.Clamp(p.X / W, 0, 1); v = Math.Clamp(1 - p.Y / H, 0, 1); });
        Drag(hue, p => h = Math.Clamp(p.X / W, 0, 0.9999) * 360);
        void Take(Color c)
        {
            var (nh, ns, nv) = LookTheme.Hsv(c);
            if (ns > 0 && nv > 0) h = nh;                       // (a grey has no hue: the bar stays where it is)
            s = ns; v = nv; picked = c;
        }
        hex.TextChanged += (_, _) => { if (!typing && LookSettings.TryColour(hex.Text, out var c)) { Take(c); Show(false); } };

        var quick = new WrapPanel { Width = W, Margin = new Thickness(0, 12, 0, 0) };
        foreach (var q in Quick)
        {
            var c = LookSettings.Of(q);
            var dot = new Border { Width = 25, Height = 25, CornerRadius = new CornerRadius(13), Margin = new Thickness(0, 0, 7.5, 7), Background = new SolidColorBrush(c), BorderThickness = new Thickness(1.5), ToolTip = q, Cursor = Cursors.Hand };
            dot.SetResourceReference(Border.BorderBrushProperty, "Edge");
            dot.MouseLeftButtonUp += (_, _) => { Take(c); Show(true); };
            quick.Children.Add(dot);
        }
        var ok = new Button { Content = "OK", Width = 74, Height = 38, IsDefault = true, Tag = "wave", Margin = new Thickness(0, 0, 6, 0), Padding = new Thickness(6, 4, 6, 4) };
        var cancel = new Button { Content = "Cancel", Width = 88, Height = 38, IsCancel = true, Padding = new Thickness(6, 4, 6, 4) };
        var panel = new StackPanel { Margin = new Thickness(20), Children =
        {
            square, hue, quick,
            new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 6, 0, 0), Children = { sample, hex } },
            new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 16, 0, 0), Children = { ok, cancel } }
        } };
        var window = new Window { Title = title, Owner = owner, Content = panel, SizeToContent = SizeToContent.WidthAndHeight, ResizeMode = ResizeMode.NoResize, ShowInTaskbar = false,
            WindowStartupLocation = WindowStartupLocation.CenterOwner };
        LookTheme.Dress(window);
        ok.Click += (_, _) => window.DialogResult = true;
        Show(true);
        if (window.ShowDialog() == true) return picked;
        preview(start);
        return null;
    }
}
