# Make mods in Python

You can write a whole mod as one Python file and press Run. No commands needed. It makes the same mods as the `ltdkit` commands, because it uses them underneath, and you can mix both.

Start a new mod:

```powershell
ltdkit start "My first mod"
```

This makes a folder with `My-first-mod.py` in it:

```python
import sys
sys.path.insert(0, "C:\\LTDLauncher\\sdk-tools")   # where LTDSDK is on this PC
from ltdsdk import Mod

mod = Mod("My first mod", author="You", description="Grabbing is more fun now.")

mod.text("Hold to grab", "Yoink!")
mod.when("marry", say="{mii} and {other} are married!")

mod.install()
```

Open it in your editor (VS Code, PyCharm, IDLE ...) and run it. Then tick the mod in LTDLauncher.

* `mod.install()` makes the mod and puts it into LTDLauncher. `mod.save()` only makes the `.ltdlmod` file, ready to share.
* Any Python 3.9 or newer works. If it lacks something, the file runs again with LTDLauncher's own Python.
* A picture called `icon.png` beside your file becomes the mod's icon.

## Texts

```python
mod.text("Hold to grab", "Yoink!")                    # English
mod.text("halten: Mii greifen", "Her damit!", lang="de")
mod.text("Hold to grab", "Yoink!", lang="all")        # find it in English, change it in every language

for file, label, text in mod.find("good morning"):
    print(file, label, text)
mod.line("LayoutMsg/Common_Footer_00", "Guide_PickUp_LongPressA", "Yoink!")   # one message by its label
```

If the game never says exactly that, you see the texts that come close.

## New things

Each new thing is a copy of one of the game's, with your own name, price and pictures.

```python
mod.food("Pizza", "PizzaRoll", title="pizza roll", price=450, taste=["Salty"], paint="pizza roll")
mod.clothing("ClothHeadwearCoverNightCap", "ClothHeadwearMyCap", title="My cap", price=900, paint="cap")
mod.goods("Guitar", "CatGuitar", title="cat guitar", say=["Meow, meow!"])
mod.quirk("WalkRhythm", "Chatterbox", title="talks while walking", say=["What a lovely day!"], every=(3, 7))
mod.place("ObjDrinkingFountain", "ObjMyFountain", price=2000, paint="fountain")
mod.mii_part("Eye009", "EyeMine", paint="eye")
mod.sign("hi.png", "ClothHeadwearHiSign", title="Hi sign")
```

Dreams are `mod.dream(...)`. See [Dreams](dreams.md).

**`paint` is a folder.** Run your file once: the original's pictures are put into that folder. Paint them, keep their size, and run your file again.

`ltdkit food list`, `ltdkit cloth list` and so on show what you can copy. Anything else the commands can copy works with `mod.step("part clone", "Eye009", "EyeMine")`.

## Pictures, sounds and data

```python
mod.picture("Tex/Something_Alb.bntx.zs/Something_Alb", "mine.png")     # or only the picture's name
mod.sound("BGM_Something", "song.wav")

foods = mod.data("RSDB/FoodParam.Product.100.rstbl.byml.zs")           # lists and dictionaries
foods[0]["BaseScale"] = 2.0                                            # only what differs goes into the mod
```

## A menu page of your own

```python
page = mod.page("Weather", keys="L+R")
page.switch("Let it rain", keep="rain")
page.choice("Season", keep="season", answers=["Spring", "Summer", "Autumn", "Winter"])
```

Tabs, text boxes and buttons: see [Menu pages](pages.md).

## When something happens

```python
mod.when("marry", say="{mii} and {other} are married!\nHere is $50.", money=5000)
mod.when("level up", say="{mii} is level {level} now!")
mod.when("moves in", ask="What is {mii}'s favorite color?", examples=["red", "blue"], keep="color")
mod.when("new day", ask="What is your island's motto?", keep="motto", once=True, say="Remember: [[motto]]!")
```

Amounts of money are in cents, like the prices.

| Part | Does |
| --- | --- |
| `say` | Opens a window. |
| `ask`, `examples`, `keep` | Opens the game's typing screen and keeps the answer under this name, for the Mii or (on a new day) for the island. |
| `once=True` | Only asks while there is no answer. |
| `money` | In cents. Less than 0 takes it away. |

The events: `new day`, `moves in`, `moves out`, `wakes up`, `falls asleep`, `level up`, `birthday`, `become friends`, `fall in love`, `marry`, `stop being friends`, `break up`, `divorce`. Sleep is only checked while the player is on the island: a Mii that the player wakes up, and that goes straight back to bed, does not count.

`only_if={"motto": "More hats"}` lets it happen only when that was kept for the island.

An answer kept for the island also works in the game's own texts: `mod.text("Hold to grab", "Grab, [[motto|friend]]!")`.

This makes a code mod, so players are asked before it runs. If you want more, write C and add it with `mod.code("mine.c")`: see [Code mods](code.md).

## Settings

```python
mod.setting("weather", "choice", "Weather", options=["Rain", "Snow"], default="Snow")
```

They show behind the gear on the mod's card. The kinds are the same as in [Mod settings](mod-settings.md). C code reads them.
