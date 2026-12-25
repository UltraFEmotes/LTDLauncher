using System.Globalization;
using System.Windows;
using System.Windows.Input;
using System.Windows.Media;

namespace LTDLauncher;

/// <summary>The controller on the Controls page: every button can be clicked, and lights up while it is pressed on the real one.</summary>
public sealed class PadPicture : FrameworkElement
{
    private const double W = 440, H = 312;
    private readonly Geometry[] parts = new Geometry[PadLink.Count];
    private readonly Geometry body = Geometry.Parse("M 96,66 C 130,54 310,54 344,66 C 392,74 408,124 420,204 C 430,264 420,299 394,300 C 366,301 352,260 330,236 C 318,226 122,226 110,236 C 88,260 74,301 46,300 C 20,299 10,264 20,204 C 32,124 48,74 96,66 Z");
    private static readonly Point LeftStick = new(108, 124), RightStick = new(276, 184), Cross = new(164, 184), Face = new(332, 124);
    private (int Pressed, double LX, double LY, double RX, double RY) state;
    private int hover = -1, waiting = -1;

    public event Action<int>? Picked;

    public PadPicture()
    {
        // the numbers are PadLink.Targets'
        parts[0] = Round(Face.X + 27, Face.Y); parts[1] = Round(Face.X, Face.Y + 27); parts[2] = Round(Face.X, Face.Y - 27); parts[3] = Round(Face.X - 27, Face.Y);
        parts[4] = new EllipseGeometry(LeftStick, 18, 18); parts[5] = new EllipseGeometry(RightStick, 18, 18);
        parts[6] = Geometry.Parse("M 70,66 C 82,40 128,33 172,35 L 172,58 C 134,56 104,58 80,72 Z"); parts[7] = Mirror(parts[6]);
        parts[8] = Geometry.Parse("M 84,40 C 92,14 128,6 164,8 L 168,29 C 132,28 106,31 88,42 Z"); parts[9] = Mirror(parts[8]);
        parts[10] = Round(262, 100, 11); parts[11] = Round(178, 100, 11);
        parts[12] = Rounded(Cross.X - 33, Cross.Y - 10, 23, 20); parts[13] = Rounded(Cross.X - 10, Cross.Y - 33, 20, 23); parts[14] = Rounded(Cross.X + 10, Cross.Y - 10, 23, 20); parts[15] = Rounded(Cross.X - 10, Cross.Y + 10, 20, 23);
        for (int i = 0; i < 4; i++) { parts[16 + i] = Way(LeftStick, i); parts[20 + i] = Way(RightStick, i); }
        foreach (var g in parts) if (g.CanFreeze) g.Freeze();
        body.Freeze();
        System.Windows.Automation.AutomationProperties.SetName(this, "Picture of a controller. The same buttons are in the lists beside it.");
    }

    private static Geometry Round(double x, double y, double r = 14.5) => new EllipseGeometry(new Point(x, y), r, r);
    private static Geometry Rounded(double x, double y, double w, double h) => new RectangleGeometry(new Rect(x, y, w, h), 4, 4);
    private static Geometry Mirror(Geometry g) { var m = g.Clone(); m.Transform = new MatrixTransform(-1, 0, 0, 1, W, 0); return m; }
    /// <summary>The part of a stick's ring for left, up, right, down.</summary>
    private static Geometry Way(Point c, int way)
    {
        double mid = way switch { 0 => 180, 1 => 270, 2 => 0, _ => 90 };
        Point At(double r, double a) => new(c.X + r * Math.Cos(a * Math.PI / 180), c.Y + r * Math.Sin(a * Math.PI / 180));
        var f = new PathFigure { StartPoint = At(21.5, mid - 40), IsClosed = true };
        f.Segments.Add(new LineSegment(At(35, mid - 40), true));
        f.Segments.Add(new ArcSegment(At(35, mid + 40), new Size(35, 35), 0, false, SweepDirection.Clockwise, true));
        f.Segments.Add(new LineSegment(At(21.5, mid + 40), true));
        f.Segments.Add(new ArcSegment(At(21.5, mid - 40), new Size(21.5, 21.5), 0, false, SweepDirection.Counterclockwise, true));
        return new PathGeometry(new[] { f });
    }

    public void Show((int, double, double, double, double) now) { if (now == state) return; state = now; InvalidateVisual(); }
    public int Waiting { get => waiting; set { if (waiting == value) return; waiting = value; InvalidateVisual(); } }
    public int Hover { get => hover; set { if (hover == value) return; hover = value; InvalidateVisual(); } }

