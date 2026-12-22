using System.Windows;

namespace LTDLauncher;

public partial class NativeModDialog : Window
{
    public NativeConsentClick Choice { get; private set; }
    public bool AffirmedInActiveDialog { get; private set; }

    public NativeModDialog(IReadOnlyList<string> names)
    {
        InitializeComponent();
        Packages.Text = string.Join(Environment.NewLine, names);
        Loaded += (_, _) => Decline.Focus();
    }

    private void Decline_Click(object sender, RoutedEventArgs e)
    {
        if (!ReferenceEquals(sender, Decline)) return;
        Choice = NativeConsentClick.No;
        AffirmedInActiveDialog = false;
    }

    private void Accept_Click(object sender, RoutedEventArgs e)
    {
        if (!ReferenceEquals(sender, ApproveNative)) return;
        Choice = NativeConsentClick.Yes;
        if (!IsVisible || !IsActive) return;
        AffirmedInActiveDialog = true;
        DialogResult = true;
    }
}
