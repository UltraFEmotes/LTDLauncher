# How mods are combined

Players can use several mods at once, even when they change the same file. The launcher combines:

* tables by row and field,
* data files by key,
* text by message,
* archives by the file inside.

Only a real clash, two mods setting the **same** value differently, stops the visit. The launcher then names both mods. To avoid clashes, change as little as you can and use your own names for new rows and labels.

## File sizes

The game keeps a fixed amount of memory for each file and refuses one that is bigger. `ltdkit` raises that number for the files you changed, and the launcher takes the largest number any mod asks for.
