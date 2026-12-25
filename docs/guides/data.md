# Game data

Prices, weather, balancing and most lists are in about 2,000 data files.

```powershell
ltdkit data list --match "Parameter/*"
ltdkit data find NightPrice
ltdkit data export "Game/MarketParam/*" --out .\my-data
ltdkit data build .\my-data --mod .\mod-kit\MyMod --name "My Mod"
```

## Change values

Keep only the keys you change; the rest comes from the game.

* A plain number is a whole number. A number with a point is a decimal.
* Other types name themselves: `{"!u32": 7}`.
* `{"!remove": true}` deletes a key.
* Lists are replaced whole.

The build shows every value it changed and refuses one that does not fit.

## Change, add or remove table rows

Shops, minigames, foods and places are rows of tables. A file ending in `.rows.json` changes only the rows it names:

```json
{
  "table": "RSDB/MinigameParam.Product.100.rstbl.byml.zs",
  "change": {"Work/Minigame/Bowling.game__MinigameParam.gyml": {"MinMiiNum": 2}},
  "add": [{"copy": "Work/Minigame/ThreeShellGame.game__MinigameParam.gyml",
           "set": {"__RowId": "Work/Minigame/MyGame.game__MinigameParam.gyml", "TitleMessageLabel": "MyGame"}}],
  "remove": []
}
```

You can also edit the exported table: `ltdkit pack` turns your edit into a row patch.

## Foods

```powershell
ltdkit food list --match "*cake*"
ltdkit shop specials --profile <profile folder>
ltdkit shop specials --profile <profile folder> --set "carrot cake" cheesecake "Black Forest cake" "fancy cupcake"
```

`shop specials --set` changes today's Daily Specials in a save. It backs the save up first.

To add a food of your own, see [Food](food.md).
