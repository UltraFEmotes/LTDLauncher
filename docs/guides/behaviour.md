# Mii behaviour

Give an object its own actions and lines. For what Miis get as gifts, see [Goods, quirks and accents](goods-and-quirks.md).

```powershell
ltdkit ai show DrinkFountain
ltdkit ai clone DrinkFountain --as MyDrink --for ObjMyFountain `
  --say DrinkFoutainAfterLast=MyDrinkAfterLast --mod .\mod-kit\MyPlace
```

* `ai show` lists the objects, animations, lines and settings of a behaviour.
* `--say OLD=NEW` uses your own line. `--anim OLD=NEW` uses another animation. `--param NAME=VALUE` changes a setting.
* The original object keeps its own behaviour and lines.

Write the lines as new labels in `ProgramMsg/Ai/Ain.msbt`: `MyDrinkAfterLast`, then `MyDrinkAfterLast_V000`, `_V001` for variants. The game picks one, and speaks it with its own voices.
