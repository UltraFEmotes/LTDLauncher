# The changed renderer

`changed` holds every file of the port that LTDLauncher's `ltd_render_fixes.exe` changes, at its place in `native-test/upstream`. All other files are the port's own. On Linux, `linux/install.sh` puts these files in place by itself. `tools/lifter/build_opt.py` is only different there: it compiles faster with newer versions of clang.

To build it you need the Visual Studio C++ tools, and a finished setup (it uses the setup's compiler and staged sources):

1. Copy `native-test/upstream` to a work folder, and copy `changed` over it.
2. Follow *Building by hand* in the port's README, with `--no-runtime`.
3. Set `RECOMP_EXE=ltd_render_fixes.exe` and `RECOMP_HOST_DEFS=-DLTD_NO_QA_TAIL` before the host is built.

The fixes are switched on by environment variables that the launcher sets; without them it behaves as the port does:

| Variable | Fix |
| --- | --- |
| `LTD_VK_XFER_SYNC=1` | Copies into one texture wait for the ones before them |
| `LTD_VK_KEEPDEAD=1` | A freed texture that is still drawn with keeps its picture |
| `LTD_VK_BC3_SUBST=1` | Replaces a portrait shader that some AMD drivers never finish compiling |
| `LTD_VK_PIPE_RESCUE=1` | A shader that never finishes compiling does not freeze the game |
| `LTD_VK_MEM_SPILL=1` | Uses system memory when an integrated GPU's own memory is nearly full |

## Controllers

| File in `changed/runtime` | What it does |
| --- | --- |
| `nnpad_sdl.c`, `nnhid.c` | Controllers and keys for the game (the port's own, with changes) |
| `nnpad_serve.c` | `--pad-serve`: the line between the launcher's Controls page and the game's controller code |
| `nnswitch2.c`, `nnswitch2_win.cpp` | Switch 2 controllers over Bluetooth on Windows |

`--switch2-test` checks the Switch 2 part without a controller.

Nintendo has not published how Switch 2 controllers talk. This code was written for LTDLauncher with what these projects found out. Thank you!

* [mkw-recomp](https://github.com/adriadam10/mkw-recomp) by adriadam10 (MIT)
* [mkw-neo](https://github.com/seedds/mkw-neo) by seedds (MIT)
