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

Order matters: copy a place before you paint it. A recipe cannot change a save or a folder outside the mod.
