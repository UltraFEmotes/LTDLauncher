# Recipes

`recipe.json` lists the steps that build a mod, in order. You rarely have to write it: `pack` makes it from the commands you ran and the folders it finds.

```json
{"steps": [
  {"do": "place clone", "source": "FacilitySupermarket", "as": "FacilityMyShop", "price": 300},
  {"do": "place look", "key": "FacilityMyShop"},
  {"do": "tex build", "dir": "tex"},
  {"do": "text build", "dir": "text/USen", "lang": "USen"},
  {"do": "data build", "dir": "data"},
  {"do": "sound build", "dir": "sound"},
  {"do": "files", "dir": "files"},
  {"do": "code build"}
]}
```

Each step is the `ltdkit` command of the same name, and its other keys are that command's options. `ai clone` works too.

`cloth clone` works the same way: `{"do": "cloth clone", "source": "Cat cap", "as": "ClothHeadwearMyCap", "title": "My cap"}`.

So do Mii parts and models: `{"do": "part clone", "source": "Eye009", "as": "EyeHeart"}` and `{"do": "model build", "dir": "model"}`.

And copies of menu pieces: `{"do": "layout clone", "source": "L_BtnGlobal_02", "layout": "MiiEditor_Global", "as": "L_BtnGlobal_03", "hidden": true}`.

Goods and quirks: `{"do": "goods clone", "source": "Guitar", "as": "CatGuitar", "say": ["Meow!", "One more!"]}` and `{"do": "quirk clone", "source": "VoiceLoud", "as": "BritishAccent", "accent": "british"}`.

Dreams: `{"do": "dream build", "dir": "dreams"}`, after the steps that make their prizes.

Moves: `{"do": "move build", "dir": "moves"}`, after the `model build` that adds their animations.

A menu page that your code fills: `{"do": "page add", "page": "WeatherPage"}`.

Newer steps and options: `{"do": "place play", "key": "FacilityMyShop"}`, `"shop"` and `"code"` for `place clone`, `"resize": true` and `"format": "ASTC_4x4"` for `tex build`, and `"lang": "all"` for `text build`, which puts your text into all 13 languages.

`sdk-tools/examples/own-buildings/recipe.json` uses most of them.

If you write your own `recipe.json`, `pack` tells you which copies it leaves out.

Order matters: copy a place, a piece of clothing or a Mii part before you paint or reshape it. A recipe cannot change a save or a folder outside the mod.
