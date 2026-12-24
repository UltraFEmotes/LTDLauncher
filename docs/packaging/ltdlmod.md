# .ltdlmod files

A `.ltdlmod` is the file players install. It holds only your changes, never the game's files.

```powershell
ltdkit pack my-mod
```

This makes `my-mod-0.1.0.ltdlmod`. You can edit full exports: `pack` keeps only the lines, values, rows and pictures that differ from the game.

Mii files (`.ltd`, `.ltdmii`) that a code mod reads go in a folder named `miis`.

To try it as a player would:

```powershell
ltdkit compile my-mod-0.1.0.ltdlmod --into .\mod-kit
```

## Installing one

Drop it on LTDLauncher, or use **Mods > Install**. It is built on the player's PC from their own game. The launcher says so first if it contains code.

## Before you share it

* If it uses something from LTDSDK 0.2.1 or later, players need that version too. `pack` tells you, and adds it to the description.
* Test it on an island that never had your mod.
* Put your name and a short description in `mod.json`.
* Use only art, sound and code you may share.
