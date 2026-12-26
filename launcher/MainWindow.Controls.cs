using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;

namespace LTDLauncher;

// v0.3: the Controls page: connect a controller, click a button on the picture, press the one you want.
public partial class MainWindow
{
    private static readonly int[] LeftSide = { 8, 6, 11, 17, 19, 16, 18, 4, 13, 15, 12, 14 }, RightSide = { 9, 7, 10, 2, 0, 1, 3, 21, 23, 20, 22, 5 };
    private const int Keyboard_ = -1;
    private PadLink? pads;
    private int padShown = Keyboard_, padWaiting = -1;
    private bool padPicked;                                // the person chose the device: a new one no longer jumps to the front
    private string[] padBefore = Array.Empty<string>();
    private readonly (Button Row, TextBlock Value)[] padRows = new (Button, TextBlock)[PadLink.Count];

    /// <summary>For films and tests: the controller part to use in place of the installed one.</summary>
    public Func<ProcessStartInfo>? PadStart { get; set; }

    private void BuildControlsUi()
    {
        foreach (var (host, side) in new[] { (LeftKeys, LeftSide), (RightKeys, RightSide) })
            foreach (int target in side)
            {
                var value = new TextBlock { FontSize = 13, TextAlignment = TextAlignment.Right, TextTrimming = TextTrimming.CharacterEllipsis, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(8, 0, 0, 0) };
                var label = new TextBlock { Text = PadLink.Targets[target].Replace("Left stick ", "Stick ").Replace("Right stick ", "Stick "), FontSize = 13, FontWeight = FontWeights.Bold, VerticalAlignment = VerticalAlignment.Center };
                var line = new DockPanel(); DockPanel.SetDock(label, Dock.Left); line.Children.Add(label); line.Children.Add(value);
                var row = new Button { Content = line, Style = (Style)FindResource("KeyRow"), Tag = target };
                row.Click += (_, _) => AskForButton(target);
                row.MouseEnter += (_, _) => PadArt.Hover = target;
                row.MouseLeave += (_, _) => PadArt.Hover = -1;
                padRows[target] = (row, value);
                host.Children.Add(row);
            }
        PadArt.Picked += AskForButton;
        Closed += (_, _) => StopPads();
    }

    private void StartPads()
    {
        if (pads is not null || (previewOnly && PadStart is null)) { ShowPads(); return; }
        padShown = Keyboard_; padPicked = false; padWaiting = -1;
        bool running = runningGame is not null || project?.AlreadyRunning() == true;
        PadConnect.IsEnabled = !running;
        try
        {
            if (PadStart is null && (project is null || !projectSelected || lastBuildCheck?.Version is null)) throw new InvalidOperationException("Finish the setup on Play first, then your controls show up here.");
            if (walk is not null && PadStart is null)              // the launcher's own line goes on here
            {
                (pads, walk) = (walk, null);
                WalkTurn(null);
                _ = Dispatcher.BeginInvoke(() => { if (pads is not null) PadSaid("pads", Array.Empty<string>()); });
            }
            else pads = new PadLink(PadStart?.Invoke() ?? PadLink.Prepare(project!, new FixesHost(project!), running), WalkSaid);
            PadStatus.Text = running ? "Changes work in the running game right away. To connect a new controller, close the game first." : "Plugged in controllers show up by themselves.";
        }
        catch (Exception e) when (e is InvalidOperationException or IOException or UnauthorizedAccessException or Win32Exception)
        { PadStatus.Text = e.Message; }
        ShowPads();
    }

    private void StopPads()
    {
        if (pads is { Pads.Count: > 0 } && walk is null && PadStart is null && WalkFree && IsLoaded) walk = pads;       // it goes on in the other pages
        else pads?.Dispose();
        pads = null; padWaiting = -1;
        ConnectHelp.Visibility = Visibility.Collapsed;
    }

