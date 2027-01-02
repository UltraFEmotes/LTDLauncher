# What's new

## LTDLauncher 0.3.4

**New**

* **The marketplace is open.** Find mods under **Mods > Marketplace** and install them with one click. Made one yourself? Upload it there. See [Marketplace](launcher/marketplace.md).
* **If an NVIDIA card cannot run the game with Vulkan,** the launcher now switches to OpenGL by itself.

**Changed**

* **The renderer fixes are always on.** There is no switch for them any more. They step aside when you choose OpenGL.

**Update:** close the launcher. Unpack the download over your LTDLauncher folder. Your game, islands and mods stay, and nothing has to be built again. On Linux, run `linux/install.sh` again, and on macOS `mac/install.sh`, with the same files as before.

## LTDSDK 0.4.2

* **Own moves:** `move build` gives your animations a name that AI trees can play, and can take animations out of the game's scenes.
* **AI trees:** the `.json` files can add branches to a tree and choose where it starts.
* **Faster:** mods with new animations build several times faster.

## LTDSDK 0.4.1

**New**

* **Cutouts for clothes.** Choose which parts of the body a piece of clothing hides, so the body no longer pokes through your own models. Use any of the game's 18 cutouts. See [Clothing](guides/clothing.md#when-the-body-pokes-through).

**Fixed**

* **New animations kept parts of an old pose.** An animation you made now sets every bone.
* **Code mods that used `fabsf` did not load on Windows.**

**For mod makers:** clothes with a cutout work for everybody with LTDLauncher 0.3.3. The two fixes only help on your own PC for now. Players get them with the next launcher, because it builds mods on their PC.

## LTDLauncher 0.3.3

**New**

* **Settings for mods.** A mod can bring its own settings now. Click the gear on its card. Mod makers: see [Mod settings](guides/mod-settings.md).
* **Nicer mod cards,** with an icon, the author and a description.
* **Four tabs instead of seven:** Play, Mods, Island (Miis and Saves) and Settings (General, Controls and Versions).
* **Settings show one section at a time,** so there is less to scroll.
* **A safety net for Macs with little memory.** When the game is about to run out, it frees what it can. If that is not enough, it saves your island and tells you to start it again.

**Fixed**

* **The game no longer needs more and more memory the longer you play.** It kept a small note about every temporary picture it ever made, about 24 MB a minute on a busy island.
* **The rare crash on the title screen.** Three parts of the game used the same font at the same time.
* **Linux and macOS: the launcher on slow computers.** A mod you ticked sometimes did not show as enabled, and the round letters never appeared.

**Not tried yet:** a real Intel Mac, and real Switch and Switch 2 controllers. Tell us how it goes. A player with a Steam Deck told us that LTDLauncher works well there. We do not have one ourselves.

**Update:** close the launcher. Unpack the download over your LTDLauncher folder. Your game, islands and mods stay. On Linux, run `linux/install.sh` again, and on macOS `mac/install.sh`, with the same files as before. Only the changed parts are built, which takes a few minutes.

## LTDSDK 0.4.0

**New**

