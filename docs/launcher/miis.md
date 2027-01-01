# Miis

The **Miis** page (**Island > Miis**) lists the residents of an island.

- **Export** writes a Mii to a file: `.ltdmii`, or `.ltd` for [ShareMii](https://github.com/Star-F0rce/ShareMii).
- **Import Mii** takes either kind and asks which resident it replaces. You can also drop the file on the window.
- **Replace** does the same for the resident you clicked.
- **Edit** changes the name, birthday, gender, personality, and voice.

The new Mii brings its look, name, voice, personality, birthday, and face paint. The home, friends, and level stay with the place it takes over.

{% hint style="info" %}
A Mii file replaces a resident; it cannot add one yet. To keep everybody, make a quick Mii in the game first and replace that one.
{% endhint %}

The save is copied before every change (**Saves > Backups**), and never changed while the game is open.

## The same in a terminal

```powershell
ltdkit mii list --profile .\native-test\profiles\Island
ltdkit mii export 3 --profile .\native-test\profiles\Island --out toast.ltdmii
ltdkit mii replace 5 toast.ltdmii --profile .\native-test\profiles\Island
ltdkit mii details 5 --profile .\native-test\profiles\Island
ltdkit mii edit 5 name=Toast month=2 day=29 --profile .\native-test\profiles\Island
```

The number is the Mii's slot, from `mii list`.
