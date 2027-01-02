using System.ComponentModel;
using System.Globalization;
using System.IO;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace LTDLauncher;

// The marketplace: a shop front with a mod in its window, categories, a shelf of cards, and a page for every mod.
public partial class MainWindow
{
    private Market? market;
    private bool marketAsked;
    private string marketShelf = Market.All;
    private MarketMod? marketOpen;
    private double marketScroll;
    private readonly Dictionary<string, MarketCard> marketCards = new(StringComparer.OrdinalIgnoreCase);

    private sealed class MarketCard(MarketMod mod) : INotifyPropertyChanged
    {
        private ImageSource? picture;
        private bool here;
        public event PropertyChangedEventHandler? PropertyChanged;
        public MarketMod Mod => mod;
        public string Name => mod.Name;
        public string By => mod.Author.Length > 0 ? "by " + mod.Author : "";
        public string Short => mod.Short;
        public string Kind => mod.Category;
        public Brush KindColour => MarketArt.Colour(mod.Category);
        public Geometry KindShape => MarketArt.Shape(mod.Category);
        public string Downloads => DownloadsText(mod.Downloads);
        public string OpenName => $"{mod.Name}, {mod.Category}{(mod.Ai ? ", made with AI" : "")}";
        public Visibility AiVisibility => mod.Ai ? Visibility.Visible : Visibility.Collapsed;
        public bool Asked { get; set; }
        public ImageSource? Picture { get => picture; set { picture = value; PropertyChanged?.Invoke(this, new(nameof(Picture))); } }
        public bool Here { get => here; set { if (here == value) return; here = value; PropertyChanged?.Invoke(this, new(nameof(HereVisibility))); } }
        public Visibility HereVisibility => here ? Visibility.Visible : Visibility.Collapsed;
    }

    private static string DownloadsText(long n) => n == 1 ? "1 download" : n.ToString("N0", CultureInfo.InvariantCulture) + " downloads";

    /// <summary>Shown every time the page opens: the list is read once, what is installed is looked at again.</summary>
    private async void OpenMarket()
    {
        if (!marketAsked)
        {
            marketAsked = true;
            MarketOrder.ItemsSource = Market.Orders;
            MarketOrder.SelectedIndex = 0;
            market = Market.FromEnvironment();
            if (market is null) marketServer = OpenMarketServer();
            else FillMarket();
            ShowMarketAccount();
        }
        ShowMarketFront();
        // a new look at the list every two minutes, when the page is opened
        if (marketServer is null || marketReading || DateTime.UtcNow - marketRead < TimeSpan.FromMinutes(2)) return;
        marketReading = true;
        if (market is null) SayMarketSoon("One moment...", "");
        var news = await marketServer.ReadList();
        marketReading = false;
        if (news is not null)
        {
            marketRead = DateTime.UtcNow;
            // somebody who is looking at a mod or writing an upload is not pulled away from it
            if (market is not null && MarketModOpen) { marketRead = DateTime.MinValue; return; }
            market = news;
            FillMarket();
            ShowMarketFront();
        }
        else if (market is null) SayMarketSoon("No connection", "The marketplace cannot be reached right now. Check your internet and open this page again.");
    }

    private bool marketReading;
    private DateTime marketRead;

    private void FillMarket()
    {
        marketCards.Clear();
        foreach (var m in market!.Mods) marketCards[m.Id] = new MarketCard(m);
        MarketPreview.Visibility = market.Preview ? Visibility.Visible : Visibility.Collapsed;
        if (!market.Shelves().Contains(marketShelf)) marketShelf = Market.All;
        BuildMarketShelves();
    }

    private void SayMarketSoon(string title, string words)
    {
        MarketSoonTitle.Text = title;
        MarketSoonWords.Text = words;
    }

    private void ShowMarketFront()
    {
        MarketSoon.Visibility = market is null ? Visibility.Visible : Visibility.Collapsed;
        if (market is null) return;
        foreach (var card in marketCards.Values) card.Here = Installed(card.Mod) is not null;
        CloseDesk();
        CloseMarketMod(back: false);
        ShowMarketShelf();
    }

