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

## Unlock it

The build menu shows only unlocked things. Put this in `mod.json`, and the launcher unlocks it before the visit:

```json
"unlocks": [{"key": "ObjMyFountain", "like": "ObjDrinkingFountain"}]
```

## Playing without the mod

The game loads fine without your mod, but it **removes your buildings and objects for good** as soon as it saves. The launcher warns before such a visit and backs the save up first, so it can be restored under **Saves**.

## Limits

A copied shop opens the same shop as the original, with the same stock. A shop with its own stock or screen is not possible yet.
