# Saves

Every profile is an island of its own. The **Saves** page lists them.

| Button | What it does |
| --- | --- |
| **Import as a new profile** | Copies a save into a new profile. Choose a `.zip`, or the `Player.sav` in a save folder. You can also drop the `.zip` on the window. |
| **Play on this** | Uses this profile for your visits. |
| **Edit save** | Money, island name, your name, and the hemisphere. |
| **Import** | Puts another save into this profile. |
| **Export** | Writes the save to a `.zip` you can keep, share, or import on another PC (Windows or Linux). |
| **Open folder** | Shows the profile's files. |
| **Backups** | Puts an older save back. |

A save is three files (`Map.sav`, `Mii.sav`, `Player.sav`) and a few folders. It has to come from game 1.0.0.

## Backups

The launcher copies the whole save before every change it makes: a visit with mods, an import, a replaced Mii, and an edit. It never changes a save while the game is open.

## The same in a terminal

```powershell
ltdkit save show --profile .\native-test\profiles\Island
ltdkit save set money=50000 "island=Sunny Isle" --profile .\native-test\profiles\Island
ltdkit save field Player.Money --profile .\native-test\profiles\Island
```

`save field` reads any value of the save by its full name or its hash. It changes nothing.
