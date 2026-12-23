using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using Microsoft.Win32;

namespace LTDLauncher;

/// <summary>v0.2: the Saves page (profiles: import, export, edit, open folder, backups), Mii files over a resident, and files
/// dropped on the window.</summary>
public partial class MainWindow
{
    public sealed record SaveRow(string Name, string Detail, bool Chosen, bool HasIsland)
    {
        public Visibility ChosenVisibility => Chosen ? Visibility.Visible : Visibility.Collapsed;
        public Visibility ChooseVisibility => Chosen ? Visibility.Collapsed : Visibility.Visible;
        public string FolderName => "Open the folder of " + Name;
    }

    private bool GameOpen => runningGame is not null || project?.AlreadyRunning() == true;

    private void LoadSaves()
    {
        if (project is null) { SaveList.ItemsSource = null; SavesStatus.Text = "Saves need the project build (Versions)."; return; }
        var profiles = new Profiles(project);
        SaveList.ItemsSource = profiles.Names().Select(n =>
        {
            var dir = profiles.PathOf(n);
            bool island = Profiles.HasIsland(dir);
            var played = island ? File.GetLastWriteTime(Path.Combine(dir, "save", "Player.sav")) : default;
            return new SaveRow(n, (island ? $"Island last saved {played:d MMMM yyyy, HH:mm}" : "No island yet: the game starts a new one") + (Profiles.NoMods(dir) ? "  /  no mods" : ""), n == profiles.Active, island);
        }).ToArray();
        SavesStatus.Text = GameOpen ? "The game is open: close it to import, edit or restore a save." : "";
    }

    private bool ClosedFor(string what)
    {
        if (!GameOpen) return true;
        SavesStatus.Text = MiiStatus.Text = $"Close the game first, then {what}.";
        return false;
    }

