# Textures

```powershell
ltdkit tex find Palm
ltdkit tex info "Tex/TreePalm_Leaf_Alb*"
ltdkit tex export "Tex/TreePalm_Leaf_Alb*" --out .\my-tex
ltdkit tex build .\my-tex --mod .\mod-kit\MyMod --name "My Mod"
```

1. Export, and paint over the PNG files. **Keep the same size.**
2. Delete the PNGs you did not change.
3. Build.

`_Alb` files are the colours. 3D textures are in `Tex/`, icons in `Icon/`, and menu pictures inside `Layout/*.blarc.zs`.

{% hint style="info" %}
Large ASTC textures are slow to build: about two minutes for 1024x1024. The format never changes, because the game shows nothing when it does.
{% endhint %}
