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

## Example

`sdk-tools/examples/genders-and-pronouns` adds buttons to the game's own screens, remembers what was chosen and changes the words in sentences. See [Menus](menus.md).

## Known functions

| Address | What it does |
| --- | --- |
| `0x71005ef6e4` | Gets a message by its label. |
| `0x71006f4f00` | Tells which pronouns a Mii has: 0 he, 1 she, 2 they. `x0` is the Mii. |
| `0x7101e77480` | Gets the word for a pronoun. `x0` points to the choice, `x1` to the case. |
| `0x710231595c` | Finds a piece of a menu. `x0` is the layout, `x1` its path, like `L_ListGender_00/L_BtnMale_00`. |
| `0x7100833184` | Gets a button of a screen by its number (`x1`). The number is at `[button + 0x44]`. |
| `0x710215b888` | Was button `x1` of screen `x0` pressed? Used by the Mii editor. |
| `0x71020118f0` | Starts a minigame invitation. The minigame is the murmur3 hash of its row name, at `[x0 + 104]`. |

Found another one? Please add it to this page.