    private LocalMod? Installed(MarketMod mod) => projectCards.FirstOrDefault(c => c.Mod.Manifest.Id.Equals(mod.Id, StringComparison.OrdinalIgnoreCase))?.Mod;

    private void BuildMarketShelves()
    {
        MarketShelves.Children.Clear();
        foreach (var kind in market!.Shelves())
        {
            var icon = new System.Windows.Shapes.Path { Data = MarketArt.Shape(kind), Stretch = Stretch.Uniform, Width = 18, Height = 18, Margin = new(0, 0, 8, 0), VerticalAlignment = VerticalAlignment.Center };
            var words = new TextBlock { Text = kind, FontSize = 14, FontWeight = FontWeights.Bold, VerticalAlignment = VerticalAlignment.Center };
            var button = new Button { Style = (Style)FindResource("MarketShelfButton"), Tag = kind, Content = new StackPanel { Orientation = Orientation.Horizontal, Children = { icon, words } } };
            icon.SetBinding(System.Windows.Shapes.Shape.FillProperty, new System.Windows.Data.Binding(nameof(Foreground)) { Source = button });
            AutomationProperties.SetName(button, kind);
            button.Click += (_, _) => { marketShelf = kind; ShowMarketShelf(); };
            MarketShelves.Children.Add(button);
        }
    }

    private void ShowMarketShelf()
    {
        if (market is null) return;
        foreach (Button b in MarketShelves.Children)
        {
            bool on = (string)b.Tag == marketShelf;
            if (on) { b.Background = MarketArt.Colour(marketShelf); b.Foreground = new SolidColorBrush(LookTheme.DarkInk); b.SetResourceReference(BorderBrushProperty, "PickedEdge"); }
            else { b.SetResourceReference(BackgroundProperty, "Cream"); b.SetResourceReference(ForegroundProperty, "Ink"); b.SetResourceReference(BorderBrushProperty, "Edge"); }
            AutomationProperties.SetItemStatus(b, on ? "Selected" : "");
        }
        var search = MarketSearch.Text.Trim();
        var found = market.Find(marketShelf, search, MarketOrder.SelectedItem as string ?? Market.Orders[0]);
        var window = marketShelf == Market.All && search.Length == 0 ? market.Window() : null;
        MarketWindow.Visibility = window is null ? Visibility.Collapsed : Visibility.Visible;
        if (window is not null) { var card = marketCards[window.Id]; MarketWindow.DataContext = card; Fetch(card); }
        var cards = found.Where(m => m != window).Select(m => marketCards[m.Id]).ToArray();
        MarketCards.ItemsSource = cards;
        foreach (var card in cards) Fetch(card);
        MarketHint.Visibility = search.Length == 0 && MarketSearch.Text.Length == 0 ? Visibility.Visible : Visibility.Collapsed;
        MarketNothing.Visibility = found.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
        MarketNothing.Text = search.Length == 0 ? "No mods here yet."
            : $"No mods found for \"{search}\"" + (marketShelf == Market.All ? ". Try a shorter word." : $" in {marketShelf}. Look in All, or try a shorter word.");
    }

    /// <summary>A card's picture is read and made smaller in the background; the category's colour shows until then.</summary>
    private async void Fetch(MarketCard card)
    {
        if (card.Asked || card.Mod.Pictures.Length == 0) return;
        card.Asked = true;
        card.Picture = await ReadPicture(card.Mod.Pictures[0], 900);
    }

    private Task<ImageSource?> ReadPicture(string name, int width)
    {
        var from = market!;
        var server = marketServer;
        return Task.Run(async () =>
        {
            if (server is not null) await server.FetchPicture(name);
            if (from.Picture(name) is not { } bytes) return (ImageSource?)null;
            try
            {
                var picture = new BitmapImage();
                picture.BeginInit();
                picture.CacheOption = BitmapCacheOption.OnLoad;
                picture.DecodePixelWidth = width;
                picture.StreamSource = new MemoryStream(bytes);
                picture.EndInit();
                picture.Freeze();
                return picture;
            }
            catch (Exception e) when (e is IOException or NotSupportedException or FormatException or ArgumentException or InvalidOperationException
                or OverflowException or System.Runtime.InteropServices.ExternalException) { return null; }
        });
    }

