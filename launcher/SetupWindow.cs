using System.ComponentModel;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using Microsoft.Win32;

namespace LTDLauncher;

/// <summary>v0.12: the first-run setup screen (GameSetup does the work). DialogResult is true when the game is ready.</summary>
public sealed class SetupWindow : Window
{
    private readonly NativeProject project;
    private readonly GameSetup setup;
    private readonly TextBlock game = Path_("No game file chosen"), keys = Path_("No keys file chosen"), now = new() { FontSize = 15, FontWeight = FontWeights.Bold, TextWrapping = TextWrapping.Wrap },
        problem = new() { FontSize = 13, TextWrapping = TextWrapping.Wrap, Foreground = (Brush)Application.Current.Resources["Problem"] };
    private readonly ProgressBar bar = new() { Height = 20, Maximum = 1, Margin = new Thickness(0, 6, 0, 6) };
    private readonly Button pickGame = new() { Content = "Choose game", Width = 150 }, pickKeys = new() { Content = "Choose keys", Width = 150 },
        go = new() { Content = "Set up", Width = 130, Tag = "wave", Margin = new Thickness(0, 0, 8, 0) }, close = new() { Content = "Close", Width = 110 };
    private readonly StackPanel running = new() { Visibility = Visibility.Collapsed, Margin = new Thickness(0, 14, 0, 0) };
    private string? gameFile, keysFile;
    private CancellationTokenSource? stop;

