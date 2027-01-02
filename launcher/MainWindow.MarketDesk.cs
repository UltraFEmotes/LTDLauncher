using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Microsoft.Win32;

namespace LTDLauncher;

// The marketplace's desk: signing in, uploading a mod, one's own mods, and (for admins) the mods that wait for a yes.
public partial class MainWindow
{
    private MarketServer? marketServer;
    private bool marketAdmin;
    private HashSet<string>? marketLikes;
    private int deskPage;                       // counts the pages shown: an answer that comes too late draws nothing
    private CancellationTokenSource? deskStop;
    private MarketOffer draft = new("", "", "", "", "", []);

    private bool MarketDeskOpen => MarketDesk.Visibility == Visibility.Visible;

    private static MarketServer? OpenMarketServer()
    {
        var site = MarketSite.Current();
        // a marketplace for trying things out keeps its things beside its own file
        var folder = Environment.GetEnvironmentVariable("LTD_MARKET_SITE") is { Length: > 0 } trial ? Path.GetFullPath(trial) + ".data" : Path.Combine(Path.GetDirectoryName(LauncherCore.ProfilePath)!, "market");
        return site.Open ? new MarketServer(site, folder,
            b => ProtectedData.Protect(b, null, DataProtectionScope.CurrentUser), b => ProtectedData.Unprotect(b, null, DataProtectionScope.CurrentUser)) : null;
    }

    private void MarketUpload_Click(object sender, RoutedEventArgs e) => ShowDesk(DeskUpload, signIn: true);
    private void MarketMine_Click(object sender, RoutedEventArgs e) => ShowDesk(DeskMine, signIn: true);

    /// <summary>Opens a page of the desk; whoever has to be signed in for it gets there by the sign-in page.</summary>
    private async void ShowDesk(Func<int, Task> page, bool signIn)
    {
        if (marketServer is null) return;
        int now = ++deskPage;
        deskStop?.Cancel();
        if (marketOpen is null && !MarketDeskOpen) marketScroll = MarketView.VerticalOffset;
        MarketShop.Visibility = MarketPage.Visibility = Visibility.Collapsed;
        MarketDesk.Visibility = Visibility.Visible;
        MarketDeskBody.Children.Clear();
        MarketView.ScrollToTop();
        try
        {
            if (signIn && marketServer.Login is null) DeskSignIn(page);
            else await page(now);
        }
        catch (MarketException e) when (now == deskPage)
        {
            if (e.SignedOut) { ShowMarketAccount(); DeskSignIn(page, e.Message); }
            else { MarketDeskBody.Children.Clear(); MarketDeskBody.Children.Add(DeskWords(e.Message)); var again = DeskButton("Try again", true); again.Click += (_, _) => ShowDesk(page, signIn); MarketDeskBody.Children.Add(again); }
        }
        catch (MarketException) { }
        if (now == deskPage && !MarketDesk.IsKeyboardFocusWithin) MarketDeskBack.Focus();
    }

    private void CloseDesk() { deskPage++; deskStop?.Cancel(); MarketDesk.Visibility = Visibility.Collapsed; MarketDeskBody.Children.Clear(); }

    /// <summary>The buttons in the shop that belong to accounts.</summary>
    private void ShowMarketAccount()
    {
        MarketAccount.Visibility = marketServer is { Site.Accounts: true } ? Visibility.Visible : Visibility.Collapsed;
        MarketMine.Content = marketServer?.Login is null ? "Sign in" : "My mods";
        if (marketServer?.Login is null) { marketLikes = null; marketAdmin = false; }
    }

    // ---------------------------------------------------------------- small pieces
    private static TextBlock DeskWords(string text, double size = 15, bool bold = false, string colour = "Ink")
    {
        var t = new TextBlock { Text = text, FontSize = size, FontWeight = bold ? FontWeights.Bold : FontWeights.Normal, TextWrapping = TextWrapping.Wrap, Margin = new(2, 0, 2, 8) };
        t.SetResourceReference(TextBlock.ForegroundProperty, colour);
        return t;
    }

    private static Button DeskButton(string text, bool main = false, double width = 190)
    {
        var b = new Button { Content = text, Width = width, Height = main ? 50 : 42, FontSize = main ? 18 : 15, HorizontalAlignment = HorizontalAlignment.Left, Margin = new(0, 4, 8, 4) };
        if (main) { b.SetResourceReference(BackgroundProperty, "Gold"); b.SetResourceReference(ForegroundProperty, "GoldInk"); }
        return b;
    }

