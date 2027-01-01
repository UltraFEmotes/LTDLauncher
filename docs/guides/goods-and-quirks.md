# Goods, quirks and accents

What a Mii gets when it levels up. Everything here is added next to the game's own things and replaces nothing.

## Goods that Miis use

A new good starts as a copy of one from the game. Miis do with it whatever they do with the original: they play the guitar, paint on the easel, type on the laptop. So start from the good that comes closest to your idea.

```powershell
ltdkit goods list
ltdkit goods clone Guitar --as CatGuitar --mod .\mod-kit\MyGoods `
  --title "cat guitar" --about "A guitar that purrs." `
  --say "Meow, meow, meow..." "One more song!"
```

* `goods list` shows every good, and how many things Miis do with it.
* `--say` is what they say to themselves while they use it. Write one or more lines.
* `--anim OLD=NEW` lets them move differently.

### Your own item in their hands

Copy the item, give it its own look, and tell the good to use it:

```powershell
ltdkit place clone ItemGuitar --as ItemCatGuitar --mod .\mod-kit\MyGoods
ltdkit place look ItemCatGuitar --mod .\mod-kit\MyGoods
ltdkit goods clone Guitar --as CatGuitar --item ItemGuitar=ItemCatGuitar --mod .\mod-kit\MyGoods
```

Paint it like a [place](places.md#give-it-its-own-look), or give it [another shape](models.md). Paint `Icon/ItemCatGuitar.bntx.zs` for the gift menu.

### When somebody else is there

Bring another Mii to one that uses a good, and sometimes a little scene starts. Your good gets these scenes too, with your item. The short films keep the original item. `--scenes` copies those as well.

## Little quirks

```powershell
ltdkit quirk list
ltdkit quirk clone WalkFloat --as Superhero --mod .\mod-kit\MyQuirks `
  --title "moves like a superhero" --about "Floats around and stands proudly." `
  --stand StandProudly --greet GreetingMacho
```

A quirk of the game does one thing. Yours can do several at once: `--walk`, `--stand`, `--eat`, `--greet`, `--angry`, `--face`, `--stomach`, `--voice` and `--other` each take that part from another quirk.

The quirk you copy decides which tab yours is in. A Mii can have many quirks, but only one from each tab switched on. That is the game's own rule.

### Say something while walking

```powershell
ltdkit quirk clone WalkRhythm --as Chatterbox --mod .\mod-kit\MyQuirks `
  --say "What a lovely day!" "{Catchphrase}! {Catchphrase}!" --every 3 7
```

* `--every` is the least and the most seconds between two lines.
* `{catchphrase}`, `{happy}`, `{sad}`, `{angry}`, `{greeting}` and `{shout}` become the Mii's own expressions. With a capital letter, they start with one.

## Accents

```powershell
ltdkit quirk clone VoiceLoud --as BritishAccent --mod .\mod-kit\MyQuirks `
  --title "has a British accent" --accent british
```

`american`, `british`, `french`, `canadian-french`, `german`, `italian`, `spanish`, `latin-american`, `dutch`, `japanese`, `korean`, `chinese`, `taiwanese`.

The game has a voice for each of these countries. With an accent, that voice reads the Mii's lines by the rules of its own language. Switch the quirk off and the Mii speaks as before.

This makes a small code mod in your folder. If you already have one, `ltdkit` shows the two lines to add.

To choose accents in your own code, use `ltdvoice.h`:

```c
#include "ltdvoice.h"

static int accent(uint64_t mii) {
    if (ltd_has_quirk(mii, "BritishAccent")) return LTD_BRITISH;
    return LTD_OWN_VOICE;
}
LTD_EXPORT int tomo_mod_init(const LtdApi *api) {
    ltd_voice_init(api, accent);
    return 1;
}
```

## Good to know

* The example `own-gifts` has a good, two quirks and an accent.
* New goods and quirks are among the level-up gifts from the start, on old islands too.
* Without the mod the island loads fine. The good or quirk is just not there.
* The save has room for 72 more goods, all mods together.