    public SetupWindow(Window owner, NativeProject project)
    {
        this.project = project;
        setup = new GameSetup(project);
        Owner = owner; Title = "Set up the game"; Width = 560; SizeToContent = SizeToContent.Height; ResizeMode = ResizeMode.NoResize;
        WindowStartupLocation = WindowStartupLocation.CenterOwner; ShowInTaskbar = false;
        LookTheme.Dress(this);
        var panel = new StackPanel { Margin = new Thickness(22) };
        panel.Children.Add(new TextBlock { Text = "Set up Tomodachi Life", FontSize = 22, FontWeight = FontWeights.Bold });
        panel.Children.Add(new TextBlock
        {
            Text = "Choose your own copy of the game (version 1.0.0) and your own console's prod.keys. The game is then built on this PC. "
                 + "It takes about 15 GB and 2 to 3 hours on a 4-core laptop (less on a faster PC). You can stop at any time and go on later.\n\nYour keys are used where they are: they are never copied, shown or sent anywhere.",
            TextWrapping = TextWrapping.Wrap, FontSize = 14, Margin = new Thickness(0, 6, 0, 12)
        });
        panel.Children.Add(Row(pickGame, game)); panel.Children.Add(Row(pickKeys, keys));
        running.Children.Add(now); running.Children.Add(bar);
        panel.Children.Add(running); panel.Children.Add(problem);
        var buttons = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 14, 0, 0) };
        buttons.Children.Add(go); buttons.Children.Add(close);
        panel.Children.Add(buttons);
        Content = panel;
        pickGame.Click += (_, _) => { if (Pick("Your game file", "Switch game (*.nsp;*.nsz;*.xci)|*.nsp;*.nsz;*.xci") is { } f) TakeGame(f); };
        pickKeys.Click += (_, _) => { if (Pick("Your prod.keys", "Console keys (prod.keys)|*.keys|All files|*.*") is { } f) TakeKeys(f); };
        go.Click += async (_, _) => await Start();
        close.Click += (_, _) => Close();
        AllowDrop = true;
        DragOver += (_, e) => { e.Effects = stop is null && e.Data.GetDataPresent(DataFormats.FileDrop) ? DragDropEffects.Copy : DragDropEffects.None; e.Handled = true; };
        Drop += (_, e) =>
        {
            if (stop is not null || e.Data.GetData(DataFormats.FileDrop) is not string[] files) return;
            foreach (var f in files) if (f.EndsWith(".keys", StringComparison.OrdinalIgnoreCase)) TakeKeys(f); else TakeGame(f);
        };
        var usual = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".switch", "prod.keys");
        if (File.Exists(usual)) TakeKeys(usual);
    }

    private static TextBlock Path_(string text) => new() { Text = text, FontSize = 14, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(12, 0, 0, 0), TextTrimming = TextTrimming.CharacterEllipsis };

    private static DockPanel Row(Button b, TextBlock t)
    {
        var row = new DockPanel { Margin = new Thickness(0, 4, 0, 4) };
        DockPanel.SetDock(b, Dock.Left);
        row.Children.Add(b); row.Children.Add(t);
        return row;
    }

    private string? Pick(string title, string filter)
    {
        var d = new OpenFileDialog { Title = title, Filter = filter, CheckFileExists = true };
        return d.ShowDialog(this) == true ? d.FileName : null;
    }

    private void TakeGame(string f) { gameFile = f; game.Text = Path.GetFileName(f); game.ToolTip = f; problem.Text = ""; }
    private void TakeKeys(string f) { keysFile = f; keys.Text = Path.GetFileName(f) + "  (" + Path.GetFileName(Path.GetDirectoryName(f)) + ")"; keys.ToolTip = f; problem.Text = ""; }

    private async Task Start()
    {
        if (GameSetup.Check(gameFile, keysFile) is { } why) { problem.Text = why; return; }
        if (GameSetup.CheckSpace(project.Root) is { } space) { problem.Text = space; return; }
        stop = new CancellationTokenSource();
        pickGame.IsEnabled = pickKeys.IsEnabled = go.IsEnabled = false;
        close.Content = "Stop"; problem.Text = ""; running.Visibility = Visibility.Visible; bar.Value = 0; bar.IsIndeterminate = true;
        var progress = new SetupProgress();
        var log = Path.Combine(project.LogsFolder, $"setup_{DateTime.Now:yyyyMMdd_HHmmss}.log");
        bool ready = false;
        try
        {
            Directory.CreateDirectory(project.LogsFolder);
            await setup.EnsurePython(t => now.Text = t, stop.Token);
            var gate = new object();
            await using var writer = new StreamWriter(log) { AutoFlush = true };
            int code = await GameSetup.Run(setup.BuildStart(gameFile!, keysFile!), l =>
            {
                lock (gate)
                {
                    if (!progress.Apply(l)) { writer.WriteLine(l); return; }
                }
                Dispatcher.BeginInvoke(() =>
                {
                    double f; string c;
                    lock (gate) { f = progress.Fraction; c = progress.Current; }
                    bar.IsIndeterminate = false; bar.Value = f; now.Text = $"{c}  ({f:P0})";
                });
            }, stop.Token);
            ready = code == 0 && project.Inspect().Version == "1.0.0";
            if (!ready) problem.Text = (progress.Error is { Length: > 0 } m ? m : code == 0 ? "The setup ended, but the 1.0.0 build is not complete." : $"The setup stopped (code {code}).")
                + (progress.Hint is { Length: > 0 } h ? "\n" + h : "") + "\nPress Set up to go on: finished steps are not repeated.\nLog: " + log;
        }
        catch (OperationCanceledException) { problem.Text = "Stopped. Press Set up to go on later: finished steps are not repeated."; }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException or InvalidDataException or System.Net.Http.HttpRequestException or Win32Exception)
        { problem.Text = "The setup could not go on: " + e.Message; }
        finally
        {
            stop.Dispose(); stop = null;
            bar.IsIndeterminate = false; close.Content = "Close"; close.IsEnabled = true;
            pickGame.IsEnabled = pickKeys.IsEnabled = go.IsEnabled = true;
            if (!ready) running.Visibility = Visibility.Collapsed;
        }
        if (ready) DialogResult = true;
    }

    protected override void OnClosing(CancelEventArgs e)
    {
        base.OnClosing(e);
        if (stop is null) return;
        e.Cancel = true;                               // the window closes on the next click, once the work has ended
        close.IsEnabled = false; now.Text = "Stopping...";
        stop.Cancel();
    }
}
