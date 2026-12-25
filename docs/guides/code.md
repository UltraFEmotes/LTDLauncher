# Code mods

A code mod is a C or C++ plugin. It can hook a game function by its address, hook a system function by name, and read or change the game's memory.

```powershell
ltdkit code new --mod my-mod --name "My mod"
# write your hooks in my-mod\code\src
ltdkit code build my-mod
```

No Visual Studio is needed: the setup's own compiler is used. The functions you can call are in `sdk-tools/codemod/include/ltdmod.h`.

{% hint style="danger" %}
A code mod is a real program with the same rights as the game. The launcher asks before every visit that runs one. Only use code from people you trust.
{% endhint %}

* Addresses are for game **1.0.0** only.
* Small `.txt`, `.json` and `.ini` files next to the plugin are brought along, so use them for settings.

* `ltd_read_island_file` and `ltd_write_island_file` keep a small file for each island, for example who chose what.

## Examples

In `sdk-tools/examples`:

| Folder | Shows |
| --- | --- |
| `own-buildings` | A shop with its own stock, and a building with its own scene. See [Places and objects](places.md). |
| `free-mii-parts` | New buttons in the Mii editor, and drawing on faces. See [Mii parts](mii-parts.md). |
| `genders-and-pronouns` | New buttons on the game's screens, and other words in sentences. See [Menus](menus.md). |
| `starter-miis` | More Miis to start with. See [Menus](menus.md). |
| `own-accessories` | A fox tail that swings, and a flat sign. See [Clothing](clothing.md). |
| `own-gifts` | A cat guitar, two little quirks and an accent. See [Goods, quirks and accents](goods-and-quirks.md). |
| `code-probe` | A tool to look into the running game. See [below](#find-your-own-functions). |

## Windows, questions and money

`ltdscene.h` lets you write what happens like a little script. The game's own windows are used.

```c
#include "ltdscene.h"

static void hat_seller(void *unused) {
    ltd_say("Hello! I sell hats.");
    if (!ltd_ask("One hat for $5?", "No, thanks", "Yes")) return;
    if (ltd_money(0) < 500) { ltd_say("You need more money."); return; }
    ltd_money(-500);
    ltd_say("It suits you.");
}
```

| Function | Does |
| --- | --- |
| `ltd_scene_init(api)` | Call it once in `tomo_mod_init`. |
| `ltd_scene(function, data)` | Starts a scene. |
| `ltd_say(text, ...)` | A window with OK. Works like `printf`. Long texts get more windows. |
| `ltd_ask(question, first, second)` | Two buttons. Returns 0 or 1. The B button is the first one. |
| `ltd_choose(answers, count)` | A list of up to 200 answers. Returns its number. |
| `ltd_money(cents)` | Gives or takes money. `ltd_money(0)` only looks. |
| `ltd_miis(list, most)` | The residents and their names. |
| `ltd_wait(ms)` | Waits. The game goes on. |
| `ltd_on_game(function, data)` | Runs a function of yours on the game's thread. A scene must not call the game itself. |
| `ltd_every_frame(function)` | Calls a function of yours once per frame. |
| `ltd_screen_shown(c, name)` | Is this screen of the game open? |

To run a scene when the player enters a building, see [Places and objects](places.md#a-building-that-does-something).

## Accents

`ltdvoice.h` lets Miis speak with the voice of another country. See [Goods, quirks and accents](goods-and-quirks.md#accents).

## Values for each thread

`__thread` and `thread_local` work as you would expect, also when several code mods are on.

## Known functions

| Address | What it does |
| --- | --- |
| `0x71005ef6e4` | Gets a message by its label. |
| `0x71006f4f00` | Tells which pronouns a Mii has: 0 he, 1 she, 2 they. `x0` is the Mii. |
| `0x7101e77480` | Gets the word for a pronoun. `x0` points to the choice, `x1` to the case. |
| `0x710231595c` | Finds a piece of a menu. `x0` is the layout, `x1` its path, like `L_ListGender_00/L_BtnMale_00`. |
| `0x7100833184` | Gets a button of a screen by its number (`x1`). The number is at `[button + 0x44]`. |
| `0x710215b888` | Was button `x1` of screen `x0` pressed? Used by the Mii editor. |
| `0x71007c5b74` | Finds a screen. `x0` is the value at `0x710528e108`, `x1` the murmur3 hash of its name. |
| `0x7101ce793c` | Fills a list of goods (a shop, a wardrobe, the pantry). `x0` is the list. |
| `0x710052f540` | Tells what kind of building `x0` is: the murmur3 hash of its kind, or of the name you gave to `--shop` or `--code`. |
| `0x7101d6d404` | Gives the player money. `x0` comes from `0x710089a510`, `x1` is the amount in cents. |
| `0x7101e69ab0` | Reads a number of a Mii's look: look, part, property. `0x7101e69cf0` writes it. |
| `0x71020118f0` | Starts a minigame invitation. The minigame is the murmur3 hash of its row name, at `[x0 + 104]`. |

Found another one? Please add it to this page.

## Find your own functions

Everything in the table was found in two steps:

1. Open the game's code in a program like [Ghidra](https://ghidra-sre.org). The setup made it from your game: `native-test/build/binaries/1.0.0/main.elf`. Texts and names in the game help you guess what a function does.
2. Check the guess in the running game with `sdk-tools/examples/code-probe` (Windows only).

Pack the probe, install it, tick it and visit a copy of your island. The game's log (**Settings > Logs folder**) says where its `probe.txt` is. Write commands into that file while you play:

```text
hook 0x71020118f0 5 invitation
dump 0x710528e108 64
watch 0x1234567890 4 w
```

| Command | The log shows |
| --- | --- |
| `hook ADDRESS 5 name` | The next 5 calls of a function: its arguments, its answer and who called it |
| `dump ADDRESS 64` | 64 bytes of memory |
| `text ADDRESS` | The text at an address |
| `watch ADDRESS 4 w` | Which functions write these 4 bytes. Without `w`, reads count too |
| `unwatch` | Stops watching |
| `write ADDRESS 01 02` | Changes bytes in memory |

The probe can crash the game, so never use it on an island you want to keep.
