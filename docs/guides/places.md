# Places and objects

A new building or object starts as a copy of one from the game.

```powershell
ltdkit place list --match "*Fountain*"
ltdkit place clone ObjDrinkingFountain --as ObjMyFountain --price 500 --label MyFountain_Name --mod .\mod-kit\MyPlace
```

* `Obj...` are objects from the shop. `Facility...` are places and shops.
* Add the name as a new label: `ReplaceMsg/MapObjectObj_Name.msbt` for objects, `ReplaceMsg/MapObjectFacility_Name.msbt` for places.

## Give it its own look

Until you do this, painting the copy also paints the original.

```powershell
ltdkit place look ObjMyFountain --mod .\mod-kit\MyPlace
ltdkit tex export "Tex/*<name it printed>*" --mod .\mod-kit\MyPlace --out .\my-look
ltdkit tex build .\my-look --mod .\mod-kit\MyPlace
```

## Walls and a door that fit

A copy keeps the walls, the door and the paths of the original. After you changed its shape, make new ones:

```powershell
ltdkit place walls FacilityMyCafe --fit --door -2 3.5 --mod .\mod-kit\MyPlace
```

* `--fit` makes the walls from your model.
* `--door X Z` is where Miis go in: left or right of the middle, and how far to the front.
* `--box` gives the walls by hand, as two opposite corners. It can be repeated.
* `--show` shows what the place has now.

## Unlock it

The build menu shows only unlocked things. Put this in `mod.json`, and the launcher unlocks it before the visit:

```json
"unlocks": [{"key": "ObjMyFountain", "like": "ObjDrinkingFountain"}]
```

## Playing without the mod

The game loads fine without your mod, but it **removes your buildings and objects for good** as soon as it saves. The launcher warns before such a visit and backs the save up first, so it can be restored under **Saves**.

## A shop with its own stock

A plain copy of a shop sells what the original sells. With `--shop` it becomes a shop of its own:

```powershell
ltdkit place clone FacilitySupermarket --as FacilityMyCafe --shop MyCafe --price 500 --label MyCafe_Name --mod .\mod-kit\MyPlace
```

The stock comes from a small code mod that is already written: `sdk-tools/examples/own-buildings`. Copy the folder, and list the goods in `settings.txt` under the name you gave to `--shop`:

```text
shop: MyCafe = ApplePie, AppleJuice, Bacon
```

`ltdkit food list` shows the names. The first four are also the Daily Specials. Your goods are for sale even if the island has not discovered them yet.

## A building that does something

With `--code`, entering the building runs your own code instead: a court, a quiz, a lottery, whatever you write.

```powershell
ltdkit place clone FacilityPhotoStudio --as FacilityMyCourt --code MyCourt --price 500 --label MyCourt_Name --mod .\mod-kit\MyPlace
```

`ltdscene.h` has the game's own windows, questions, lists and money ready for you: see [Code mods](code.md#windows-questions-and-money). The example `own-buildings` has a small court, Judgment Bay, where two Miis have a quarrel and the player is the judge.

`--bare` leaves out the smaller things that belong to the original, such as the tables of the restaurant.

## Something that moves

Add an animation in Blender and let the building play it: see [3D models](models.md#add-bones-objects-and-animations).
