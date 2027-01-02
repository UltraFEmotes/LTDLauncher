# 3D models

Change a model in Blender, or in any other program that opens the files.

Copy the thing first, so your model is added and the game's own stays as it is: [`part clone`](mii-parts.md), [`cloth clone`](clothing.md) or [`place look`](places.md). Each prints the name of its model.

There are two ways:

| You want to | Use |
| --- | --- |
| Change the shape | OBJ files |
| Add bones, objects or animations | A `.glb` file, with `--rig` |

## Change the shape

```powershell
ltdkit model export <name> --mod .\mod-kit\MyMod --out .\my-model
ltdkit model build .\my-model --mod .\mod-kit\MyMod
```

1. Import the OBJ file in Blender with the normal settings.
2. Change it. To add something, join it to the object that is there (**Ctrl+J**).
3. Export over the same file, scale 1, with **UV Coordinates** and **Normals** on. Turn **Materials** off.

Keep the names of the objects and the folders. Delete the files you don't change.

Working on hair? Export a head too (`ltdkit model export MiiHead00 --out .\guide`) and import it as a guide. The two fit together.

## Add bones, objects and animations

```powershell
ltdkit model export <name> --rig --mod .\mod-kit\MyMod --out .\my-model
ltdkit model build .\my-model --mod .\mod-kit\MyMod
```

1. In Blender, set **Output > Frame Rate** to **30** first.
2. Import the `.glb` file (**File > Import > glTF 2.0**).
3. Change it:
   * A new object needs one of the model's own materials.
   * A new bone needs a parent. Give your object a vertex group with the bone's name, so the bone moves it.
   * Animate the bones, not the objects. An animation with a new name is added, one with an old name is changed.
4. Export over the same file as **glTF Binary**.

`model build` says what it found: new bones, new shapes, new animations. An animation starts again at its end. For one that plays once, add `--once <name>`.

A building does not know your animation yet. This makes it play all the time:

```powershell
ltdkit place play FacilityMyShop --animation Turn --mod .\mod-kit\MyMod
```

Without `--animation` it plays the one called `Auto`.

{% hint style="info" %}
`sdk-tools/examples/own-buildings` has a café with a coffee cup on its roof that turns: new objects, two new bones and a new animation.
{% endhint %}

## How Miis move

Every walk, wave and dance of the Miis can be changed too. These animations have files of their own, for example `AnimationProduct` with 2150 of them.

```powershell
ltdkit model list --match "Animation*" --rig --animation "*Dance*"
ltdkit model export AnimationProduct --rig --animation "Walk*" --out .\my-moves
ltdkit model build .\my-moves --mod .\mod-kit\MyMod
```

* You get one `.glb` file for each animation, with a simple Mii to look at. Only the movement is read back.
* Some names end in `H0W0`, `H0W127`, `H127W0` and `H127W127`: the same movement for short, tall, thin and wide Miis. Change all four.
* The change is the same for every Mii. For a file with a new name, a new animation is added, and something has to ask for it, for example an [AI tree](behaviour.md).
* You cannot add bones to a Mii.

### A move with a name of its own

AI trees ask for moves by the names in a list of the game. Put yours in that list with a file in a folder `moves`:

```json
{
  "take": {"AnimationDemoDM104071": ["SwimBreaststroke*"]},
  "moves": {"MyMod_Wave": "MyModWave", "MyMod_Swim": "SwimBreaststrokeLpH0W0"}
}
```

```powershell
ltdkit move build .\moves --mod .\mod-kit\MyMod
```

* `moves`: the name for the trees, and the animation it plays. Build your own animations first (`model build`).
* `take` is only needed for animations of the game's scenes: everyday moves can only play what is in `AnimationProduct`. They are copied on the player's PC, from the player's own game.

## Good to know

* The pictures stay where the UV map puts them. A new piece needs a UV map too: put it on a spot with the colour you want.
* The new shape is used near and far, so keep it light. The game's hair has 500 to 3500 triangles.
* Changed hair keeps swinging. New points move with the nearest old ones.
* To start over, delete the model's file from your mod.
* A few shapes cannot be replaced. `model list` marks them.
* A `.ltdlmod` holds only what you changed. Share shapes and movements you made yourself.
