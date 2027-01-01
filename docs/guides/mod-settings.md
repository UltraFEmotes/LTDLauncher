# Mod settings

Let players change your mod without editing files. Your mod gets a gear on its card in the launcher, and the gear opens a window with your settings.

This is for mods with code: your code reads the choices. Players need LTDLauncher 0.3.3 or newer. On an older launcher your mod uses the defaults you write in the code.

## 1. List the settings

Put a `settings.json` next to your `mod.json`:

```json
{
  "settings": [
    {"id": "weather", "type": "multi", "name": "Weather", "options": ["Rain", "Snow"], "default": ["Snow"]},
    {"id": "amount", "type": "slider", "name": "How much", "min": 1, "max": 10, "default": 5},
    {"id": "sound", "type": "toggle", "name": "Weather sounds", "default": true}
  ]
}
```

| Type | What the player sees | Its own fields |
| --- | --- | --- |
| `toggle` | On or off | `default`: `true` or `false` |
| `choice` | A list, one answer | `options`, `default`: one of them |
| `multi` | Checkboxes, any number | `options`, `default`: a list of them |
| `slider` | A slider with whole numbers | `min`, `max`, `step`, `default` |
| `text` | A text box | `max`: the longest text (up to 200), `default` |
| `color` | A colour | `default`: `"#8FB8D8"` |

Every setting needs an `id` (letters, digits and `_`) and a `type`. `name` is what the player reads, `hint` is a small line below it. A mod can have up to 40 settings.

`code build` and `pack` tell you what is wrong if something does not fit.

## 2. Read them in your code

```c
#include "ltdmod.h"

LTD_EXPORT int tomo_mod_init(const LtdApi *api) {
    int snow = ltd_setting_has(api, "weather", "Snow", 1);
    int amount = ltd_setting_int(api, "amount", 5);
    int sound = ltd_setting_on(api, "sound", 1);
    api->log("[MyMod] snow %d, amount %d, sound %d", snow, amount, sound);
    return 1;
}
```

| Type | Read it with |
| --- | --- |
| `toggle` | `ltd_setting_on(api, "id", 1)` |
| `choice`, `text` | `ltd_setting(api, "id", "Default")` |
| `multi` | `ltd_setting_has(api, "id", "Option", 0)`, once for each option |
| `slider` | `ltd_setting_int(api, "id", 5)` |
| `color` | `ltd_setting_color(api, "id", 0x8FB8D8)`, as `0xRRGGBB` |

The last value is the answer when there is no choice to read. Keep it the same as the default in `settings.json`.

## Good to know

* The choices count for all islands, from the next visit.
* They stay when the player updates your mod. If you rename an `id` or an option, that setting goes back to its default.
* `pack` puts `settings.json` into your `.ltdlmod` by itself.
* The example `questions-and-events` in `sdk-tools/examples` has four settings.