    private static Border DeskCard(params UIElement[] inside)
    {
        var all = new StackPanel();
        foreach (var x in inside) all.Children.Add(x);
        var card = new Border { CornerRadius = new(17), BorderThickness = new(1.5), Padding = new(16, 12, 16, 10), Margin = new(0, 0, 0, 12), Child = all };
        card.SetResourceReference(BackgroundProperty, "Card");
        card.SetResourceReference(Border.BorderBrushProperty, "Edge");
        return card;
    }

    private static WrapPanel DeskRow(params UIElement[] inside)
    {
        var row = new WrapPanel();
        foreach (var x in inside) row.Children.Add(x);
        return row;
    }

    private static TextBox DeskField(string name, string value, int longest, int lines = 1)
    {
        var box = new TextBox { Text = value, MaxLength = longest, FontSize = 15, Padding = new(10, 7, 10, 7), Margin = new(0, 0, 0, 12), AcceptsReturn = lines > 1, TextWrapping = lines > 1 ? TextWrapping.Wrap : TextWrapping.NoWrap };
        if (lines > 1) { box.Height = lines * 21 + 18; box.VerticalScrollBarVisibility = ScrollBarVisibility.Auto; box.VerticalContentAlignment = VerticalAlignment.Top; }
        box.SetResourceReference(BackgroundProperty, "Cream"); box.SetResourceReference(ForegroundProperty, "Ink"); box.SetResourceReference(BorderBrushProperty, "FieldEdge");
        AutomationProperties.SetName(box, name);
        return box;
    }

    private static ImageSource? DeskPicture(byte[] bytes, int width)
    {
        try
        {
            var p = new BitmapImage();
            p.BeginInit(); p.CacheOption = BitmapCacheOption.OnLoad; p.DecodePixelWidth = width; p.StreamSource = new MemoryStream(bytes); p.EndInit(); p.Freeze();
            return p;
        }
        catch (Exception e) when (e is IOException or NotSupportedException or FormatException or ArgumentException or InvalidOperationException or OverflowException or System.Runtime.InteropServices.ExternalException) { return null; }
    }

    // ---------------------------------------------------------------- signing in
    private void DeskSignIn(Func<int, Task> then, string why = "")
    {
        MarketDeskTitle.Text = "Sign in";
        MarketDeskBody.Children.Clear();
        var words = DeskWords(why.Length > 0 ? why : "You only need an account to upload, like or report mods. Getting mods works without one.");
        var note = DeskWords("Your browser opens, and Discord asks if that is okay. LTDLauncher never sees your password. Discord gives the marketplace your name, picture and email address. Other people only see your display name, next to mods you upload.", 13, colour: "Muted");
        var go = DeskButton("Sign in with Discord", true, 250);
        var stop = DeskButton("Cancel", width: 120);
        stop.Visibility = Visibility.Collapsed;
        stop.Click += (_, _) => deskStop?.Cancel();
        go.Click += async (_, _) =>
        {
            int now = deskPage;
            var mine = deskStop = new CancellationTokenSource();
            go.IsEnabled = false; stop.Visibility = Visibility.Visible;
            words.Text = "Waiting for your browser...";
            try
            {
                await marketServer!.SignIn(address => Process.Start(new ProcessStartInfo(address) { UseShellExecute = true })?.Dispose(), stop: mine.Token);
                ShowMarketAccount();
                if (now == deskPage) { Activate(); ShowDesk(then, signIn: true); }
                return;
            }
            catch (OperationCanceledException) { words.Text = "Cancelled."; }
            catch (MarketException e) { words.Text = e.Message; }
            catch (Exception e) when (e is System.ComponentModel.Win32Exception or InvalidOperationException) { words.Text = "The browser did not open: " + e.Message; }
            go.IsEnabled = true; stop.Visibility = Visibility.Collapsed;
        };
        MarketDeskBody.Children.Add(DeskCard(words, DeskRow(go, stop), note));
    }