    private void MarketSearch_Changed(object sender, TextChangedEventArgs e) => ShowMarketShelf();
    private void MarketOrder_Changed(object sender, SelectionChangedEventArgs e) => ShowMarketShelf();

    /// <summary>Three cards next to each other, two in a small window; the big pictures move above their text there.</summary>
    private void Market_SizeChanged(object sender, SizeChangedEventArgs e)
    {
        bool wide = e.NewSize.Width >= 780;
        MarketColumns = wide ? 3 : 2;
        MarketShelves.Columns = Math.Clamp(MarketShelves.Children.Count, 1, wide ? 5 : 4);
        Grid.SetRow(MarketSearchBox, wide ? 0 : 1); Grid.SetColumn(MarketSearchBox, wide ? 1 : 0); Grid.SetColumnSpan(MarketSearchBox, wide ? 1 : 3);
        MarketSearchBox.Margin = wide ? new(22, 0, 10, 0) : new(0, 12, 0, 0);
        foreach (var (side, text) in new[] { (MarketWindowSide, (FrameworkElement)MarketWindowText), (MarketPageSide, MarketPageInfo) })
        {
            side.Width = wide ? new GridLength(side == MarketPageSide ? 290 : 430) : new GridLength(0);
            Grid.SetColumn(text, wide ? 1 : 0); Grid.SetRow(text, wide ? 0 : 1);
            text.Margin = wide ? new(22, 0, 0, 0) : new(0, 14, 0, 0);
        }
    }

    public static readonly DependencyProperty MarketColumnsProperty = DependencyProperty.Register(nameof(MarketColumns), typeof(int), typeof(MainWindow), new PropertyMetadata(3));
    public int MarketColumns { get => (int)GetValue(MarketColumnsProperty); set => SetValue(MarketColumnsProperty, value); }

    // ---------------------------------------------------------------- a mod's own page
    private void MarketCard_Click(object sender, RoutedEventArgs e)
    {
        if (sender is FrameworkElement { DataContext: MarketCard card }) ShowMarketMod(card);
    }

    private async void ShowMarketMod(MarketCard card)
    {
        var mod = card.Mod;
        if (marketOpen is null) marketScroll = MarketView.VerticalOffset;
        marketOpen = mod;
        MarketShop.Visibility = Visibility.Collapsed;
        MarketPage.Visibility = Visibility.Visible;
        MarketPage.DataContext = card;
        MarketView.ScrollToTop();
        MarketAbout.Text = mod.About.Length > 0 ? mod.About : mod.Short;
        MarketCode.Visibility = mod.Code ? Visibility.Visible : Visibility.Collapsed;
        MarketFacts.Children.Clear();
        foreach (var (what, value) in new[] { ("Version", mod.Version), ("Updated", mod.Updated?.ToString("d MMMM yyyy", CultureInfo.InvariantCulture) ?? ""),
            ("Size", Market.SizeText(mod.Size)), ("Downloads", mod.Downloads.ToString("N0", CultureInfo.InvariantCulture)) })
        {
            if (value.Length == 0) continue;
            var left = new TextBlock { Text = what, FontSize = 14 }; left.SetResourceReference(TextBlock.ForegroundProperty, "Muted");
            DockPanel.SetDock(left, Dock.Left);
            MarketFacts.Children.Add(new DockPanel { Margin = new(0, 0, 0, 6), Children = { left, new TextBlock { Text = value, FontSize = 14, FontWeight = FontWeights.Bold, TextAlignment = TextAlignment.Right, TextWrapping = TextWrapping.Wrap } } });
        }
        ShowMarketGet();
        ShowMarketLike(mod);
        MarketBack.Focus();
        MarketBig.Source = card.Picture;
        MarketThumbs.Children.Clear();
        MarketThumbs.Visibility = mod.Pictures.Length > 1 ? Visibility.Visible : Visibility.Collapsed;
        int number = 0;
        foreach (var name in mod.Pictures)
        {
            number++;
            var small = new MarketPicture { Kind = mod.Category, Round = new(9), Width = 104 };
            var button = new Button { Style = (Style)FindResource("MarketThumb"), Content = small, Tag = name };
            AutomationProperties.SetName(button, $"Picture {number}");
            button.Click += async (_, _) => { MarkThumb(name); if (await ReadPicture(name, 1280) is { } big && marketOpen == mod && MarkedThumb == name) MarketBig.Source = big; };
            MarketThumbs.Children.Add(button);
        }
        if (mod.Pictures.Length == 0) return;
        MarkThumb(mod.Pictures[0]);
        if (await ReadPicture(mod.Pictures[0], 1280) is { } first && marketOpen == mod && MarkedThumb == mod.Pictures[0]) MarketBig.Source = first;
        if (mod.Pictures.Length < 2) return;
        foreach (Button b in MarketThumbs.Children.Cast<Button>().ToArray())
            if (await ReadPicture((string)b.Tag, 220) is { } little) ((MarketPicture)b.Content).Source = little;
    }

