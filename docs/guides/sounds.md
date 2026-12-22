# Sounds

Music, ambience and long effects can be replaced.

```powershell
ltdkit sound list --match "BGM_*"
ltdkit sound export "BGM_FirstBoot_02a*" --out .\my-sound
ltdkit sound build .\my-sound --mod .\mod-kit\MyMod --loop 2.5 30
```

* Replace the exported WAV with your own 16-bit PCM file, any length, mono or stereo.
* `--loop START END` sets the loop in seconds. Without it, the track loops whole if the original did.

Short effects are in `.bars` files, which the SDK cannot edit yet.

{% hint style="warning" %}
Only share sounds you made or have the right to share.
{% endhint %}