    // ---------------------------------------------------------------- uploading
    private Task DeskUpload(int now)
    {
        MarketDeskTitle.Text = "Upload a mod";
        var file = DeskWords("", 14, colour: "Muted");
        var choose = DeskButton("Choose mod file", width: 180);
        var name = DeskField("Name", draft.Name, 60);
        var text = DeskField("Short sentence", draft.Short, 140);
        var about = DeskField("Description", draft.About, 4000, 6);
        var kind = new ComboBox { ItemsSource = Market.Categories, SelectedItem = Market.Categories.Contains(draft.Category) ? draft.Category : null, Width = 220, Height = 38, HorizontalAlignment = HorizontalAlignment.Left, Margin = new(0, 0, 0, 12) };
        AutomationProperties.SetName(kind, "Category");
        var pictures = new WrapPanel();
        var add = DeskButton("Add pictures", width: 160);
        var mine = new CheckBox { Content = new TextBlock { Text = "I made this mod, or its maker said I may share it. It has no game files in it.", FontSize = 14, TextWrapping = TextWrapping.Wrap }, Margin = new(2, 4, 0, 10) };
        var ai = new CheckBox { Content = new TextBlock { Text = "Made with AI", FontSize = 14 }, IsChecked = draft.Ai, Margin = new(2, 0, 0, 2) };
        ai.Click += (_, _) => Keep();
        var say = DeskWords("", 14);
        AutomationProperties.SetLiveSetting(say, AutomationLiveSetting.Polite);
        var send = DeskButton("Send it in", true);

        void Keep() => draft = draft with { Name = name.Text, Short = text.Text, About = about.Text, Category = kind.SelectedItem as string ?? "", Ai = ai.IsChecked == true };
        void ShowFile() => file.Text = draft.File.Length == 0 ? "The .ltdlmod file that LTDSDK makes, up to 50 MB." : $"{Path.GetFileName(draft.File)} ({Market.SizeText(File.Exists(draft.File) ? new FileInfo(draft.File).Length : 0)})";
        void ShowPictures()
        {
            pictures.Children.Clear();
            foreach (var p in draft.Pictures)
            {
                var shown = new MarketPicture { Round = new(9), Width = 150, Kind = kind.SelectedItem as string ?? Market.Other };
                try { if (new FileInfo(p).Length <= MarketServer.LargestPicture) shown.Source = DeskPicture(File.ReadAllBytes(p), 300); } catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
                var away = new Button { Style = (Style)FindResource("MarketThumb"), Content = shown, ToolTip = "Take this picture out" };
                away.SetResourceReference(BorderBrushProperty, "Edge");
                AutomationProperties.SetName(away, $"Take out {Path.GetFileName(p)}");
                away.Click += (_, _) => { draft = draft with { Pictures = draft.Pictures.Where(x => x != p).ToArray() }; ShowPictures(); add.Focus(); };
                pictures.Children.Add(away);
            }
        }
        choose.Click += (_, _) =>
        {
            var pick = new OpenFileDialog { Filter = "LTDLauncher mods (*.ltdlmod)|*.ltdlmod", Title = "Choose your mod" };
            if (pick.ShowDialog(this) != true) return;
            draft = draft with { File = pick.FileName };
            ShowFile();
            try
            {
                var info = ModFileInstall.Read(pick.FileName);
                if (name.Text.Length == 0) name.Text = info.Name;
                if (text.Text.Length == 0 && info.Description.Length <= 140) text.Text = info.Description; else if (about.Text.Length == 0) about.Text = info.Description;
                say.Text = "";
            }
            catch (Exception e) when (e is IOException or InvalidDataException or System.Text.Json.JsonException or InvalidOperationException or UnauthorizedAccessException) { say.Text = e.Message; }
        };
        add.Click += (_, _) =>
        {
            var pick = new OpenFileDialog { Filter = "Pictures (*.png, *.jpg)|*.png;*.jpg;*.jpeg", Multiselect = true, Title = "Pictures of your mod" };
            if (pick.ShowDialog(this) != true) return;
            draft = draft with { Pictures = draft.Pictures.Concat(pick.FileNames).Distinct(StringComparer.OrdinalIgnoreCase).Take(8).ToArray() };
            ShowPictures();
        };
        name.TextChanged += (_, _) => Keep(); text.TextChanged += (_, _) => Keep(); about.TextChanged += (_, _) => Keep(); kind.SelectionChanged += (_, _) => Keep();
        send.Click += async (_, _) =>
        {
            Keep();
            if (mine.IsChecked != true) { say.Text = "Tick the box above first."; return; }
            if (MarketServer.Problem(draft, out _) is { } wrong) { say.Text = wrong; return; }
            var offer = draft;
            foreach (var x in new UIElement[] { send, choose, add, name, text, about, kind, pictures }) x.IsEnabled = false;
            try
            {
                await marketServer!.Upload(offer, new Progress<string>(s => { if (now == deskPage) say.Text = s; }));
                if (draft == offer) draft = new("", "", "", "", "", []);
                SetStatus($"{offer.Name.Trim()} was sent in.");
                if (now == deskPage) ShowDesk(DeskMine, signIn: true);
                return;
            }
            catch (MarketException e) { say.Text = e.Message; if (now != deskPage) SetStatus($"{offer.Name.Trim()} was not sent: {e.Message}"); }
            foreach (var x in new UIElement[] { send, choose, add, name, text, about, kind, pictures }) x.IsEnabled = true;
        };
        ShowFile(); ShowPictures();
        MarketDeskBody.Children.Add(DeskCard(DeskWords("Mod file", bold: true), file, choose));
        MarketDeskBody.Children.Add(DeskCard(DeskWords("Name", bold: true), name, DeskWords("What it does, in one short sentence", bold: true), text, DeskWords("Description", bold: true), about, DeskWords("What in the game it changes", bold: true), kind, ai,
            DeskWords("Switch this on if AI helped with the code, pictures, sounds or texts. The mod then gets a small tag.", 13, colour: "Muted")));
        MarketDeskBody.Children.Add(DeskCard(DeskWords("Pictures", bold: true), DeskWords("One to eight, PNG or JPG. The first one is shown in the shop. Click a picture to take it out.", 14, colour: "Muted"), pictures, add));
        MarketDeskBody.Children.Add(mine);
        MarketDeskBody.Children.Add(say);
        MarketDeskBody.Children.Add(send);
        MarketDeskBody.Children.Add(DeskWords("Somebody looks at every mod before it appears in the marketplace. You can see how it is going in My mods.", 13, colour: "Muted"));
        return Task.CompletedTask;
    }

