# Menu pages

Your mod can have a menu page of its own in the game, with tabs, switches, drop-downs, text boxes and buttons. It looks like the game's own menus and works with a controller.

## In Python

```python
page = mod.page("Weather", keys="L+R")                 # hold L and R on the island to open it
page.tab("Sky")
page.switch("Let it rain", keep="rain", on=True)
page.choice("Season", keep="season", answers=["Spring", "Summer", "Autumn", "Winter"])
page.text("Name of the storm", keep="storm", first="Sunny")
page.tab("Now")
page.button("Weather report", "Show", say="[[storm]] comes in [[season]].")

mod.when("new day", say="It is raining!", only_if={"rain": "on"})
```

What the player picks is kept with the island under the name in `keep`. A switch is kept as `on` or `off`, a drop-down as its answer.

* `[[season]]` puts it into any text, also the game's own. `[[season|Spring]]` says what to show while nothing was picked yet.
* `only_if` lets something happen only when it fits.
* **Confirm** keeps everything, and so does pressing a button. Going back keeps nothing.

Keys: `A B X Y L R ZL ZR PLUS MINUS STICK_L STICK_R`, joined with a `+`. The island uses most of them, so take two together. If two mods use the same keys, their pages open one after the other.

## In C

Add the page to the mod once, in `recipe.json`:

```json
{"steps": [{"do": "page add", "page": "WeatherPage"}, {"do": "code build"}]}
```

Then fill it in your code:

```c
#include "ltdpage.h"

static int rain = 1, season;
static char name[40] = "Sunny";
static const char *const seasons[] = {"Spring", "Summer", "Autumn", "Winter"};

static void weather(void *data) {
    ltd_page("Weather");
    ltd_page_tab("Sky");
    ltd_page_switch("Let it rain", &rain);
    ltd_page_choice("Season", &season, seasons, 4);
    ltd_page_tab("Storm");
    ltd_page_text("Name of the storm", name, sizeof name);
    int start = ltd_page_button("Start a storm", "Start");

    while (ltd_page_show() == start) ltd_say("%s is coming!", name);
}

LTD_EXPORT int tomo_mod_init(const LtdApi *api) {
    return ltd_page_init(api, "WeatherPage") && ltd_on_keys(LTD_KEY_L | LTD_KEY_R, weather, 0);
}
```

| | |
| --- | --- |
| `ltd_page(title)` | starts an empty page |
| `ltd_page_tab(name)` | what follows goes to a new tab. Without it, the page is one list |
| `ltd_page_switch(label, &on)` | 1 or 0 |
| `ltd_page_choice(label, &chosen, answers, count)` | the number of the answer, from 0 |
| `ltd_page_text(label, text, size)` | opens the game's typing screen |
| `ltd_page_button(label, word)` | gives you the button's number |
| `ltd_page_show()` | shows the page and waits. Gives back `LTD_PAGE_OK`, `LTD_PAGE_BACK` or the number of the button. Call it again and the page comes back |
| `ltd_on_keys(keys, scene, data)` | starts a scene when the player holds these keys on the island |

Your variables change while the player uses the page. To keep them after the game is closed, use [`ltd_remember`](code.md#ask-the-player-and-keep-the-answer). The example `own-page` in `sdk-tools/examples` does that.

## How much fits

* 5 tabs with 6 rows each, and 12 answers in a drop-down.
* Long words are drawn narrower. Labels look best with up to 32 letters, tabs with up to 9.
* The name of the page (`WeatherPage`) has to be different from every other mod's. Python takes it from your mod's id.

{% hint style="info" %}
Settings that the player changes before the game starts belong in the launcher: see [Mod settings](mod-settings.md).
{% endhint %}
