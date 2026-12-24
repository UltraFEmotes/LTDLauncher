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

{% hint style="warning" %}
Only share sounds you made or have the right to share.
{% endhint %}
