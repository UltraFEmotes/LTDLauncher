using System.Windows;

namespace LTDLauncher;

public enum MissingModsChoice { Cancel, With, Without }

/// <summary>The island was visited with mods that are not chosen now: visit with them, without them, or not at all.</summary>
public partial class MissingModsDialog : Window
{
    public MissingModsChoice Choice { get; private set; } = MissingModsChoice.Cancel;
    public bool DontAskAgain => Quiet.IsChecked == true;

    /// <param name="missing">the mods of earlier visits that are not chosen</param>
    /// <param name="installed">the ids among them this launcher can still switch on</param>
    public MissingModsDialog(string profile, IReadOnlyList<VisitedMod> missing, IReadOnlyCollection<string> installed)
    {
        InitializeComponent();
        bool Here(VisitedMod m) => installed.Contains(m.Id, StringComparer.OrdinalIgnoreCase);
        Intro.Text = $"You visited {profile} with {(missing.Count == 1 ? "this mod" : "these mods")} before, but {(missing.Count == 1 ? "it is" : "they are")} not switched on now:";
        Packages.Text = string.Join(Environment.NewLine, missing.Select(m => m.Name + (Here(m) ? "" : " (not installed any more)")));
        Outcome.Text = VisitMemory.Outcome(missing);
        if (missing.Count == 1) Title = Heading.Text = "Visit without this mod?";
        With.IsEnabled = missing.Any(Here);
        With.Content = missing.Count == 1 ? "With the mod" : "With the mods";
        Loaded += (_, _) => (With.IsEnabled ? With : Stop).Focus();
    }

    private void With_Click(object sender, RoutedEventArgs e) { Choice = MissingModsChoice.With; DialogResult = true; }
    private void Without_Click(object sender, RoutedEventArgs e) { Choice = MissingModsChoice.Without; DialogResult = true; }
}