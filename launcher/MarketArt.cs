using System.Windows;
using System.Windows.Media;

namespace LTDLauncher;

/// <summary>The marketplace's categories as pictures: a colour and a small shape each (24 x 24, filled). The shapes are our own.</summary>
public static class MarketArt
{
    static readonly (string Kind, string Colour, string Shape)[] Kinds =
    [
        (Market.All, "#FFE9A8", "M5,3 H9 A2,2 0 0 1 11,5 V9 A2,2 0 0 1 9,11 H5 A2,2 0 0 1 3,9 V5 A2,2 0 0 1 5,3 Z M15,3 H19 A2,2 0 0 1 21,5 V9 A2,2 0 0 1 19,11 H15 A2,2 0 0 1 13,9 V5 A2,2 0 0 1 15,3 Z M5,13 H9 A2,2 0 0 1 11,15 V19 A2,2 0 0 1 9,21 H5 A2,2 0 0 1 3,19 V15 A2,2 0 0 1 5,13 Z M15,13 H19 A2,2 0 0 1 21,15 V19 A2,2 0 0 1 19,21 H15 A2,2 0 0 1 13,19 V15 A2,2 0 0 1 15,13 Z"),
        ("Miis", "#FFA3BE", "M12,2.5 A5,5 0 1 1 11.99,2.5 Z M3.5,21.5 C3.5,15.5 7.5,13.8 12,13.8 C16.5,13.8 20.5,15.5 20.5,21.5 Z"),
        ("Clothes", "#C3B0F7", "M8.2,3 L2.5,6 L4.6,11.4 L7,10.4 V20 A1.2,1.2 0 0 0 8.2,21.2 H15.8 A1.2,1.2 0 0 0 17,20 V10.4 L19.4,11.4 L21.5,6 L15.8,3 C15,6.3 9,6.3 8.2,3 Z"),
        ("Island", "#8FDB9D", "M1.5,20.5 C4,13.5 9.5,12.5 12.5,16 C15,13 20,14 22.5,20.5 Z M12.2,13.2 C12.6,10.5 12.2,9 11.4,7.6 C9.4,6.8 7.4,7.4 6.4,9.6 C5.6,6.4 8,4.6 10.6,5.2 C10.2,3.4 11.6,2.2 13.6,2.6 C12.8,3.4 12.6,4.2 12.9,4.9 C15.4,3.4 18.2,4.8 18.4,8 C16.8,6.4 15,6.2 13.4,7.2 C14.4,9 14.6,11 14.2,13.4 Z"),
        ("Items", "#FF9E8A", "M3,7.5 H21 V11.8 H3 Z M4.5,13 H11.2 V21.5 H6 A1.5,1.5 0 0 1 4.5,20 Z M12.8,13 H19.5 V20 A1.5,1.5 0 0 1 18,21.5 H12.8 Z M12,7.2 C7,7.4 5.4,2.4 8.4,2.2 C10.8,2 11.8,5 12,7.2 C12.2,5 13.2,2 15.6,2.2 C18.6,2.4 17,7.4 12,7.2 Z"),
        ("Buildings", "#E8C39A", "M12,2.5 L22.5,11.5 H19.5 V20 A1.5,1.5 0 0 1 18,21.5 H14.2 V15 H9.8 V21.5 H6 A1.5,1.5 0 0 1 4.5,20 V11.5 H1.5 Z"),
        ("Gameplay", "#FFBB63", "M12,2 L14.9,8.4 L21.9,9.2 L16.7,13.9 L18.1,20.8 L12,17.3 L5.9,20.8 L7.3,13.9 L2.1,9.2 L9.1,8.4 Z"),
        ("Sounds", "#86D2F2", "M9,4.6 L20.5,2.4 V15.6 A3.2,2.8 0 1 1 18,12.9 V7.4 L11.5,8.7 V18.4 A3.2,2.8 0 1 1 9,15.7 Z"),
        ("Menus & text", "#FFE27A", "M4.5,3 H19.5 A2.5,2.5 0 0 1 22,5.5 V13.5 A2.5,2.5 0 0 1 19.5,16 H12.5 L7,21 V16 H4.5 A2.5,2.5 0 0 1 2,13.5 V5.5 A2.5,2.5 0 0 1 4.5,3 Z"),
        ("Whole game", "#9FD8CC", "M10,2 C10.6,7.4 12.6,9.4 18,10 C12.6,10.6 10.6,12.6 10,18 C9.4,12.6 7.4,10.6 2,10 C7.4,9.4 9.4,7.4 10,2 Z M18.5,13.5 C18.8,16.4 19.6,17.2 22.5,17.5 C19.6,17.8 18.8,18.6 18.5,21.5 C18.2,18.6 17.4,17.8 14.5,17.5 C17.4,17.2 18.2,16.4 18.5,13.5 Z"),
        (Market.Other, "#D8D0BC", "M5,9.5 A2.5,2.5 0 1 1 4.99,9.5 Z M12,9.5 A2.5,2.5 0 1 1 11.99,9.5 Z M19,9.5 A2.5,2.5 0 1 1 18.99,9.5 Z")
    ];
    static readonly Dictionary<string, (Brush Colour, Geometry Shape)> Made = Kinds.ToDictionary(k => k.Kind, k =>
    {
        var brush = new SolidColorBrush(LookSettings.Of(k.Colour)); brush.Freeze();
        var shape = Geometry.Parse(k.Shape).Clone(); shape.Freeze();
        return ((Brush)brush, shape);
    });
    public static Brush Colour(string kind) => Made.GetValueOrDefault(kind, Made[Market.Other]).Colour;
    public static Geometry Shape(string kind) => Made.GetValueOrDefault(kind, Made[Market.Other]).Shape;
}