    private void PadSaid(string what, string[] parts)
    {
        if (pads is null) return;
        string At(int i) => i < parts.Length ? parts[i] : "";
        switch (what)
        {
            case "pads":
                if (pads.Pads.All(p => p.Index != padShown)) { padShown = Keyboard_; EndAsking(); }
                if (padShown == Keyboard_ && !padPicked && pads.Pads.Count > 0) padShown = pads.Pads.OrderBy(p => p.Player < 0 ? 99 : p.Player).First().Index;
                if (padWaiting < 0) PadPrompt.Text = Idle();
                ShowPads(); break;
            case "map" or "keys": ShowPads(); break;
            case "state":
                ShowPressed();
                if (int.TryParse(At(0), out var pressed) && pads.States.TryGetValue(pressed, out var now)) WalkButtons(pressed, now.Pressed, quiet: padWaiting >= 0);
                break;
            case "bind":
                if (At(2) == "done") ToldChange(); else if (At(2) == "cancel" && padWaiting >= 0) { EndAsking(); PadPrompt.Text = "Nothing changed. " + Idle(); }
                break;
            case "badkey": EndAsking(); PadPrompt.Text = "That key is taken: Esc, Tab and the F keys belong to the game window. Try another one."; break;
            case "switch2" or "pair":
                if (PadLink.ConnectText(what, At(0), At(1)) is { } text && !(At(0) == "nobluetooth" && ConnectHelp.Visibility != Visibility.Visible)) PadStatus.Text = text;
                if (At(0) is "paired" or "connected") ConnectHelp.Visibility = Visibility.Collapsed;      // done: the picture comes up
                break;
            case "error": PadStatus.Text = "The controller part did not start. " + At(0); break;
            case "gone": StopPads(); PadStatus.Text = "The controller part closed. Open this page again."; ShowPads(); break;
        }
    }

    private string Idle() => pads is null ? "" : padShown == Keyboard_ ? "Click a button, then press the key you want for it." : "Click a button, then press the one you want on your controller.";

    private void ShowPads()
    {
        PadCard.IsEnabled = pads is not null;
        PadChips.Children.Clear();
        foreach (var (index, name) in (pads?.Pads ?? Array.Empty<PadLink.Pad>()).Select(p => (p.Index, p.Player > 0 ? $"{p.Name} (player {p.Player + 1})" : p.Name)).Append((Keyboard_, "Keyboard")))
        {
            bool active = index == padShown;
            var chip = new Button { Content = name, FontSize = 14, MinHeight = 36, Padding = new Thickness(17, 6, 17, 8), Margin = new Thickness(0, 0, 8, 4), Tag = active ? "wave" : null };
            var size = new TextBlock { Text = name, FontSize = 14, FontWeight = FontWeights.Bold, FontFamily = (System.Windows.Media.FontFamily)FindResource("MenuFont") }; size.Measure(new Size(700, 100));
            chip.Width = Math.Ceiling(size.DesiredSize.Width) + 46;
            chip.SetResourceReference(BackgroundProperty, active ? "Gold" : "Cream"); chip.SetResourceReference(ForegroundProperty, active ? "GoldInk" : "Ink");
            System.Windows.Automation.AutomationProperties.SetItemStatus(chip, active ? "Selected" : "");
            chip.Click += (_, _) => { EndAsking(); padShown = index; padPicked = true; ShowPads(); };
            PadChips.Children.Add(chip);
        }
        var map = pads is not null && pads.Maps.TryGetValue(padShown, out var m) ? m : null;
        for (int t = 0; t < PadLink.Count; t++)
        {
            string text = padShown == Keyboard_ ? pads?.Keys[t] ?? "" : map?[t].Text ?? "";
            if (padShown == Keyboard_) text = text.Replace(" / ", ", ");
            var (row, value) = padRows[t];
            value.Text = text.Replace("Left stick ", "Stick ").Replace("Right stick ", padShown != Keyboard_ && t >= 16 ? "Stick " : "R stick ");
            row.ToolTip = null;
            row.SetResourceReference(BackgroundProperty, t == padWaiting ? "Gold" : "Cream");
            row.SetResourceReference(ForegroundProperty, t == padWaiting ? "GoldInk" : "Ink");
            if (padShown != Keyboard_ && map?[t].Changed == true) value.SetResourceReference(TextBlock.ForegroundProperty, t == padWaiting ? "GoldInk" : "Orange"); else value.ClearValue(TextBlock.ForegroundProperty);
            value.FontWeight = map?[t].Changed == true && padShown != Keyboard_ ? FontWeights.Bold : FontWeights.Normal;
            System.Windows.Automation.AutomationProperties.SetName(row, $"{PadLink.Targets[t]}: {(text.Length == 0 ? "nothing" : text)}. Change");
        }
        var pad = pads?.Pads.FirstOrDefault(p => p.Index == padShown);
        PadRumble.Visibility = pad is null ? Visibility.Collapsed : Visibility.Visible;
        PadFirst.Visibility = pad is { Player: not 0 } ? Visibility.Visible : Visibility.Collapsed;
        PadArt.Waiting = padWaiting;
        if (padWaiting < 0 && PadPrompt.Text.Length == 0) PadPrompt.Text = Idle();
        if (pads is null) PadPrompt.Text = "";
        ShowPressed();
    }

