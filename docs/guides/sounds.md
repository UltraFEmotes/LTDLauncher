# Sounds

Music, ambience and every sound effect can be replaced.

```powershell
ltdkit sound list --match "BGM_*"
ltdkit sound export "BGM_FirstBoot_02a*" --out .\my-sound
ltdkit sound build .\my-sound --mod .\mod-kit\MyMod --loop 2.5 30
```

* Replace the exported WAV with your own 16-bit PCM file, any length, mono or stereo.
* `--loop START END` sets the loop in seconds. Without it, the track loops whole if the original did.
* Short effects (clicks, steps, jingles) work the same way. They sit together in `.bars` files. The folders of the export say in which, so keep them.
* Some effects are in more than one file. `sound export` brings them all: replace them all.
* Delete the WAV files you don't change.

A new sound with a name of its own is not possible yet, only one in the place of another.

## Smaller music

A WAV is big: about 10 MB for each minute. When your music is done, make small copies of it for the mod you share:

```powershell
ltdkit sound pack .\my-sound --out .\small-sound
ltdkit sound build .\small-sound --mod .\mod-kit\MyMod
```

* The copies end in `.opus` and are about a tenth of the size. They are unpacked again when a player installs your mod.
* Keep your WAV files. The small copies lose a little quality, like an MP3.
* `--kbps 192` keeps more of the quality, `--kbps 96` makes them smaller. The default is 128.
* `--loop START END` works here too, and the copy remembers it.
* Clicks, steps and jingles stay WAV. They are small already.

{% hint style="info" %}
Players need LTDLauncher 0.3.2 for a mod with `.opus` music. `pack` adds this to the mod's description.
{% endhint %}

{% hint style="warning" %}
Only share sounds you made or have the right to share.
{% endhint %}
