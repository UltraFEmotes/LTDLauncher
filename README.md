<img src="assets/banner.jpg" alt="LTDL: LTDLauncher + Mod SDK, with seven Miis in front of an island" width="800">

# LTDLauncher

An unofficial launcher and modding kit for the PC port of *Tomodachi Life: Living the Dream*.

**This repository contains no game files and no keys.** You build the game on your own PC, from your own copy and your own console's keys. This is a fan project. It is not connected to or endorsed by Nintendo.

## What it does

- **Sets up the game** from your own files, with a progress bar. You can stop and go on later.
- **Mods:** drop a `.ltdlmod`, or the `.zip` it came in, on the window to install it. Mods that change the same file are combined.
- **Marketplace:** find mods, install them with one click, and share your own.
- **Saves:** separate islands you can import, export and edit. Every change is backed up first. Each one can have a shortcut that opens it right away.
- **Miis:** export residents, and put Mii files (`.ltdmii`, or ShareMii's `.ltd`) over the ones on your island.
- **Look:** the game's moving menu background in any colour, themes, and your own picture or font.
- **Controls:** connect a Switch, Switch 2, Xbox or PlayStation controller, and change every button and key with a click. A controller also works in the launcher itself.
- **Settings** in one place: graphics, sound, FPS, fast-forward and your Discord status.
- **Renderer fixes** for Vulkan: missing Mii portraits, leftover menu layers, and walls flashing black.
- **LTDSDK:** make clothes, Mii parts, buildings and shops that do what you want, 3D models with animations, minigames, menus, text, textures, sounds and code mods. See [the docs](https://ltdlauncher.gitbook.io/ltdlauncher-docs).

## What you need

- Windows 10 or 11, or Linux, 64-bit, and a graphics card with Vulkan 1.3. Or a Mac with macOS 14.4 or newer, with an Apple chip or an Intel processor
- About 15 GB free (20 GB on Linux and macOS), and 8 GB of memory (16 GB is better)
- On Windows, the [.NET 10 Desktop Runtime](https://dotnet.microsoft.com/download/dotnet/10.0)
- On Windows, the [Microsoft Visual C++ Runtime (x64)](https://aka.ms/vs/17/release/vc_redist.x64.exe). Many PCs have it already; the launcher tells you if yours does not.
- Your own game, version **1.0.0** (`.nsp`, `.nsz` or `.xci`), and your own `prod.keys`

Please do not ask for game files or keys here.

## Install on Windows

1. Download the release and unpack it to a short path, such as `C:\Games\LTDLauncher`.
2. Start `launcher\LTDLauncher.exe` and press **Set Up the Game**.
3. Choose your game file and your keys. The keys are used where they are, and are never copied, shown or sent anywhere.
4. Wait: about 2 to 3 hours on a 4-core laptop (measured: 2 h 13 min on a Ryzen 5 3550H, not counting about 6 minutes to unpack the game), less on a faster PC.
5. Press **Visit Island**.

## Install on Linux

Unpack the Linux download into your home folder, open a terminal in it, and run:

```bash
linux/install.sh /path/to/your-game.nsp /path/to/prod.keys
```

It installs the build tools with your system's package manager (apt, pacman, dnf or zypper; a container on SteamOS and Bazzite), builds the game, and adds LTDLauncher to your application menu. The launcher looks and works the same as on Windows. Details are in [the Linux page](docs/getting-started/linux.md).

## Install on macOS

Unpack the macOS download, open the Terminal app, and run:

```bash
bash /path/to/LTDLauncher/mac/install.sh /path/to/your-game.nsp /path/to/prod.keys
```

You can drag the files into the Terminal instead of typing their paths. It gets everything it needs into the LTDLauncher folder, builds the game, and puts LTDLauncher into the Applications folder in your home folder. It works on Apple and Intel Macs. Details are in [the macOS page](docs/getting-started/macos.md).

## Known issues

- **Tested on one PC, with an AMD graphics chip.** NVIDIA and Intel should work, but nobody has tried them yet. The Linux version is a beta: it was only tested inside Windows (WSL), with a software graphics driver.
- **The macOS version is new.** It was tested on one MacBook with an Apple chip. The Intel version was only tested on that MacBook too, through Rosetta.
- The first start can pause for a few seconds at a time while loading. It goes on by itself.
- Large islands run slowly.
- Rarely, a big shadow covers part of the island for one frame.
- A Mii file replaces a resident. It cannot add a new one yet.
- Game 1.0.4 is not supported.

## Source

| Folder | What it is |
| --- | --- |
| `launcher` | The Windows launcher (C#, WPF). Build it with `dotnet build launcher`. |
| `linux` | The launcher for Linux and macOS, and the Linux installer (Python, Bash) |
| `mac` | The macOS installer and app |
| `sdk-tools`, `docs` | LTDSDK and its documentation |
| `native-test/upstream` | The PC port, unchanged except for the added `scripts/ltd_install.py` |
| `renderer` | The port's files we changed, and how to build them |

## Credits and licence

The PC port is [TomodachiLife-recomp](https://github.com/josiahg2502-glitch/TomodachiLife-recomp), built on [ssbu-recomp](https://github.com/Denkishi/ssbu-recomp). This project uses commit `b7ba15075e`. Its own credits are in `native-test/upstream/README.md`.

Mii files follow [ShareMii](https://github.com/Star-F0rce/ShareMii) by Star-F0rce (GPL v3).

Licensed under the [GNU GPL v3](LICENSE).
