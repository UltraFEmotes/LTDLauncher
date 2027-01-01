# Saves

Every profile is an island of its own. The **Saves** page (**Island > Saves**) lists them.

| Button | What it does |
| --- | --- |
| **Import as a new profile** | Copies a save into a new profile. Choose a `.zip`, or the `Player.sav` in a save folder. You can also drop the `.zip` on the window. |
| **Play on this** | Uses this profile for your visits. |
| **Edit save** | Money, island name, your name, and the hemisphere. |
| **Import** | Puts another save into this profile. |
| **Export** | Writes the save to a `.zip` you can keep, share, or import on another computer (Windows, Linux or macOS). |
| **Open folder** | Shows the profile's files. |
| **Shortcut** | Makes an icon that opens this island right away, without the launcher's window. See [below](#a-shortcut-to-an-island). |
| **Backups** | Puts an older save back. |

A save is three files (`Map.sav`, `Mii.sav`, `Player.sav`) and a few folders. It has to come from game 1.0.0.

## A shortcut to an island

**Shortcut** puts an icon for the island on your desktop (Windows), in your application menu (Linux) or into your Applications folder (macOS). It starts the game with the mods you have ticked.

On a Steam Deck, find the icon in the application menu, right-click it and choose **Add to Steam**. Then the island is in your Steam library. We do not have a Steam Deck ourselves, but a player told us that LTDLauncher works well on theirs.

## Backups

The launcher copies the whole save before every change it makes: a visit with mods, an import, a replaced Mii, and an edit. It never changes a save while the game is open.

## The same in a terminal

```powershell
ltdkit save show --profile .\native-test\profiles\Island
ltdkit save set money=50000 "island=Sunny Isle" --profile .\native-test\profiles\Island
ltdkit save field Player.Money --profile .\native-test\profiles\Island
```

`save field` reads any value of the save by its full name or its hash. It changes nothing.
