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

## See-through parts

Make a part of the picture see-through in your paint program. `tex build` cuts the same part out of the clothes, for all their colours.

This works for nearly all clothes. `tex build` tells you when a piece cannot have holes.

{% hint style="info" %}
Clothes that players paint in the game's Palette House cannot have see-through parts. The game fills those spots with plain fabric.
{% endhint %}

## When the body pokes through

Under its clothes, a Mii's body has 12 parts: shoulder, chest, arm, elbow, hand, waist, hip, thigh, knee, leg, foot and sole. Each piece of clothing can hide some of them. This is called its cutout. A copy has the cutout of the original. If the body pokes through your own model, choose another one:

```powershell
ltdkit cloth cutouts
ltdkit cloth clone "flames tee" --as ClothTopsMine --hide jacket --mod .\mod-kit\MyClothes
ltdkit cloth cutout ClothTopsMine --hide chest,arm --mod .\mod-kit\MyClothes
```

* `cloth cutouts` shows all 18 cutouts, what they hide and which clothes use them.
* `--hide` takes a cutout (`jacket`), a list of parts (`chest,arm`) or a piece of clothing that has the right one (`"semi-formal kimono"`).
* The second command sets it while copying, the third one for a piece you already have. In Python it is `hide="chest,arm"`.

Only hide what your model covers. Hidden parts are gone, so a short sleeve with the `jacket` cutout leaves a gap at the elbow.

{% hint style="info" %}
The game only knows its own 18 cutouts. If no cutout hides exactly the parts you list, `ltdkit` shows you the closest ones.
{% endhint %}

## A flat sign above the head

```powershell
ltdkit cloth sign .\my-sign --as ClothHeadwearMySign --title "Hi sign" --mod .\mod-kit\MyClothes
```

The folder holds one PNG. The sign gets its shape and is see-through where the picture is. `--width` and `--up` set its size and height.

## Tails and ears that swing

Copy a piece that swings in the game, such as the cat tail, and give it [your own model](models.md). `cloth clone` tells you which bones swing. Bind your model to them and it swings too. The example `own-accessories` has a fox tail.

## Wear it

The launcher puts the new clothes in the wardrobe before a visit with the mod, on an island that already has a save. To put them on a Mii, talk to the Mii, press the present button (X) and pick the clothes.

Without the mod, a Mii that wears the piece shows up without it. The launcher asks before such a visit.

## Limits

* There is room for 122 added pieces. Two mods that use the same place cannot be used together: give one of them another `--index` (1078 to 1199).