* **Make mods in Python.** Write one file, press Run, and the mod is made and installed. The commands stay. See [Make mods in Python](guides/library.md).
* **Ask the player something.** Mods can open the game's own typing screen, keep the answer and use it in any text. See [Code mods](guides/code.md#ask-the-player-and-keep-the-answer).
* **When something happens.** A mod can react to a new day, a birthday, a wedding, a new level, somebody waking up or moving in, and more. See [Code mods](guides/code.md#when-something-happens).
* **Your own menu pages.** Tabs, switches, drop-downs, text boxes and buttons, in the game's own look. See [Menu pages](guides/pages.md).
* **Your own dreams.** Choose the place, the Miis, the costumes, the lines, the camera and the prize. See [Dreams](guides/dreams.md).
* **Four more accents:** Japanese, Korean, Chinese and Taiwanese. That makes 13. See [Goods, quirks and accents](guides/goods-and-quirks.md#accents).
* **Settings for your mod,** shown in the launcher. See [Mod settings](guides/mod-settings.md).

## LTDLauncher 0.3.2

The macOS version is here, and the launcher works with a controller.

**New**

* **macOS,** for Apple chips and Intel processors. See [macOS](getting-started/macos.md).
* **Use the launcher with a controller.** Move with the stick, press A, and press + to visit your island. See [Controls](launcher/controls.md#use-the-launcher-with-a-controller).
* **Shortcuts to your islands.** An icon that opens one island right away, without the launcher's window. See [Saves](launcher/saves.md#a-shortcut-to-an-island).
* **Drop a mod's .zip on the launcher.** You no longer have to unpack the download first.
* **Mods with a lot of music are much smaller.** The launcher can unpack packed songs now. Mod makers: see [Sounds](guides/sounds.md#smaller-music).

**Fixed**

* **A very long first start on PCs with 8 GB of memory.** The setup skipped getting the shaders ready when memory was short, so the game had to make them while you waited.
* **Crackling sound.** When the game fell behind for a moment, the sound could start to crackle and keep doing it. Now it fades out for that moment and goes on.
* Mods with code should no longer crash the game on Steam Deck the way the first Christmas mod did.

**Not tried yet:** a real Intel Mac, a real Steam Deck, and walking through the launcher with a real controller (we used a pretend one). Tell us how it goes.

**Update:** close the launcher. Unpack the download over your LTDLauncher folder. Your game, islands and mods stay. On Linux, run `linux/install.sh` again with the same files as before. Only the changed parts are built, which takes a few minutes.

LTDSDK 0.3.2 is part of it. New is `sound pack`, everything else stays the same.

## LTDLauncher 0.3.1

A speed update for Windows and Linux, made for slower PCs.

**Faster**

* **The island runs smoother.** Our test PC has a small graphics chip built into the processor (Ryzen 5 3550H with Vega 8). On Windows, its island went from about 10 to about 16 frames per second. How much you get depends on your PC.
* **Faster loading on Windows.** On the same PC the island is there after about 75 seconds instead of 120.

**Fixed**

* **Names show when you point at a place,** from any distance, just like on the Switch. Press A to go inside.
* The game could freeze or show black pictures when many new things came on screen at once.
* On Linux, typing names with the keyboard should work again. We could not try this one yet, so tell us if it does not.
* Some mods with code could crash the game. The mods do not have to change.

**Update:** close the launcher. Unpack the download over your LTDLauncher folder. Your game, islands and mods stay. On Linux, run `linux/install.sh` again with the same files as before. Only the changed parts are built, which takes a few minutes.

LTDSDK stays at 0.3.0.

## LTDLauncher 0.3.0

An update for the launcher, on Windows and Linux.

**New**

* **Controls page.** Connect a controller, click a button, press the one you want. Keys too. See [Controls](launcher/controls.md).
* **Switch 2 controllers over Bluetooth** on Windows: Pro Controller 2 and Joy-Con 2. This is new, so tell us how yours does.
* **Go inside from anywhere.** Point at a house or a shop and press A, from any distance. You no longer have to zoom in all the way in front of it.
* **FPS in the game,** in a corner of the picture. Or in the window's title, or not at all: **Settings > Show FPS**.
* **Fast-forward that stays on.** Press Tab once, and again to stop: **Settings > Fast-forward button**.
* **Discord status.** Friends see that you are on your island. You can hide the island's name, or switch it off.
* **A new icon,** and the game's window has the launcher's name.

**Update:** close the launcher. Unpack the download over your LTDLauncher folder. Your game, islands and mods stay. On Linux, run `linux/install.sh` again with the same files as before. Only the changed parts are built.

## LTDSDK 0.3.0

An update for the modding kit. It comes with LTDLauncher 0.3.0, and also works with 0.2.0.

**New**

* **Goods that Miis really use.** Level-up gifts of your own, with your item, your lines, and the little scenes when another Mii is there. See [Goods, quirks and accents](guides/goods-and-quirks.md).
* **Little quirks.** Put a walk, a pose, a greeting and more into one quirk. Miis can also say your lines while they walk.
* **Accents.** British, French, Italian, German, Spanish, Dutch and three more. Any Mii can have one, and you can switch it off again.
* **Walls and doors that fit.** A building with a new shape gets walls, a door and paths of its own. See [Places and objects](guides/places.md#walls-and-a-door-that-fit).
* **Your own font,** for everything the game writes or just for talking. See [Text and dialogue](guides/text.md#your-own-font).
* **New foods.** See [Food](guides/food.md).
* **Clothes with see-through parts.** Paint the holes into the picture. See [Clothing](guides/clothing.md#see-through-parts).
* **Tails and ears that swing,** and **flat signs** above the head. See [Clothing](guides/clothing.md).
* **Buttons with their own words** with `layout clone --text`.
* **`pack` remembers your commands.** You no longer write `recipe.json` by hand. See [Recipes](packaging/recipes.md).
* **Two new examples:** `own-accessories` with a fox tail and a sign, and `own-gifts` with a cat guitar, quirks and an accent.

**Fixed**

* Changed hair stopped swinging.
* The voice sliders of `mii edit` go up to 50, as in the game. Higher numbers made squeaky voices.
* Code mods that keep a value for each thread (`__thread`) could crash when two code mods were used together.

**Not in this version:** own tabs in the Mii editor, more than 70 Miis, and drawing in the sand for Judgment Bay. They are still planned.

**macOS** comes in a later version.

**Update:** it is part of the LTDLauncher 0.3.0 download. To update only the kit, close the launcher and copy the folder `sdk-tools` from the download over the one in your LTDLauncher folder.

{% hint style="info" %}
A mod that uses something new needs LTDSDK 0.3.0 on the player's PC too. `pack` adds this to the mod's description, so players see it before they install.
{% endhint %}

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
