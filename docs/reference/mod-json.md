# mod.json

```json
{
  "id": "MyMod",
  "name": "My Mod",
  "version": "0.1.0",
  "gameVersion": "1.0.0",
  "kind": "romfs",
  "entryPoint": "romfs"
}
```

| Field | Value |
| --- | --- |
| `id` | A name that never changes. Case does not matter. |
| `gameVersion` | `1.0.0` |
| `kind` / `entryPoint` | Files only: `romfs` / `romfs`. Code only: `native` / `plugin.dll`. Both: `mixed` / `plugin.dll`. |
| `author`, `description` | Optional, shown to players. |
| `clothes` | Optional. New clothes for the wardrobe, written by `cloth clone`: see [Clothing](../guides/clothing.md). |
| `parts` | Optional. New Mii parts, written by `part clone`: see [Mii parts](../guides/mii-parts.md). |
| `unlocks` | Optional. New places to unlock: see [Places and objects](../guides/places.md#unlock-it). |
