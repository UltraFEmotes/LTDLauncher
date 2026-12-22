<img src="assets/logo.png" alt="LTDLauncher logo" width="180">

# LTDLauncher

An unofficial launcher and modding kit for the PC port of *Tomodachi Life: Living the Dream*.

**This repository contains no game files and no keys.** You build the game on your own PC, from your own copy and your own console's keys. This is a fan project. It is not connected to or endorsed by Nintendo.

## What it does

- **Sets up the game** from your own files, with a progress bar. You can stop and go on later.
- **Mods:** drop a `.ltdlmod` on the window to install it. Mods that change the same file are combined.
- **Profiles:** separate islands, with a save backup before every visit with mods.
- **Settings, controls and Miis** in one place.
- **Renderer fixes** for Vulkan: missing Mii portraits, leftover menu layers, and walls flashing black.
- **LTDSDK:** make text, texture, sound, building, minigame and code mods. See [the docs](https://ltdlauncher.gitbook.io/ltdlauncher-docs).

## What you need

- Windows 10 or 11, 64-bit, and a graphics card with Vulkan 1.3
- About 15 GB free, and 8 GB of memory (16 GB is better)
- The [.NET 10 Desktop Runtime](https://dotnet.microsoft.com/download/dotnet/10.0)
- Your own game, version **1.0.0** (`.nsp`, `.nsz` or `.xci`), and your own `prod.keys`

Please do not ask for game files or keys here.

## Install

1. Download the release and unpack it to a short path, such as `C:\Games\LTDLauncher`.
2. Start `launcher\LTDLauncher.exe` and press **Set Up the Game**.
3. Choose your game file and your keys. The keys are used where they are, and are never copied, shown or sent anywhere.
4. Wait: about 2 to 3 hours on a 4-core laptop (measured: 2 h 13 min on a Ryzen 5 3550H, not counting about 6 minutes to unpack the game), less on a faster PC.
5. Press **Visit Island**.

## Known issues

- **Tested on one PC, with an AMD graphics chip.** NVIDIA and Intel should work, but nobody has tried them yet.
- The first start can pause for a few seconds at a time while loading. It goes on by itself.
- Large islands run slowly.
- Rarely, a big shadow covers part of the island for one frame.
- Game 1.0.4 is not supported.

## Source

| Folder | What it is |
| --- | --- |
| `launcher` | The launcher (C#, WPF). Build it with `dotnet build launcher`. |
| `sdk-tools`, `docs` | LTDSDK and its documentation |
| `native-test/upstream` | The PC port, unchanged except for the added `scripts/ltd_install.py` |
| `renderer` | The port's files we changed, and how to build them |

## Credits and licence

The PC port is [TomodachiLife-recomp](https://github.com/josiahg2502-glitch/TomodachiLife-recomp), built on [ssbu-recomp](https://github.com/Denkishi/ssbu-recomp). This project uses commit `b7ba15075e`. Its own credits are in `native-test/upstream/README.md`.

Licensed under the [GNU GPL v3](LICENSE).