/// <summary>The shop's striped awning, in the look's own colours, as wide as its place. Always an odd number of stripes, so both ends match.</summary>
public sealed class Awning : FrameworkElement
{
    protected override void OnRender(DrawingContext to)
    {
        double w = ActualWidth, h = ActualHeight;
        if (w < 40 || h < 20) return;
        int count = Math.Max(3, (int)Math.Round(w / 46)); if (count % 2 == 0) count++;
        double each = w / count, round = each / 2, straight = h - 5 - Math.Min(round, h * 0.4), drop = Math.Min(round, h * 0.4), slant = 13;
        var one = (Brush)FindResource("ScrollThumb"); var two = (Brush)FindResource("Cream");
        var edge = new Pen((Brush)FindResource("ButtonEdge"), 1.5) { LineJoin = PenLineJoin.Round }; edge.Freeze();
        var shade = new SolidColorBrush(Color.FromArgb(0x30, 0x40, 0x22, 0x08)); shade.Freeze();
        foreach (bool shadow in new[] { true, false })
            for (int i = 0; i < count; i++)
            {
                // the cloth leans towards you: a little narrower at the top than at the hem
                double Top(double x) => slant + x * (w - 2 * slant) / w;
                double left = i * each, right = left + each, y = shadow ? 5 : 0;
                var g = new StreamGeometry();
                using (var c = g.Open())
                {
                    c.BeginFigure(new Point(Top(left), y), true, true);
                    c.LineTo(new Point(Top(right), y), true, true);
                    c.LineTo(new Point(right, y + straight), true, true);
                    c.ArcTo(new Point(left, y + straight), new Size(round, drop), 0, false, SweepDirection.Clockwise, true, true);
                }
                g.Freeze();
                to.DrawGeometry(shadow ? shade : i % 2 == 0 ? one : two, shadow ? null : edge, g);
            }
    }
}

/// <summary>A mod's picture, always 16:9 with round corners. Without a picture: its category's colour and shape.</summary>
public sealed class MarketPicture : FrameworkElement
{
    public static readonly DependencyProperty SourceProperty = DependencyProperty.Register(nameof(Source), typeof(ImageSource), typeof(MarketPicture), new FrameworkPropertyMetadata(null, FrameworkPropertyMetadataOptions.AffectsRender));
    public static readonly DependencyProperty KindProperty = DependencyProperty.Register(nameof(Kind), typeof(string), typeof(MarketPicture), new FrameworkPropertyMetadata(Market.Other, FrameworkPropertyMetadataOptions.AffectsRender));
    public static readonly DependencyProperty RoundProperty = DependencyProperty.Register(nameof(Round), typeof(CornerRadius), typeof(MarketPicture), new FrameworkPropertyMetadata(new CornerRadius(14), FrameworkPropertyMetadataOptions.AffectsRender));
    public ImageSource? Source { get => (ImageSource?)GetValue(SourceProperty); set => SetValue(SourceProperty, value); }
    public string Kind { get => (string)GetValue(KindProperty); set => SetValue(KindProperty, value); }
    public CornerRadius Round { get => (CornerRadius)GetValue(RoundProperty); set => SetValue(RoundProperty, value); }

    protected override Size MeasureOverride(Size space)
    {
        double w = double.IsInfinity(space.Width) ? 320 : space.Width;
        return new Size(w, w * 9 / 16);
    }
    protected override Size ArrangeOverride(Size space) => new(space.Width, space.Width * 9 / 16);

    protected override void OnRender(DrawingContext to)
    {
        double w = ActualWidth, h = ActualHeight;
        if (w < 8 || h < 8) return;
        var box = Box(w, h, Round);
        to.DrawGeometry(MarketArt.Colour(Kind), null, box);
        if (Source is { } picture)
        {
            to.DrawGeometry(new ImageBrush(picture) { Stretch = Stretch.UniformToFill }, null, box);
            return;
        }
        double size = h * 0.5;
        to.PushTransform(new MatrixTransform(size / 24, 0, 0, size / 24, (w - size) / 2, (h - size) / 2));
        to.PushOpacity(0.55);
        to.DrawGeometry(Brushes.White, null, MarketArt.Shape(Kind));
        to.Pop(); to.Pop();
    }

    static Geometry Box(double w, double h, CornerRadius r)
    {
        var g = new StreamGeometry();
        using (var c = g.Open())
        {
            void Corner(double x, double y, double size) { if (size > 0) c.ArcTo(new Point(x, y), new Size(size, size), 0, false, SweepDirection.Clockwise, true, true); }
            c.BeginFigure(new Point(r.TopLeft, 0), true, true);
            c.LineTo(new Point(w - r.TopRight, 0), true, true); Corner(w, r.TopRight, r.TopRight);
            c.LineTo(new Point(w, h - r.BottomRight), true, true); Corner(w - r.BottomRight, h, r.BottomRight);
            c.LineTo(new Point(r.BottomLeft, h), true, true); Corner(0, h - r.BottomLeft, r.BottomLeft);
            c.LineTo(new Point(0, r.TopLeft), true, true); Corner(r.TopLeft, 0, r.TopLeft);
        }
        g.Freeze();
        return g;
    }
}
