# macOS

New in 0.3.2, for Macs with an Apple chip (M1 or newer) and for Macs with an Intel processor.

{% hint style="warning" %}
It was tested on one MacBook with an Apple chip and 8 GB of memory. The Intel version was only tested on that same MacBook, through Rosetta, not on a real Intel Mac. If you have one, please [tell us how it goes](https://github.com/UltraFEmotes/LTDLauncher/issues).
{% endhint %}

## What you need

- macOS 14.4 or newer
- About 20 GB free, and 8 GB of memory (16 GB is better)
- Your own game, version **1.0.0** (`.nsp`, `.nsz` or `.xci`), and your own `prod.keys`

## Install

1. Unpack the macOS download, and put the folder where it can stay, such as your home folder.
2. Open the **Terminal** app.
3. Type `bash ` with a space behind it. Drag the file `mac/install.sh` from the folder into the window, then your game file, then your `prod.keys`. It now looks like this:

```bash
bash /Users/you/LTDLauncher/mac/install.sh /Users/you/your-game.nsp /Users/you/prod.keys
```

4. Press Return.

If your Mac asks to install the **Command Line Tools**, say yes, wait for the end, and run the line again. They are Apple's own and free.

The installer then gets the parts it needs into the LTDLauncher folder, unpacks your game and builds it. It never asks for your password, and it installs nothing into your system. The build happens once and took about 30 minutes on our MacBook. An older Mac needs longer. If it stops, run the same line again: it goes on where it was.

If you unpacked the game already, give that folder instead of the two files (it holds `exefs` and `romfs`).

## Play

Open **LTDLauncher** with Spotlight, or from the `Applications` folder in your home folder, and press **Visit Island**. It has the same pages as on Windows and Linux.

If the LTDLauncher folder is inside Documents, Desktop or Downloads, macOS asks once if LTDLauncher may open files there. Press **Allow**, your game is in there.

If you move the LTDLauncher folder, run `bash mac/app.sh` in it once.

**Controllers:** Xbox, PlayStation and Switch controllers connect in your Mac's Bluetooth settings, or with a cable. Then open the [Controls](../launcher/controls.md) page.

## The Mod SDK on macOS

Use the project's Python for every command in this documentation:

```bash
native-test/upstream/deps/venv/bin/python sdk-tools/ltdkit.py text find "good morning"
```

A `.ltdlmod` made with `ltdkit pack` works on Windows, Linux and macOS.

## Remove

Delete `LTDLauncher.app` from the `Applications` folder in your home folder, and the LTDLauncher folder. Your islands are in `native-test/profiles`: copy them first.
