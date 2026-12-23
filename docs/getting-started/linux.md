# Linux

This is a beta. It was tested on Ubuntu inside Windows (WSL) with a software graphics driver, not yet on a real Linux PC with a real graphics card. If you try it, please [tell us how it goes](https://github.com/UltraFEmotes/LTDLauncher/issues).

The Linux version builds the game on your own PC, so it does not depend on one distribution.

## What you need

- A 64-bit Intel or AMD processor, and a graphics card with Vulkan 1.3
- About 20 GB free, and 8 GB of memory (16 GB is better)
- Your own game, version **1.0.0** (`.nsp`, `.nsz` or `.xci`), and your own `prod.keys`

## Install

Unpack the download into your home folder, open a terminal in it, and run:

```bash
linux/install.sh /path/to/your-game.nsp /path/to/prod.keys
```

It installs the build tools (your system asks for your password), unpacks the game, builds it, and adds **LTDLauncher** to your application menu. The build happens once and takes a while: about 1.5 to 2 hours on a 4-core laptop (worked out from our test builds on a Ryzen 5 3550H), less on a faster PC, more with less than 8 GB of memory. If it stops, run the same command again: it goes on where it was.

If you unpacked the game already, give that folder instead: `linux/install.sh /path/to/folder` (it holds `exefs` and `romfs`).

| System | Tools come from |
| --- | --- |
| Ubuntu, Debian, Mint, Pop!_OS | apt |
| Arch, Manjaro, EndeavourOS, CachyOS | pacman |
| Fedora, Nobara | dnf |
| openSUSE | zypper |
| SteamOS, Bazzite, Silverblue, Kinoite | a distrobox container in your home folder |
| Anything else | install the list from `linux/packages.sh --list`, then add `--no-system` |

## Play

Open LTDLauncher and press **Visit Island**. It has the same pages as on Windows: mods, [Miis](../launcher/miis.md), [saves](../launcher/saves.md), settings and its [look](../launcher/look.md). You can drop a `.ltdlmod`, a Mii or a save on the window.

In a terminal, `linux/ltdlauncher.sh --play` starts the game and `linux/ltdlauncher.sh --help` lists the rest.

The window needs GTK 4.6 or newer, which the installer adds. Without it a plain window opens, with the same functions. `linux/ltdlauncher.sh --plain` always opens that one.

## The Mod SDK on Linux

Use the project's Python for every command in this documentation:

```bash
native-test/upstream/deps/venv/bin/python sdk-tools/ltdkit.py text find "good morning"
```

Code mods are built as `plugin.so` instead of `plugin.dll`. Ship the `.ltdlmod` with its source, as `ltdkit pack` does by default, and one file works on both systems.

## Remove

`linux/desktop.sh --remove` takes LTDLauncher out of the menu. Your islands are in `native-test/profiles`: copy them before you delete the folder.
