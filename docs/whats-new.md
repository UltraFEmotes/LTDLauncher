# What's new

## LTDSDK 0.2.1

An update for the modding kit only. It works with LTDLauncher 0.2.0.

**New**

* **Two eye colours, any colour, no limits.** The example mod [Free Mii Parts](guides/mii-parts.md#past-the-limits-free-mii-parts) adds this to the game's own Mii editor.
* **Shops with their own stock.** See [Places and objects](guides/places.md#a-shop-with-its-own-stock).
* **Buildings that do something.** Entering one can run your own scene, with the game's windows, questions, lists and money. See [Code mods](guides/code.md#windows-questions-and-money).
* **3D models with new bones, objects and animations.** See [3D models](guides/models.md#add-bones-objects-and-animations).
* **How Miis move.** Change their walks, waves and dances in Blender. See [3D models](guides/models.md#how-miis-move).
* **Short sound effects.** Clicks, steps and jingles can be replaced like music. See [Sounds](guides/sounds.md).
* **Textures in another size or format.** See [Textures](guides/textures.md#another-size).
* **Text in all languages at once** with `text build --lang all`.
* **A new example, `own-buildings`:** a café with its own stock and a turning coffee cup, and a small court.
* **A tool for finding things in the game's code,** the example `code-probe`. See [Code mods](guides/code.md#find-your-own-functions).
* More C functions for code mods: maths, strings, files, locks and the clock.

**Fixed**

* A repainted building showed its old look from far away.
* A replaced jingle could play forever.
* `pack` put sounds you had not changed into the package. Now it leaves them out.
* `pack` says when your recipe forgets a folder.

**Update:** close the launcher. Copy the folder `sdk-tools` from the download over the one in your LTDLauncher folder.

{% hint style="info" %}
A mod that uses something new needs LTDSDK 0.2.1 on the player's PC too. `pack` adds this to the mod's description, so players see it before they install.
{% endhint %}

## 0.2.0

The first big one: clothes, Mii parts, 3D shapes, menus, genders and pronouns, starter Miis.
