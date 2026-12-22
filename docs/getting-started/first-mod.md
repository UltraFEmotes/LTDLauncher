# Your first mod

This changes one line of text. It takes about five minutes.

**1. Find a line.** Search for words you remember from the game:

```powershell
ltdkit text find "tiny island"
```

**2. Export its file.** The search names the file. Export it to a folder of your own:

```powershell
ltdkit text export --out .\my-text --match "LayoutMsg/*"
```

**3. Edit it.** Open the `.msbt.txt` file under `my-text\USen`. Each message starts with `@ Label`. Change the words, and delete the messages and files you did not touch: the game's own text is used for those.

**4. Build it into the launcher's mod folder:**

```powershell
ltdkit text build .\my-text --mod .\mod-kit\MyTextMod --name "My Text Mod"
```

**5. Play it.** In LTDLauncher open **Mods**, press **Refresh**, tick *My Text Mod*, and visit your island.

To give it to someone else, make a [`.ltdlmod`](../packaging/ltdlmod.md).
