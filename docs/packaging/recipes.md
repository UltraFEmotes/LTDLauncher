# Recipes

`recipe.json` lists the steps that build a mod, in order. Without one, `pack` makes it from the folders it finds.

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

Order matters: copy a place, a piece of clothing or a Mii part before you paint or reshape it. A recipe cannot change a save or a folder outside the mod.