    private string? MarkedThumb => MarketThumbs.Children.Cast<Button>().FirstOrDefault(b => AutomationProperties.GetItemStatus(b) == "Selected")?.Tag as string;
    private void MarkThumb(string name)
    {
        foreach (Button b in MarketThumbs.Children)
        {
            bool on = (string)b.Tag == name;
            AutomationProperties.SetItemStatus(b, on ? "Selected" : "");
            b.SetResourceReference(BorderBrushProperty, on ? "PickedEdge" : "Edge");
        }
    }

    private void ShowMarketGet()
    {
        if (marketOpen is not { } mod) return;
        var here = Installed(mod);
        MarketGet.Content = here is null ? "Get" : here.Manifest.Version == mod.Version ? "Installed" : "Update";
        MarketGet.IsEnabled = here is null || here.Manifest.Version != mod.Version;
        MarketGetNote.Text = here is null ? "" : here.Manifest.Version == mod.Version ? "Tick it on the Installed page to switch it on." : $"You have version {here.Manifest.Version}.";
        MarketGetNote.Visibility = MarketGetNote.Text.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
    }

    private async void MarketGet_Click(object sender, RoutedEventArgs e)
    {
        if (marketServer is not null) { if (marketOpen is { } mod) await GetMod(mod); return; }
        MarketGetNote.Text = "This is a preview. The mods here are placeholders, so there is nothing to download yet.";
        MarketGetNote.Visibility = Visibility.Visible;
    }

    private void MarketBack_Click(object sender, RoutedEventArgs e) => CloseMarketMod(back: true);

    private bool MarketModOpen => MarketView.Visibility == Visibility.Visible && (marketOpen is not null || MarketDeskOpen);

    private void CloseMarketMod(bool back)
    {
        if (MarketDeskOpen)
        {
            CloseDesk();
            // the desk was opened from a mod's page: back there
            if (back && marketOpen is not null) { MarketPage.Visibility = Visibility.Visible; MarketBack.Focus(); return; }
            if (back) { MarketShop.Visibility = Visibility.Visible; MarketView.UpdateLayout(); MarketView.ScrollToVerticalOffset(marketScroll); MarketMine.Focus(); return; }
        }
        var was = marketOpen;
        marketOpen = null;
        MarketPage.Visibility = Visibility.Collapsed;
        MarketShop.Visibility = Visibility.Visible;
        if (!back || was is null) return;
        MarketView.UpdateLayout();
        MarketView.ScrollToVerticalOffset(marketScroll);
        // the keyboard and the controller go on from the card they came from
        if (MarketWindow.IsVisible && MarketWindow.DataContext is MarketCard shown && shown.Mod == was) { MarketWindowOpen.Focus(); return; }
        if (MarketCards.ItemContainerGenerator.ContainerFromItem(marketCards[was.Id]) is ContentPresenter place && VisualTreeHelper.GetChildrenCount(place) > 0
            && VisualTreeHelper.GetChild(place, 0) is Button card) card.Focus();
    }
}
