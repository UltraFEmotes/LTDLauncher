# Menus

Every menu is a layout: a list of pieces, each with a name, a place and a size. You can add a copy of a piece, for example one more button. The game's own pieces stay as they are.

```powershell
ltdkit layout show MiiEditor_Gender_00
ltdkit layout clone L_BtnXGender_00 --layout MiiEditor_Gender_00 --as L_BtnMine --mod .\mod-kit\MyMod
```

| Option | Does |
| --- | --- |
| `--move X Y` | Puts the copy that far from the original. The screen is 1920 x 1080 and Y goes up. |
| `--hidden` | The copy is not shown until a code mod shows it. |
| `--text "Words"` | Gives the copy words of its own. |
| `--code-text` | A code mod fills in the text. |

A new button does nothing by itself: a [code mod](code.md) gives it something to do.

For a whole menu of your own, with tabs, switches and buttons, see [Menu pages](pages.md).

{% hint style="info" %}
Text and pictures of a menu do not need this: see [Text and dialogue](text.md) and [Textures](textures.md).
{% endhint %}

## Example: more genders and pronouns

`sdk-tools/examples/genders-and-pronouns` adds buttons to the game's Gender, Dating Preferences and Pronouns screens. Copy the folder and write your own in `settings.txt`:

```text
gender: Genderfluid = nonbinary, ask
gender: Demigirl = female, she
gender: Starkind = nonbinary, xe
pronouns: xe, xem, xyr, xyrs, is
```

* Up to 3 genders and 3 sets of pronouns, next to the game's own.
* After the `=` comes the game's gender that the save keeps: `male`, `female` or `nonbinary`.
* Then its pronouns. With `ask`, the player picks them. With `he`, `she`, `they` or the first word of one of your own sets, the gender comes with those.
* Each new gender has its own box under Dating Preferences, and the game uses it when Miis fall in love. Until a Mii's page was opened, your gender counts as the one after the `=`.
* The last word of the pronouns is the verb: "xe **is**" or "xe **are**".
* Who chose what is saved in the island's folder. Without the mod, the island still works and those Miis show the game's own choice.

## Example: starter Miis

When you make a Mii from scratch, the game asks which of two Miis to start with. `sdk-tools/examples/starter-miis` adds your own next to them. It comes with eight made-up Miis, so it works right away. To use your own, export Miis in the launcher, put the files in the example's `miis` folder and name them in `settings.txt`:

```text
add: Robin.ltdmii
add: Sam.ltd
```

* You can add up to 6. The two of the game stay.
* `first: Robin.ltdmii` and `second: Sam.ltd` change the game's two instead.
* Only the look is used. The player still picks the name, voice and the rest.
* All of them get the skin tone picked with **Set default skin tone**, as in the normal game. The skin tone in the file is not used.

{% hint style="warning" %}
A Mii file holds the Mii's name and everything about it. Only share Miis that you may share.
{% endhint %}
