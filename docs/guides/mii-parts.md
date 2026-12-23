# Mii parts

New eyes, mouths, hair, noses, heads, glasses and more. A new part starts as a copy of one from the game. It is added at the end of the list in the game's Mii editor and replaces nothing.

```powershell
ltdkit part list
ltdkit part list --type Eye
ltdkit part clone Eye009 --as EyeHeart --mod .\mod-kit\MyParts
```

`part clone` prints the names of the new pictures and the commands to change them. Every part also has an icon for the Mii editor. It starts as the icon of the part you copied, so change it too: with the old icon your part looks like it replaced the original.

## Flat parts

Eyes, eyebrows, eyelashes, eyelids, mouths, moustaches, stubble, wrinkles and makeup are pictures. Export them, paint them at the same size and build them again: see [Textures](textures.md).

The colours of these pictures are not real colours. They say what goes where:

| Colour | Eyes | Mouths |
| --- | --- | --- |
| Red | The line of the lashes | Lower lip |
| Green | White of the eye | Upper lip |
| Blue | Takes the Mii's eye colour | |
| Black | Black | The open mouth |
| See-through | Nothing | Nothing |

Eyebrows and most others are white on black. The Mii's hair or makeup colour goes where it is white.

The picture shows one eye. The game mirrors it for the other one.

## Hair, heads, noses, ears, glasses and beards

These have a 3D model. To change the shape, take the model to Blender: see [3D models](models.md). The name to use is the one `part clone` prints.

* Hair has a second model for wearing a hat (`Hat` in the name), and some hair has mirrored ones too (`Flip`). Change them all.
* A head has a second shape, `Mask`: a sheet just in front of the face, with the eyes and the mouth on it. `model build` moves it along with a new head, so you can leave it alone.

## Without the mod

When the island is saved without the mod, Miis get a normal part in place of yours, for good. The launcher asks before such a visit and backs up the save.

## Limits

* Each type has room for up to 254 parts, hair for more. Two mods that use the same number cannot be used together: give one part another `--index`.
* Ribbons and other extras on back hair, and moles, cannot be copied yet.