    private double Scale => Math.Min(ActualWidth / W, ActualHeight / H);
    protected override Size MeasureOverride(Size s) { double k = double.IsInfinity(s.Width) ? 1 : Math.Min(1.25, s.Width / W); return new(W * k, H * k); }
    protected override HitTestResult HitTestCore(PointHitTestParameters p) => new PointHitTestResult(this, p.HitPoint);

    private int At(Point p)
    {
        if (Scale <= 0) return -1;
        p = new((p.X - (ActualWidth - W * Scale) / 2) / Scale, p.Y / Scale);
        for (int i = 0; i < parts.Length; i++) if (parts[i].FillContains(p)) return i;
        return -1;
    }
    protected override void OnMouseMove(MouseEventArgs e) { Hover = At(e.GetPosition(this)); if (TryFindResource(hover >= 0 ? "HandCursor" : "PointerCursor") is Cursor c) Cursor = c; }
    protected override void OnMouseLeave(MouseEventArgs e) => Hover = -1;
    protected override void OnMouseLeftButtonUp(MouseButtonEventArgs e) { if (At(e.GetPosition(this)) is >= 0 and var i) Picked?.Invoke(i); }

    private Brush Of(string key) => TryFindResource(key) as Brush ?? Brushes.Gray;

    protected override void OnRender(DrawingContext d)
    {
        double k = Scale; if (k <= 0) return;
        Brush ink = Of("Ink"), plate = Of("Cream"), gold = Of("Gold"), goldInk = Of("GoldInk"), orange = Of("Orange"), edge = Of("EdgeStrong"), shell = Of("Paper");
        var line = new Pen(edge, 2); var thin = new Pen(edge, 1.5); var ring = new Pen(orange, 3.5); var over = new Pen(ink, 2.5);
        d.PushTransform(new TranslateTransform((ActualWidth - W * k) / 2, 0)); d.PushTransform(new ScaleTransform(k, k));
        void Part(int i, Vector move = default)
        {
            bool on = (state.Pressed >> i & 1) != 0, wait = i == waiting;
            if (move != default) d.PushTransform(new TranslateTransform(move.X, move.Y));
            d.DrawGeometry(on || wait ? gold : plate, wait ? ring : i == hover ? over : thin, parts[i]);
            if (move != default) d.Pop();
        }
        void Letter(string t, double x, double y, double size, int part, Vector move = default)
        {
            bool lit = (state.Pressed >> part & 1) != 0 || part == waiting;
            var f = new FormattedText(t, CultureInfo.InvariantCulture, FlowDirection.LeftToRight, new Typeface(TryFindResource("MenuFont") as FontFamily ?? new FontFamily("Segoe UI"), FontStyles.Normal, FontWeights.Bold, FontStretches.Normal), size, lit ? goldInk : ink, VisualTreeHelper.GetDpi(this).PixelsPerDip);
            d.DrawText(f, new Point(x - f.Width / 2 + move.X, y - f.Height / 2 + move.Y));
        }
        foreach (int i in new[] { 8, 9, 6, 7 }) Part(i);
        d.DrawGeometry(shell, line, body);
        foreach (var c in new[] { LeftStick, RightStick }) d.DrawEllipse(Of("Shade"), thin, c, 37, 37);
        for (int i = 16; i < 24; i++) Part(i);
        Vector l = new(state.LX * 7, -state.LY * 7), r = new(state.RX * 7, -state.RY * 7);
        Part(4, l); Part(5, r);
        for (int i = 10; i < 16; i++) Part(i);
        for (int i = 0; i < 4; i++) Part(i);
        d.DrawEllipse(null, thin, new Point(248, 134), 8, 8); d.DrawRoundedRectangle(null, thin, new Rect(185, 127, 14, 14), 3, 3);      // Home and Capture: the system's own
        Letter("A", Face.X + 27, Face.Y, 14, 0); Letter("B", Face.X, Face.Y + 27, 14, 1); Letter("X", Face.X, Face.Y - 27, 14, 2); Letter("Y", Face.X - 27, Face.Y, 14, 3);
        Letter("+", 262, 99, 17, 10); Letter("-", 178, 98, 17, 11);
        Letter("ZL", 130, 19, 12, 8); Letter("ZR", W - 130, 19, 12, 9); Letter("L", 126, 45, 12, 6); Letter("R", W - 126, 45, 12, 7);
        d.Pop(); d.Pop();
    }
}
