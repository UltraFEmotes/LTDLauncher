# Food

A new food starts as a copy of one from the game. It is added next to the game's foods and replaces nothing.

```powershell
ltdkit food list
ltdkit food clone "Apple pie" --as MoonPie --title "Moon pie" --about "Out of this world." `
  --price 650 --taste Sweet --mod .\mod-kit\MyFood
```

* `--price` is in cents: `650` is $6.50.
* `--taste` and `--kind` say what it is, for the Miis' likes and dislikes. More than one of each is fine.
* `--plural` is the name when there are several.

`food clone` prints the name of its picture. Paint it like any other [texture](textures.md).

To sell it, put it in a [shop with its own stock](places.md#a-shop-with-its-own-stock).

Several mods can add foods: they are numbered through when a visit starts.
