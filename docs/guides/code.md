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

## Known functions

| Address | What it does |
| --- | --- |
| `0x71005ef6e4` | Gets a message by its label. |
| `0x71020118f0` | Starts a minigame invitation. The minigame is the murmur3 hash of its row name, at `[x0 + 104]`. |

Found another one? Please add it to this page.