    // ---------------------------------------------------------------- my mods
    private async Task DeskMine(int now)
    {
        MarketDeskTitle.Text = "My mods";
        MarketDeskBody.Children.Add(DeskWords("One moment...", colour: "Muted"));
        var mods = await marketServer!.MyUploads();
        bool admin = false;
        try { admin = await marketServer.IsAdmin(); } catch (MarketException e) when (!e.SignedOut) { }
        if (now != deskPage) return;
        marketAdmin = admin;
        MarketDeskBody.Children.Clear();
        var hello = DeskWords($"Signed in as {marketServer.Login?.Name}.", colour: "Muted");
        var upload = DeskButton("Upload a mod", true); upload.Click += (_, _) => ShowDesk(DeskUpload, signIn: true);
        var away = DeskButton("Sign out", width: 120); away.Click += async (_, _) => { away.IsEnabled = false; await marketServer.SignOut(); ShowMarketAccount(); CloseMarketMod(back: true); };
        var row = DeskRow(upload);
        if (admin) { var look = DeskButton("Mods waiting", width: 160); look.Click += (_, _) => ShowDesk(DeskWaiting, signIn: true); row.Children.Add(look); }
        row.Children.Add(away);
        MarketDeskBody.Children.Add(hello); MarketDeskBody.Children.Add(row);
        ((FrameworkElement)row).Margin = new(0, 0, 0, 12);
        if (mods.Count == 0) MarketDeskBody.Children.Add(DeskWords("You have not uploaded a mod yet."));
        foreach (var m in mods)
        {
            var title = DeskWords($"{m.Name}  {m.Version}", 17, bold: true); title.Margin = new(2, 0, 2, 2);
            var state = DeskWords(m.Status switch
            {
                "waiting" => "Waiting for somebody to look at it.", "approved" => "Approved! It appears in the marketplace in a few minutes.",
                "published" => "In the marketplace.", _ => "Not accepted" + (m.Note.Length > 0 ? ": " + m.Note : ".")
            }, 14);
            var card = DeskCard(title, state);
            if (m.Status is "waiting" or "rejected")
            {
                var back = DeskButton(m.Status == "waiting" ? "Take it back" : "Remove from list", width: 170);
                back.Click += async (_, _) =>
                {
                    back.IsEnabled = false;
                    try { await marketServer.TakeBack(m); if (now == deskPage) ShowDesk(DeskMine, signIn: true); }
                    catch (MarketException e) { state.Text = e.Message; back.IsEnabled = true; }
                };
                ((StackPanel)card.Child).Children.Add(back);
            }
            MarketDeskBody.Children.Add(card);
        }
    }

