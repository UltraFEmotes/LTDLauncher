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
| `own-page` | A menu page of its own, opened with L and R. See [Menu pages](pages.md). |
| `questions-and-events` | Asking the player, keeping the answer, and reacting to birthdays and weddings. See [below](#when-something-happens). |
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
| `ltd_type(text, size, title, examples, count)` | The game's full screen for typing. See [below](#ask-the-player-and-keep-the-answer). |
| `ltd_money(cents)` | Gives or takes money. `ltd_money(0)` only looks. |
| `ltd_miis(list, most)` | The residents and their names. |
| `ltd_wait(ms)` | Waits. The game goes on. |
| `ltd_on_game(function, data)` | Runs a function of yours on the game's thread. A scene must not call the game itself. |
| `ltd_every_frame(function)` | Calls a function of yours once per frame. |
| `ltd_screen_shown(c, name)` | Is this screen of the game open? |

To run a scene when the player enters a building, see [Places and objects](places.md#a-building-that-does-something).

## Ask the player, and keep the answer

`ltd_type` opens the full screen you know from naming your island, with your own title and your own examples. The player picks one or types something.

```c
static void ask(void *unused) {
    static const char *const words[] = {"he", "she", "they", "xe"};
    LtdMii mii[70];
    char word[64] = "";
    if (!ltd_miis(mii, 70)) return;
    if (!ltd_type(word, sizeof word, "What is their pronoun?", words, 4)) return;   /* went back */
    ltd_remember(mii[0].id, "pronoun", word);
    ltd_say("%s: %s", mii[0].name, ltd_remembered(mii[0].id, "pronoun", "they"));
}
```

* `text` is what stands there at the start, and it gets the answer. `ltd_type` returns 0 if the player went back.
* Up to 40 examples. The player can type up to 32 letters.

| Function | Does |
| --- | --- |
| `ltd_remember(who, name, answer)` | Keeps an answer. `who` is the `id` of a Mii, or `0` for the whole island. An empty answer forgets it. |
| `ltd_remembered(who, name, otherwise)` | The answer, or `otherwise` if there is none yet. |

The answers are kept in the island's own folder, so every island has its own and backups have them too. A mod can keep 600.

**Use an answer in any text of the game.** Write `[[name]]` in a text, or `[[name|something else]]` for when there is no answer yet:

```text
Welcome to [[town|our island]]!
```

This works in `ltd_say` and in every text you change with [Text](text.md). It uses the answers kept for the whole island (`who` is `0`), and your mod needs `ltd_scene_init`.

## When something happens

`ltdevents.h` runs a function of yours when something happens on the island.

```c
#include "ltdevents.h"

static void wedding(const LtdEvent *e) {
    ltd_say("%s and %s are married!", e->mii.name, e->other.name);
}

LTD_EXPORT int tomo_mod_init(const LtdApi *api) {
    return ltd_events_init(api) && ltd_on(LTD_MARRY, wedding);
}
```

| Event | When |
| --- | --- |
| `LTD_NEW_DAY` | The first visit of a day, and midnight while playing. |
| `LTD_MOVES_IN`, `LTD_MOVES_OUT` | A Mii comes or goes. |
| `LTD_WAKES_UP`, `LTD_FALLS_ASLEEP` | Seen from the island: a Mii woken by the player that goes straight back to bed does not count. |
| `LTD_LEVEL_UP` | `e->number` is the new level. |
| `LTD_BIRTHDAY` | Once a year for each Mii. |
| `LTD_BECOME_FRIENDS`, `LTD_FALL_IN_LOVE`, `LTD_MARRY` | `e->mii` and `e->other` are the two. |
| `LTD_STOP_BEING_FRIENDS`, `LTD_BREAK_UP`, `LTD_DIVORCE` | The same. |

* Your function is a scene, so it can open windows, ask and wait. It starts when the player is on the island and no window is open.
* If it opens no window, the player does not notice it. That is fine for only keeping something.

In a scene you can also ask about a Mii: `ltd_level(&mii)`, `ltd_asleep(&mii)`, `ltd_birthday(&mii)` (1224 is December 24, 0 is none) and `ltd_relation(&one, &other)` (`LTD_FRIENDS`, `LTD_LOVERS`, `LTD_MARRIED`, ... see the header).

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
| `0x7100987d74` | Changes a relationship. `x1` and `x2` point to two resident numbers, `w3` is what they are now (3 friends, 5 a couple, 7 married). |
| `0x7100051a5c` | Tells what two Miis are to each other. |
| `0x7100356fd4` | Is this Mii asleep? |
| `0x710231595c` | Finds a piece of a menu. `x0` is the layout, `x1` its path, like `L_ListGender_00/L_BtnMale_00`. |
| `0x7100833184` | Gets a button of a screen by its number (`x1`). The number is at `[button + 0x44]`. |
| `0x710215d584` | Was the back button in the corner pressed? |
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

Pack the probe, install it, tick it and visit a copy of your island. The game's log (**Settings > Launcher > Logs folder**) says where its `probe.txt` is. Write commands into that file while you play:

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