    private void ShowPressed() => PadArt.Show(pads is not null && pads.States.TryGetValue(padShown, out var s) ? s : default);

    private void AskForButton(int target)
    {
        if (pads is null) return;
        if (padShown != Keyboard_) { pads.Say("stop"); padBefore = pads.Maps.TryGetValue(padShown, out var m) ? m.Select(b => b.Text).ToArray() : Array.Empty<string>(); pads.Say($"bind {padShown} {target}"); }
        padWaiting = target;
        PadPrompt.Text = padShown == Keyboard_ ? $"Press the key you want for {PadLink.Targets[target]}. Esc keeps it as it is."
            : $"Press the button you want for {PadLink.Targets[target]}. Esc keeps it as it is.";
        ShowPads();
        Focus();                                           // (so the pressed key does not also click the row)
    }

    private void EndAsking() { if (padWaiting >= 0 && padShown != Keyboard_) pads?.Say("stop"); padWaiting = -1; PadArt.Waiting = -1; PadPrompt.Text = Idle(); }

    private void ToldChange()
    {
        int t = padWaiting; padWaiting = -1;
        if (t < 0 || pads is null || !pads.Maps.TryGetValue(padShown, out var now)) { ShowPads(); return; }
        var moved = padBefore.Length == PadLink.Count ? Enumerable.Range(0, PadLink.Count).Where(i => i != t && now[i].Text != padBefore[i]).ToArray() : Array.Empty<int>();
        PadPrompt.Text = $"{PadLink.Targets[t]} is on {now[t].Text} now." + (moved.Length > 0 ? $" {PadLink.Targets[moved[0]]} moved to {now[moved[0]].Text}." : "");
        ShowPads();
    }

    /// <summary>A key while the page waits for one; true: it was used up here.</summary>
    private bool PadKey(KeyEventArgs e)
    {
        if (padWaiting < 0 || ControlsView.Visibility != Visibility.Visible) return false;
        e.Handled = true;
        var key = e.Key == Key.System ? e.SystemKey : e.Key == Key.ImeProcessed ? e.ImeProcessedKey : e.Key;
        if (key == Key.Escape) { EndAsking(); ShowPads(); return true; }
        if (padShown != Keyboard_) return true;
        int target = padWaiting, vk = PadLink.GameKey(KeyInterop.VirtualKeyFromKey(key));
        padWaiting = -1;
        PadPrompt.Text = $"{PadLink.Targets[target]} is on {key} now.";
        pads?.Say($"key {target} {vk}");
        ShowPads();
        return true;
    }

    private void PadConnect_Click(object sender, RoutedEventArgs e)
    {
        ConnectHelp.Visibility = Visibility.Visible;
        PadStatus.Text = "Looking for controllers...";
        pads?.Say("connect");
    }

    private void PadReset_Click(object sender, RoutedEventArgs e)
    {
        EndAsking();
        pads?.Say(padShown == Keyboard_ ? "keyreset" : $"reset {padShown}");
        PadPrompt.Text = padShown == Keyboard_ ? "The keys are back to normal." : "The buttons are back to normal.";
    }
    private void PadRumble_Click(object sender, RoutedEventArgs e) => pads?.Say($"rumble {padShown}");
    private void PadFirst_Click(object sender, RoutedEventArgs e) => pads?.Say($"player {padShown} 0");

    private void PadBluetooth_Click(object sender, RoutedEventArgs e)
    {
        try { Process.Start(new ProcessStartInfo("ms-settings:bluetooth") { UseShellExecute = true })?.Dispose(); }
        catch (Exception x) when (x is Win32Exception or InvalidOperationException) { PadStatus.Text = "Windows' Bluetooth settings did not open. They are under Start > Settings > Bluetooth & devices."; }
    }

    private void OpenControlsPage_Click(object sender, RoutedEventArgs e) => ShowPage("controls");
}
