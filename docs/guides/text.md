# Text and dialogue

```powershell
ltdkit text find "words from the game"
ltdkit text tags
ltdkit text export --out .\my-text --match "LayoutMsg/*"
ltdkit text build .\my-text --mod .\mod-kit\MyMod --name "My Mod"
```

## The text files

```
@ Some_Label
First line of the text box
second line{{PageBreak}}
A new page with a {{Color:0000}}highlighted{{Color:ffff}} word.
```

* `@ Label` starts a message. A line break is a line break in the game: long lines are cut off, so break them yourself.
* `{{PageBreak}}` starts a new page.
* `{{Color:0000}}` turns the highlight on, `{{Color:ffff}}` turns it off. There is one highlight colour.
* Keep tags you do not know exactly as they are. `ltdkit text tags` explains them.
* Write a real `{` as `{{U+007B}}`.

## Your own font

```powershell
ltdkit font build .\my-font --where talk --mod .\mod-kit\MyMod
```

The folder holds a `.ttf` or `.otf`. `--where` is `talk`, `menus`, `serif` or `small`. Letters your font does not have stay in the game's font. `--size 1.1` makes the letters bigger.

Share only fonts whose licence allows it. `ltdkit font export` gives you the game's own to look at: keep those to yourself.

## New messages

A label the game does not have is added as a new message. It shows only where something asks for it, for example a new place, a new minigame or a code mod.

## Languages

Use `--lang`: `USen`, `USes`, `USfr`, `EUen`, `EUde`, `EUes`, `EUfr`, `EUit`, `EUnl`, `JPja`, `KRko`, `CNzh`, `TWzh`. The game reads only the language it is set to.

New names should show in every language. `ltdkit text build .\my-text --lang all` puts the same text into all 13. To translate some, add folders named after the language inside: `my-text/EUde/ReplaceMsg/...`.
