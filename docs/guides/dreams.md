# Dreams

Sleeping Miis can have dreams of yours: you choose the place, who is in it, what they wear, do and say, where the camera is, and what the dreamer brings back. Your dreams come on top of the game's 27.

## A first dream

In Python:

```python
mod.dream("FrogParty", like="Watering", miis=4, prize="Guitar", scenes=[
    {"seconds": 5, "camera": {"from": [0, 2.2, 7], "to": [0, 0.8, 0]}, "do": [
        {"mii": 0, "at": [0, 0, 1.5]},
        {"mii": 1, "at": [-2, 0, 0]}, {"mii": 2, "at": [0, 0, -0.8]}, {"mii": 3, "at": [2, 0, 0]},
        {"mii": "others", "wear": "DemoPR000046_01", "pose": "DemoPR000046_FrogCrouchWaitLp"},
        {"mii": 0, "say": "Is this... a frog party?", "after": 1}]},
    {"seconds": 5, "do": [
        {"mii": "others", "pose": "DemoPR000046_FrogJump"},
        {"mii": 1, "say": "Ribbit!", "after": 0.5}]},
])
```

Or as a file `dreams/FrogParty.json` in your mod's folder, with the same words: `{"dream": "FrogParty", "like": "Watering", "miis": 4, "prize": "Guitar", "scenes": [...]}`. Then:

```powershell
ltdkit dream build dreams --mod MyMod
```

The example `own-dreams` in `sdk-tools/examples` has two whole dreams.

## The dream

| | |
|---|---|
| `dream` | its name: letters and digits |
| `like` | a dream of the game. Yours gets its place, its light and its poses. `ltdkit dream list` shows them all |
| `miis` | how many Miis are in it, 1 to 10. Number 0 is the dreamer, the others come from the island |
| `prize` | what the dreamer brings back: goods, food, a piece of clothing (also your own), or a whole outfit such as `Coordinate0094` |
| `chance` | how often it comes, compared with the other dreams. Without it: 1 |
| `music` | `Dream_01`, `Dream_02`, `Silent` ... Without it: the music of the dream it is like |
| `objects` | your own things on the map, see below |
| `scenes` | what happens, one scene after the other |

## A scene

`seconds` is how long it lasts. `camera` says where the camera stands (`from`) and where it looks (`to`). `zoom` is how wide it sees: 20 is close, 60 is wide. `do` is a list of what the Miis do.

Places are `[right, up, front]` in meters, seen from the middle of the dream's place. Front is toward you.

| In `do` | |
|---|---|
| `mii` | who: a number, a list of numbers, `"all"` or `"others"` (everybody but the dreamer) |
| `after` | wait this many seconds first |
| `at`, `turn` | stand here, turned by so many degrees (0 looks to the front) |
| `walk`, `speed` | walk there |
| `say` | a line. For more languages: `{"en": "Hello!", "de": "Hallo!"}` |
| `pose` | a movement. `ltdkit dream list Watering` shows the ones of that dream |
| `wear` | an outfit of that dream |
| `face` | `Smile`, `Anger`, `Sorrow`, `SurpriseOpenMouth`, `Cry`, `WinkLeft` ... A wrong name shows you the whole list |
| `effect` | `mc_Love`, `Notice`, `PanicSweat`, `mc_Demo_Angry` ... `ltdkit dream list` shows them all |
| `size` | 1 is normal, 0.5 is half, 6 is a giant |
| `hide`, `show` | `true`: disappear, or come back |

What you set stays for the next scenes: a Mii in a frog suit keeps it until you change it.

## Things on the map

Some dreams have a small map of their own. `ltdkit dream list Watering` draws it, with what stands on it:

```
     01234567890123456789
   6 ~.=================~
   7 ~.......ooo========~
   8 ~...~~~o...o.......~
   9 ~....~~o.o.o......~~
```

With `objects` you put your own things there instead:

```json
"objects": [{"object": "ObjTreePalm", "x": 6, "y": 7}, {"object": "ObjTableBench", "x": 12, "y": 9}]
```

`ltdkit place list` shows the objects you can use. In some dreams everything is measured from one thing, like the sprinkler in Watering. It stays, even if you leave it out.

## See it in the game

Miis dream while they sleep. Give yours `"chance": 100000` while you try it, visit your island late in the evening, and look for a Mii with a purple "zz" bubble. Press A on the bubble to look into the dream.

Put the chance back before you share the mod, or nobody dreams anything else.
