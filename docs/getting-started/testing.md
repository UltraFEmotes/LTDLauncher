# Test a mod

* **Use a test profile.** In LTDLauncher make a second profile (**Play > Manage**) so a mistake cannot touch your real island. The launcher also backs up the save before a visit with mods.
* **Turn on one new mod at a time.** If something breaks, you know which one did it.
* **Close the game before building.** Commands that change a save refuse to run while it is open.
* **Read the log.** Each visit writes one in `native-test\build\logs`.

| What you see | Likely cause |
| --- | --- |
| Text shows as placeholders | A file outgrew the memory the game keeps for it. Build with `ltdkit`, which raises the entry for you. |
| The mod is not in the list | Its `mod.json` is not valid, or its game version is not yours. |
| The launcher reports a conflict | Two mods change the same value. See [How mods are combined](../reference/merging.md). |
