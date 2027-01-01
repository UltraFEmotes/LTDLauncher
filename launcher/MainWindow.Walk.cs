using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;

namespace LTDLauncher;

// v0.3.2: a controller moves through the launcher (stick or cross to the next thing that way, A presses it, B goes back, L and R
// turn the pages, Plus opens the island), and islands get shortcuts of their own.
public partial class MainWindow
{
    private static readonly string[] Pages = { "play", "mods", "market", "miis", "saves", "settings", "controls", "versions" };
    private PadLink? walk;
    private readonly Dictionary<int, int> walkDown = new();
    private readonly DispatcherTimer walkRepeat = new();
    private FocusNavigationDirection? walkWay;
    private int walkFails;
    private bool walkGreeted;
    private string shownPage = "play";

    /// <summary>For tests: what the controllers say goes here in place of a real line.</summary>
    public void WalkState(int index, int bits) => WalkButtons(index, bits, quiet: false);

    private void StartWalking()
    {
        walkRepeat.Tick += (_, _) => { walkRepeat.Interval = TimeSpan.FromMilliseconds(130); WalkMove(); };
        var look = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(700) };
        look.Tick += (_, _) => LookForWalk();
        look.Start();
        Closed += (_, _) => { look.Stop(); StopWalk(); };
    }

    private bool WalkFree => runningGame is null && !lastOccupied && projectSelected && project is not null && lastBuildCheck?.Version is not null;

    /// <summary>The line runs while the launcher is in front, a controller is there and no game is open. The Controls page borrows
    /// it, so that two programs never hold one controller.</summary>
    private void LookForWalk()
    {
        bool want = WalkFree && pads is null && walkFails < 3 && InFront() && (walk?.Pads.Count > 0 || ControllerThere());
        if (want && walk is null)
        {
            try { walk = new PadLink(PadLink.Prepare(project!, new FixesHost(project!), false), WalkSaid); }
            catch (Exception e) when (e is InvalidOperationException or IOException or UnauthorizedAccessException or Win32Exception) { walkFails++; }
        }
        else if (!want && walk is not null) StopWalk();
    }

    private void StopWalk()
    {
        walk?.Dispose(); walk = null; walkDown.Clear(); WalkTurn(null);
    }

    private void WalkSaid(string what, string[] parts)
    {
        if (pads is not null) { PadSaid(what, parts); return; }          // (the Controls page has the line now)
        if (walk is null) return;
        switch (what)
        {
            case "state" when parts.Length > 0 && int.TryParse(parts[0], out var index) && walk.States.TryGetValue(index, out var s): WalkButtons(index, s.Pressed, quiet: false); break;
            case "pads":
                foreach (var gone in walkDown.Keys.Where(k => walk.Pads.All(p => p.Index != k)).ToArray()) walkDown.Remove(gone);
                if (walk.Pads.Count > 0 && !walkGreeted) { walkGreeted = true; SetStatus("Controller: A presses, B goes back, L and R turn the pages, + opens your island."); }
                break;
            case "error" or "gone": walkFails++; StopWalk(); break;
        }
    }

    private void WalkButtons(int index, int bits, bool quiet)
    {
        int fresh = bits & ~walkDown.GetValueOrDefault(index, bits);
        walkDown[index] = bits;
        if (quiet || !InFront()) { WalkTurn(null); return; }
        bool On(int a, int b) => (bits & (1 << a | 1 << b)) != 0;
        WalkTurn(On(12, 16) ? FocusNavigationDirection.Left : On(13, 17) ? FocusNavigationDirection.Up : On(14, 18) ? FocusNavigationDirection.Right : On(15, 19) ? FocusNavigationDirection.Down : null);
        foreach (int button in new[] { 0, 1, 6, 7, 10 }) if ((fresh & 1 << button) != 0) { WalkPress(button); break; }
    }

    private void WalkTurn(FocusNavigationDirection? way)
    {
        if (way == walkWay) return;
        walkWay = way; walkRepeat.Stop();
        if (way is null) return;
        walkRepeat.Interval = TimeSpan.FromMilliseconds(380);
        walkRepeat.Start();
        WalkMove();
    }

    private static bool ListOpen => Keyboard.FocusedElement is ComboBoxItem or MenuItem or ComboBox { IsDropDownOpen: true };

    private static Window? FrontWindow() => Application.Current?.Windows.OfType<Window>().FirstOrDefault(w => w.IsActive);

    private void WalkMove()
    {
        if (walkWay is not { } way) return;
        int key = way switch { FocusNavigationDirection.Left => 0x25, FocusNavigationDirection.Up => 0x26, FocusNavigationDirection.Right => 0x27, _ => 0x28 };
        if (FrontWindow() is not { } window) { TypeKey(key); return; }     // a window of Windows itself: a question, a file list
        bool sideways = way is FocusNavigationDirection.Left or FocusNavigationDirection.Right;
        switch (Keyboard.FocusedElement)
        {
            case ComboBoxItem or MenuItem or ComboBox { IsDropDownOpen: true }: TypeKey(key); break;
            case Slider when sideways: TypeKey(key); break;                // up and down walk on; a closed list keeps its choice
            case UIElement at when at.IsVisible && at is not Window:
                at.MoveFocus(new TraversalRequest(way));
                if (Keyboard.FocusedElement == at && !sideways)            // nothing more that way: the page scrolls on
                {
                    DependencyObject? up = at;
                    while (up is not null and not ScrollViewer) up = VisualTreeHelper.GetParent(up);
                    if (up is ScrollViewer view) view.ScrollToVerticalOffset(view.VerticalOffset + (way == FocusNavigationDirection.Down ? 90 : -90));
                    return;
                }
                break;
            default: WalkBegin(window); break;
        }
        ShowWalkFrame();
    }

    /// <summary>A frame around the place the controller is at, whatever it is; gone with the first click or when the place loses the keyboard.</summary>
    private void ShowWalkFrame() => Dispatcher.BeginInvoke(DispatcherPriority.Input, () =>
    {
        if (Keyboard.FocusedElement is not FrameworkElement at || at is Window || AdornerLayer.GetAdornerLayer(at) is not { } layer) return;
        at.BringIntoView(new Rect(-12, -36, at.ActualWidth + 24, at.ActualHeight + 72));
        if (layer.GetAdorners(at)?.OfType<WalkFrame>().Any() == true) return;
        var frame = new WalkFrame(at);
        layer.Add(frame);
        void Away(object? _, RoutedEventArgs __) { layer.Remove(frame); at.LostKeyboardFocus -= Away; at.PreviewMouseDown -= Away; }
        at.LostKeyboardFocus += Away; at.PreviewMouseDown += Away;
    });

    private sealed class WalkFrame : Adorner
    {
        public WalkFrame(UIElement at) : base(at) { IsHitTestVisible = false; }
        protected override void OnRender(DrawingContext to)
        {
            var place = new Rect(AdornedElement.RenderSize); place.Inflate(3, 3);
            to.DrawRoundedRectangle(null, new Pen((Brush)FindResource("Paper"), 6), place, 14, 14);      // (a light edge: seen on dark looks too)
            to.DrawRoundedRectangle(null, new Pen((Brush)FindResource("Ink"), 3), place, 14, 14);
        }
    }

    private void WalkBegin(Window window)
    {
        if (window == this) (shownPage switch { "versions" => TabVersions, "mods" => TabInstalled, "market" => TabMarket, "miis" => TabMiis, "saves" => TabSaves, "controls" => TabControls, "settings" => TabGeneral, _ => TabPlay }).Focus();
        else window.MoveFocus(new TraversalRequest(FocusNavigationDirection.First));
    }

    private void WalkPress(int button)
    {
        var window = FrontWindow();
        var at = Keyboard.FocusedElement;
        bool list = ListOpen;
        if (button == 0)
        {
            if (window is null || list) TypeKey(0x0D);
            else if (at is ComboBox closed) closed.IsDropDownOpen = true;
            else if (at is ButtonBase or Selector) TypeKey(0x20);
            else if (at is null or Window) WalkBegin(window);
        }
        else if (button == 1)
        {
            if (window is null || list || window == this) TypeKey(0x1B); else window.Close();
        }
        else if (window == this && !list)
        {
            if (button == 10) { if (Visit.IsEnabled) { ShowPage("play"); Visit.Focus(); Visit_Click(Visit, new RoutedEventArgs()); } }
            else ShowPage(Pages[(Array.IndexOf(Pages, shownPage) + (button == 7 ? 1 : Pages.Length - 1)) % Pages.Length]);
        }
        ShowWalkFrame();
    }

    // ---------------------------------------------------------------- shortcuts
    private void SaveShortcut_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not FrameworkElement { Tag: SaveRow row } || Environment.ProcessPath is not { } exe) return;
        try
        {
            var file = MakeShortcut(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), exe, row.Name);
            SavesStatus.Text = $"\"{Path.GetFileNameWithoutExtension(file)}\" is on your desktop. It opens {row.Name} right away, with the mods that are ticked then.";
        }
        catch (Exception x) when (x is COMException or IOException or UnauthorizedAccessException or TypeLoadException) { SavesStatus.Text = "No shortcut made: " + x.Message; }
    }

    /// <summary>folder\name (LTDLauncher).lnk, which starts exe --island "name". (Windows' own link object: the scripting one loses
    /// letters that are not in the system's old code page.)</summary>
    private static string MakeShortcut(string folder, string exe, string name)
    {
        var file = Path.Combine(folder, name + " (LTDLauncher).lnk");
        var link = (IShellLink)new ShellLink();
        link.SetPath(exe); link.SetArguments($"--island \"{name}\""); link.SetWorkingDirectory(Path.GetDirectoryName(exe)!);
        link.SetIconLocation(exe, 0); link.SetDescription("Opens this island right away");
        ((System.Runtime.InteropServices.ComTypes.IPersistFile)link).Save(file, true);
        return file;
    }

    [ComImport, Guid("00021401-0000-0000-C000-000000000046")] private class ShellLink;
    [ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IShellLink
    {
        void GetPath(IntPtr file, int size, IntPtr found, uint flags);
        void GetIDList(out IntPtr list);
        void SetIDList(IntPtr list);
        void GetDescription(IntPtr text, int size);
        void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string text);
        void GetWorkingDirectory(IntPtr folder, int size);
        void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string folder);
        void GetArguments(IntPtr text, int size);
        void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string text);
        void GetHotkey(out short key);
        void SetHotkey(short key);
        void GetShowCmd(out int how);
        void SetShowCmd(int how);
        void GetIconLocation(IntPtr file, int size, out int index);
        void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string file, int index);
        void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string file, uint zero);
        void Resolve(IntPtr window, uint flags);
        void SetPath([MarshalAs(UnmanagedType.LPWStr)] string file);
    }

    private Action<int?>? visitEnded;

    /// <summary>Started by an island's shortcut: opens it, and closes the launcher again after a good session.</summary>
    private void OpenIsland(string name)
    {
        if (project is null || NeedsSetup) { SetStatus("Finish the setup first, then the shortcut works."); return; }
        if (!new Profiles(project).Names().Contains(name)) { SetStatus($"There is no island \"{name}\" any more."); return; }
        ProfileChoice.SelectedItem = name;
        if (ProfileChoice.SelectedItem as string != name || !Visit.IsEnabled) return;
        visitEnded = code => { if (code == 0) Close(); };
        Visit_Click(Visit, new RoutedEventArgs());
    }

    // ---------------------------------------------------------------- Windows
    /// <summary>One key, only while a window of this launcher is in front.</summary>
    private static void TypeKey(int vk)
    {
        if (!InFront()) return;
        var keys = new[] { new Input { Type = 1, Vk = (ushort)vk }, new Input { Type = 1, Vk = (ushort)vk, Flags = 2 } };
        if (vk is >= 0x25 and <= 0x28) { keys[0].Flags |= 1; keys[1].Flags |= 1; }      // the arrow keys, not the number pad's
        SendInput(2, keys, Marshal.SizeOf<Input>());
    }

    private static bool InFront()
    {
        GetWindowThreadProcessId(GetForegroundWindow(), out var id);
        return id == Environment.ProcessId;
    }

    /// <summary>A cheap look at Windows' list of devices: is there a gamepad or joystick?</summary>
    private static bool ControllerThere()
    {
        uint count = 0, each = (uint)Marshal.SizeOf<RawDevice>();
        if (GetRawInputDeviceList(null, ref count, each) != 0 || count == 0) return false;
        var list = new RawDevice[count];
        uint got = GetRawInputDeviceList(list, ref count, each);
        for (int i = 0; got != uint.MaxValue && i < got; i++)
        {
            if (list[i].Type != 2) continue;
            var info = new RawInfo { Size = (uint)Marshal.SizeOf<RawInfo>() };
            uint size = info.Size;
            if (GetRawInputDeviceInfo(list[i].Handle, 0x2000000b, ref info, ref size) != uint.MaxValue && info.UsagePage == 1 && info.Usage is 4 or 5) return true;
        }
        return false;
    }

    [StructLayout(LayoutKind.Explicit, Size = 40)]
    private struct Input
    {
        [FieldOffset(0)] public int Type;
        [FieldOffset(8)] public ushort Vk;
        [FieldOffset(12)] public uint Flags;
    }
    [StructLayout(LayoutKind.Sequential)] private struct RawDevice { public IntPtr Handle; public uint Type; }
    [StructLayout(LayoutKind.Explicit, Size = 32)]
    private struct RawInfo
    {
        [FieldOffset(0)] public uint Size;
        [FieldOffset(20)] public ushort UsagePage;
        [FieldOffset(22)] public ushort Usage;
    }
    [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr window, out int process);
    [DllImport("user32.dll", SetLastError = true)] private static extern uint SendInput(uint count, [In] Input[] keys, int size);
    [DllImport("user32.dll", SetLastError = true)] private static extern uint GetRawInputDeviceList([In, Out] RawDevice[]? list, ref uint count, uint size);
    [DllImport("user32.dll", EntryPoint = "GetRawInputDeviceInfoW", SetLastError = true)] private static extern uint GetRawInputDeviceInfo(IntPtr device, uint what, ref RawInfo info, ref uint size);
}