    // ---------------------------------------------------------------- for admins: yes or no
    private async Task DeskWaiting(int now)
    {
        MarketDeskTitle.Text = "Mods waiting";
        MarketDeskBody.Children.Add(DeskWords("One moment...", colour: "Muted"));
        var mods = await marketServer!.Waiting();
        if (now != deskPage) return;
        MarketDeskBody.Children.Clear();
        if (mods.Count == 0) MarketDeskBody.Children.Add(DeskWords("Nothing is waiting."));
        foreach (var m in mods)
        {
            var title = DeskWords($"{m.Name}  {m.Version}", 19, bold: true); title.Margin = new(2, 0, 2, 2);
            bool known = market?.Mods.Any(x => x.Id.Equals(m.ModId, StringComparison.OrdinalIgnoreCase)) == true;
            var facts = DeskWords($"by {m.Author}, {m.Category}, {Market.SizeText(m.Size)}{(known ? ", an update" : ", new")}{(m.Ai ? ", made with AI" : "")}. Id: {m.ModId}", 13, colour: "Muted");
            var pictures = new WrapPanel { Margin = new(-3, 0, 0, 6) };
            var say = DeskWords(m.Code ? "This mod contains code. Code can do anything on a PC, so only say yes if you trust its maker or looked at the code." : "This mod says it has no code.", 14);
            var why = DeskField("Reason", "", 500);
            var yes = DeskButton("Approve", true, 140); var no = DeskButton("Say no", width: 120); var test = DeskButton("Save the file", width: 150);
            async Task Do(Func<Task> what, bool over)
            {
                yes.IsEnabled = no.IsEnabled = test.IsEnabled = false;
                try { await what(); if (over && now == deskPage) { ShowDesk(DeskWaiting, signIn: true); return; } }
                catch (MarketException e) { say.Text = e.Message; }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException) { say.Text = "The file could not be saved: " + e.Message; }
                yes.IsEnabled = no.IsEnabled = test.IsEnabled = true;
            }
            yes.Click += async (_, _) => await Do(() => marketServer.Decide(m, true, ""), true);
            no.Click += async (_, _) =>
            {
                if (why.Text.Trim().Length == 0) { say.Text = "Write a short reason below first, so its maker knows what to change."; why.Focus(); return; }
                await Do(() => marketServer.Decide(m, false, why.Text), true);
            };
            test.Click += async (_, _) =>
            {
                var pick = new SaveFileDialog { Filter = "LTDLauncher mods (*.ltdlmod)|*.ltdlmod", FileName = $"{m.ModId}-{m.Version}.ltdlmod", Title = "Save the mod to look at it" };
                if (pick.ShowDialog(this) != true) return;
                await Do(async () =>
                {
                    var bytes = await marketServer.WaitingFile(m.File);
                    if (!Convert.ToHexString(SHA256.HashData(bytes)).Equals(m.Sha256, StringComparison.OrdinalIgnoreCase)) throw new MarketException("The file is not the one that was announced. Say no to this one.");
                    await File.WriteAllBytesAsync(pick.FileName, bytes);
                    say.Text = "Saved. Look inside or install it from there before you say yes.";
                }, false);
            };
            MarketDeskBody.Children.Add(DeskCard(title, facts, pictures, DeskWords(m.Short, bold: true), DeskWords(m.About, 14), say, DeskRow(yes, test), DeskWords("Or a no, with the reason:", 14, colour: "Muted"), why, no));
            _ = ShowWaitingPictures(m, pictures, now);
        }
    }

    private async Task ShowWaitingPictures(MarketUpload m, WrapPanel into, int now)
    {
        foreach (var name in m.Pictures)
            try
            {
                var bytes = await marketServer!.WaitingFile(name);
                if (now != deskPage) return;
                var source = bytes.Length <= MarketServer.LargestPicture ? await Task.Run(() => DeskPicture(bytes, 560)) : null;
                into.Children.Add(new MarketPicture { Kind = m.Category, Source = source, Round = new(12), Width = 280, Margin = new(3) });
            }
            catch (MarketException) { }
    }

    // ---------------------------------------------------------------- likes and reports, on a mod's page
    private async void ShowMarketLike(MarketMod mod)
    {
        MarketLike.Visibility = MarketReport.Visibility = marketServer is { Site.Accounts: true } ? Visibility.Visible : Visibility.Collapsed;
        if (marketServer is not { Site.Accounts: true }) return;
        void Say() => MarketLike.Content = marketLikes?.Contains(mod.Id) == true ? "Liked" : "Like";
        Say();
        if (marketServer.Login is null || marketLikes is not null) return;
        try { marketLikes = await marketServer.MyLikes(); }
        catch (MarketException) { ShowMarketAccount(); return; }
        if (marketOpen == mod) Say();
    }

    private async void MarketLike_Click(object sender, RoutedEventArgs e)
    {
        if (marketOpen is not { } mod || marketServer is null) return;
        if (marketServer.Login is null) { ShowDesk(_ => { CloseMarketMod(back: true); ShowMarketLike(mod); return Task.CompletedTask; }, signIn: true); return; }
        MarketLike.IsEnabled = false;
        try
        {
            marketLikes ??= await marketServer.MyLikes();
            bool on = !marketLikes.Contains(mod.Id);
            await marketServer.Like(mod.Id, on);
            if (on) marketLikes.Add(mod.Id); else marketLikes.Remove(mod.Id);
            if (marketOpen == mod) MarketLike.Content = on ? "Liked" : "Like";
        }
        catch (MarketException x) { MarketGetNote.Text = x.Message; MarketGetNote.Visibility = Visibility.Visible; ShowMarketAccount(); }
        finally { MarketLike.IsEnabled = true; }
    }

    private void MarketReport_Click(object sender, RoutedEventArgs e)
    {
        if (marketOpen is not { } mod) return;
        ShowDesk(_ =>
        {
            MarketDeskTitle.Text = $"Report {mod.Name}";
            var why = DeskField("What is wrong", "", 500, 4);
            var say = DeskWords("", 14);
            var send = DeskButton("Send", true, 140);
            send.Click += async (_, _) =>
            {
                if (why.Text.Trim().Length < 3) { say.Text = "Write a few words about what is wrong."; return; }
                send.IsEnabled = false;
                try { await marketServer!.Report(mod.Id, why.Text); why.IsEnabled = false; say.Text = "Thank you. Somebody will look at it."; }
                catch (MarketException x) { say.Text = x.Message; send.IsEnabled = true; }
            };
            MarketDeskBody.Children.Add(DeskCard(DeskWords("What is wrong with this mod?", bold: true), why, say, send));
            return Task.CompletedTask;
        }, signIn: true);
    }

    // ---------------------------------------------------------------- getting a mod
    private async Task GetMod(MarketMod mod)
    {
        if (project is null) { MarketGetNote.Text = "Set up the game first (Settings). Mods are built from your own game files."; MarketGetNote.Visibility = Visibility.Visible; return; }
        if (installingMods) { MarketGetNote.Text = "A mod is already being installed."; MarketGetNote.Visibility = Visibility.Visible; return; }
        string? file = null;
        MarketGet.IsEnabled = false;
        try
        {
            file = await marketServer!.Download(mod, new Progress<double>(p => { if (marketOpen == mod && !MarketGet.IsEnabled) MarketGet.Content = p.ToString("P0", CultureInfo.InvariantCulture).Replace(" ", ""); }));
            await InstallModFiles([file]);
        }
        catch (MarketException e) { if (marketOpen == mod) { ShowMarketGet(); MarketGetNote.Text = e.Message; MarketGetNote.Visibility = Visibility.Visible; } else SetStatus(e.Message); return; }
        finally { if (file is not null) try { File.Delete(file); } catch (Exception e) when (e is IOException or UnauthorizedAccessException) { } }
        if (marketOpen == mod) ShowMarketGet();
    }
}
