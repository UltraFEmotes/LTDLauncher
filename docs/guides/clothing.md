# Clothing

A new piece of clothing starts as a copy of one from the game. It is added next to the game's own clothes and replaces nothing.

```powershell
ltdkit cloth list --match "*cat*"
ltdkit cloth clone "Cat cap" --as ClothHeadwearMyCap --title "My cap" --mod .\mod-kit\MyClothes
```

* The first name is the English name or the key that `cloth list` shows.
* `--as` is the key of your piece. Start it like the original's key, and add something of your own.
* `--price` sets the price, `--colors` how many colours it has, and `--give` how many of each colour the player gets.

## Paint it

`cloth clone` prints the name of the new pictures.

```powershell
ltdkit tex export "Tex/*<name it printed>*" --mod .\mod-kit\MyClothes --out .\my-look
ltdkit tex build .\my-look --mod .\mod-kit\MyClothes
```

Do the same with `Icon/<your key>*` for the small pictures in the wardrobe. See [Textures](textures.md).

## Wear it

The launcher puts the new clothes in the wardrobe before a visit with the mod, on an island that already has a save.

Without the mod, a Mii that wears the piece shows up without it. The launcher asks before such a visit.

## Limits

* There is room for 122 added pieces. Two mods that use the same place cannot be used together: give one of them another `--index` (1078 to 1199).