# 3D models

Change the shape of a model in Blender, or any other program that opens OBJ files.

Copy the thing first, so your model is added and the game's own stays as it is: [`part clone`](mii-parts.md), [`cloth clone`](clothing.md) or [`place look`](places.md). Each prints the name of its model.

```powershell
ltdkit model export <name> --mod .\mod-kit\MyMod --out .\my-model
ltdkit model build .\my-model --mod .\mod-kit\MyMod
```

## In Blender

1. Import the OBJ file with the normal settings.
2. Change it. To add something, join it to the object that is there (**Ctrl+J**).
3. Export over the same file, scale 1, with **UV Coordinates** and **Normals** on. Turn **Materials** off.

Keep the names of the objects and the folders. Delete the files you don't change.

Working on hair? Export a head too (`ltdkit model export MiiHead00 --out .\guide`) and import it as a guide. The two fit together.

## Good to know

* The pictures stay where the UV map puts them. A new piece needs a UV map too: put it on a spot with the colour you want.
* The new shape is used near and far, so keep it light. The game's hair has 500 to 3500 triangles.
* Hair that swings stops swinging when its shape changes.
* A few shapes cannot be replaced. `model list` marks them.
* A `.ltdlmod` holds only the shapes you changed, each one whole. Share shapes you made yourself.
