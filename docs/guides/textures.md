# Textures

```powershell
ltdkit tex find Palm
ltdkit tex info "Tex/TreePalm_Leaf_Alb*"
ltdkit tex export "Tex/TreePalm_Leaf_Alb*" --out .\my-tex
ltdkit tex build .\my-tex --mod .\mod-kit\MyMod --name "My Mod"
```

1. Export, and paint over the PNG files.
2. Delete the PNGs you did not change.
3. Build.

`_Alb` files are the colours. 3D textures are in `Tex/`, icons in `Icon/`, and menu pictures inside `Layout/*.blarc.zs`.

## Another size

A copy (from `part clone`, `cloth clone` or `place look`) takes the size of your PNG. For the game's own textures, say that you mean it:

```powershell
ltdkit tex build .\my-tex --mod .\mod-kit\MyMod --resize
```

Each side must be 4, 8, 16 and so on, up to 4096 pixels. Bigger pictures are sharper and need more memory.

## Another format

`--format ASTC_4x4` keeps small letters and thin lines sharp, where the game's `ASTC_6x6` or `ASTC_8x8` makes them muddy. `BC3` and `RGBA8` work too. Reliefs (`_Nrm`) and other pictures that are not colours keep the format they have.

{% hint style="info" %}
Large ASTC textures are slow to build: about two minutes for 1024x1024.
{% endhint %}