    private void SaveChoose_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not FrameworkElement { Tag: SaveRow row }) return;
        ProfileChoice.SelectedItem = row.Name;                  // (Profile_Changed does the rest, and refuses while the game runs)
        LoadSaves();
    }

    private void SaveNew_Click(object sender, RoutedEventArgs e) { NewProfile_Click(sender, e); LoadSaves(); }

    private void SaveFolder_Click(object sender, RoutedEventArgs e)
    {
        if (project is not null && sender is FrameworkElement { Tag: SaveRow row }) OpenPath(new Profiles(project).PathOf(row.Name), true);
    }

    private void SaveBackups_Click(object sender, RoutedEventArgs e)
    {
        if (project is null || sender is not FrameworkElement { Tag: SaveRow row }) return;
        ProfileDialog.Show(this, new Profiles(project), row.Name, GameOpen, () => SaveNew_Click(sender, e), () => SaveImportNew_Click(sender, e));
        LoadSaves();
    }

    private string? PickSave(string title)
    {
        var pick = new OpenFileDialog { Title = title, Filter = "A save (*.zip, or one of its .sav files)|*.zip;*.sav" };
        return pick.ShowDialog(this) == true ? pick.FileName : null;
    }

    private void SaveImportNew_Click(object sender, RoutedEventArgs e)
    {
        if (PickSave("Choose a save: a .zip, or the Player.sav in a save folder") is { } file) ImportSaveAsNew(file);
    }

    private void ImportSaveAsNew(string file)
    {
        if (project is null) return;
        var name = file.EndsWith(".zip", StringComparison.OrdinalIgnoreCase) ? Path.GetFileNameWithoutExtension(file) : Path.GetFileName(Path.GetDirectoryName(file)) ?? "";
        if (name.Equals("save", StringComparison.OrdinalIgnoreCase)) name = Path.GetFileName(Path.GetDirectoryName(Path.GetDirectoryName(file))) ?? "";
        if (Profiles.CheckName(name) is not null) name = "";
        if (NamePrompt.Ask(this, "Import a save", "A name for the new profile. It gets a copy of the save; the file you picked stays as it is.", name) is not { } chosen) return;
        AddProfile(p => p.Import(chosen, file), chosen);
        LoadSaves();
        SavesStatus.Text = Status.Text;
    }

    private void SaveImportInto_Click(object sender, RoutedEventArgs e)
    {
        if (project is null || sender is not FrameworkElement { Tag: SaveRow row } || !ClosedFor("import")) return;
        if (PickSave($"Choose the save to put into {row.Name}") is not { } file) return;
        if (row.HasIsland && MessageBox.Show(this, $"Put this save into the profile {row.Name}?\n\n{file}\n\nThe island it has now is kept as a backup (Backups).", "Import a save",
                MessageBoxButton.YesNo, MessageBoxImage.Question, MessageBoxResult.No) != MessageBoxResult.Yes) return;
        try
        {
            var profiles = new Profiles(project);
            profiles.ReplaceSave(profiles.PathOf(row.Name), file);
            LoadSaves(); LoadMiiSaves();
            SavesStatus.Text = $"{row.Name} now holds the save you picked." + (row.HasIsland ? " The one from before is under Backups." : "");
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or InvalidOperationException) { SavesStatus.Text = "Not imported: " + ex.Message; }
    }

    private async void SaveExport_Click(object sender, RoutedEventArgs e)
    {
        if (project is null || sender is not FrameworkElement { Tag: SaveRow row } || !ClosedFor("export")) return;
        var to = new SaveFileDialog { Title = "Export the save of " + row.Name, FileName = $"{Safe(row.Name)} {DateTime.Now:yyyy-MM-dd}.zip", Filter = "Zip file (*.zip)|*.zip" };
        if (to.ShowDialog(this) != true) return;
        var dir = new Profiles(project).PathOf(row.Name);
        SavesStatus.Text = "Exporting...";
        try { await Task.Run(() => Profiles.Export(dir, to.FileName)); SavesStatus.Text = $"Exported {row.Name} to {to.FileName}"; }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or InvalidOperationException) { SavesStatus.Text = "Not exported: " + ex.Message; }
    }

    private async void SaveEdit_Click(object sender, RoutedEventArgs e)
    {
        if (project is null || Miis is not { } m || sender is not FrameworkElement { Tag: SaveRow row } || !ClosedFor("edit the save")) return;
        var dir = new Profiles(project).PathOf(row.Name);
        SavesStatus.Text = "Reading the save...";
        try
        {
            var values = await Task.Run(() => m.SaveValues(dir));
            SavesStatus.Text = "";
            if (ValueEditor.Show(this, "Edit " + row.Name, "The save is backed up before anything is written. Miis are edited on the Miis page.", values, c => Task.Run(() => m.EditSave(dir, c))))
            { LoadSaves(); SavesStatus.Text = $"Saved. The save from before is under Backups of {row.Name}."; }
        }
        catch (Exception ex) when (ex is InvalidOperationException or IOException or JsonException or System.ComponentModel.Win32Exception) { SavesStatus.Text = "The save could not be read: " + ex.Message.Split('\n').Last(); }
    }

    // ---------------------------------------------------------------- Miis: files over a resident, and one Mii's values
    private const string MiiFiles = "Mii files (*.ltdmii, *.ltd)|*.ltdmii;*.ltd";

    private async void MiiEdit_Click(object sender, RoutedEventArgs e)
    {
        if (Miis is not { } m || sender is not FrameworkElement { Tag: MiiRow row } || MiiSaveChoice.SelectedItem is not MiiSave save || !ClosedFor("edit a Mii")) return;
        try
        {
            var values = await Task.Run(() => m.Details(save.Profile, row.Slot));
            if (!ValueEditor.Show(this, "Edit " + row.Name, "The save is backed up before anything is written.", values, c => Task.Run(() => m.Edit(save.Profile, row.Slot, c)))) return;
            RefreshMiis($"Saved {row.Name}. The save from before is under Open backups.");
        }
        catch (Exception ex) when (ex is InvalidOperationException or IOException or JsonException or System.ComponentModel.Win32Exception) { MiiStatus.Text = "That Mii could not be read: " + ex.Message.Split('\n').Last(); }
    }

    private async void MiiReplace_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not FrameworkElement { Tag: MiiRow row } || !ClosedFor("replace a Mii")) return;
        var pick = new OpenFileDialog { Title = $"Choose the Mii that replaces {row.Name}", Filter = MiiFiles };
        if (pick.ShowDialog(this) == true) await ReplaceMii(pick.FileName, new MiiEntry(row.Slot, row.Name, ""));
    }

    private async void MiiImport_Click(object sender, RoutedEventArgs e)
    {
        if (!ClosedFor("import a Mii")) return;
        var pick = new OpenFileDialog { Title = "Import a Mii", Filter = MiiFiles };
        if (pick.ShowDialog(this) == true) await ReplaceMii(pick.FileName, null);
    }

    /// <summary>Puts a Mii file over a resident (asked for when none is given); its home, friends and level stay.</summary>
    private async Task ReplaceMii(string file, MiiEntry? resident)
    {
        if (Miis is not { } m || MiiSaveChoice.SelectedItem is not MiiSave save) { MiiStatus.Text = "Choose an island first."; return; }
        try
        {
            var info = await Task.Run(() => m.Info(file));
            var name = info.Name.Length > 0 ? info.Name : Path.GetFileNameWithoutExtension(file);
            if (resident is null)
            {
                var all = await Task.Run(() => m.List(save.Profile));
                if (all.Count == 0) { MiiStatus.Text = "There is no Mii on this island yet: make one in the game first."; return; }
                resident = MiiPicker.Ask(this, $"Who becomes {name}?", "The Mii you choose is replaced. Its home, friends and level stay, and go to the new Mii.", all);
                if (resident is null) return;
            }
            else if (MessageBox.Show(this, $"Replace {resident.Name} with {name}?\n\n" + (info.Details ? "Look, name, voice, personality and birthday come from the file." : "This file holds only a look: the name and personality stay.")
                    + "\nHome, friends and level stay. The save is backed up first.", "Replace a Mii", MessageBoxButton.YesNo, MessageBoxImage.Question, MessageBoxResult.No) != MessageBoxResult.Yes) return;
            var slot = resident.Slot;
            await Task.Run(() => m.Replace(save.Profile, slot, file));
            RefreshMiis($"{resident.Name} is now {name}. The save from before is under Open backups.");
        }
        catch (Exception ex) when (ex is InvalidOperationException or IOException or JsonException or System.ComponentModel.Win32Exception) { MiiStatus.Text = "Not imported: " + ex.Message.Split('\n').Last(); }
    }

    // ---------------------------------------------------------------- files dropped on the window
    private static bool Droppable(string f) => Path.GetExtension(f).ToLowerInvariant() is ".ltdlmod" or ".ltdmii" or ".ltd" or ".ltdllook" or ".zip";

    private async Task TakeDropped(string file)
    {
        switch (Path.GetExtension(file).ToLowerInvariant())
        {
            case ".ltdllook": LoadLookFile(file); break;
            case ".zip": ShowPage("saves"); ImportSaveAsNew(file); break;
            default: ShowPage("miis"); if (ClosedFor("import a Mii")) await ReplaceMii(file, null); break;
        }
    }
}
