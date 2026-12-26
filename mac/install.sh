#!/bin/bash
# LTDLauncher for macOS: the whole install in one command, for Macs with an Apple chip (M1 or newer) and with an Intel processor.
# It fetches the parts it needs into this folder (about 150 MB, nothing is installed into your system and no password is asked),
# unpacks your own copy of the game, builds it on this Mac (once; half an hour on a new Mac, longer on an older one; run it
# again after an interruption and it goes on), and puts LTDLauncher into your Applications folder.
#
#   bash mac/install.sh <game file> <prod.keys>     your own game 1.0.0 (.nsp, .nsz or .xci) and your console's keys
#   bash mac/install.sh <folder>                    the game unpacked already (a folder holding exefs and romfs)
#
# Options:  --jobs N       build with N compilers at once (default: by your processor and memory)
#
# Nothing of the game, your keys or your saves leaves this Mac.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
UP="$ROOT/native-test/upstream"
usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; }
absolute() { if [ -d "$1" ]; then (cd "$1" && pwd); else echo "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; fi; }
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
stop() { echo "$*" >&2; exit 1; }

JOBS="" INPUT=()
while [ $# -gt 0 ]; do
    case "$1" in
        --jobs) case "${2:-}" in ""|*[!0-9]*) usage; exit 2 ;; esac; JOBS="$2"; shift ;;
        -h|--help) usage; exit 0 ;;
        -*) echo "unknown option $1" >&2; exit 2 ;;
        *) [ -e "$1" ] || { echo "There is no file or folder: $1" >&2; exit 2; }; INPUT+=("$(absolute "$1")") ;;
    esac
    shift
done
if [ ${#INPUT[@]} -lt 1 ] || [ ${#INPUT[@]} -gt 2 ]; then usage; exit 2; fi

# ---- this Mac
[ "$(uname -s)" = Darwin ] || stop "This is the installer for macOS. On Linux use linux/install.sh."
MACOS="$(sw_vers -productVersion)"
MAJOR="${MACOS%%.*}" MINOR="$(echo "$MACOS.0" | cut -d. -f2)"
if [ "$MAJOR" -lt 14 ] || { [ "$MAJOR" -eq 14 ] && [ "$MINOR" -lt 4 ]; }; then stop "LTDLauncher needs macOS 14.4 or newer (this is $MACOS)."; fi
CHIP=x86_64 PLATFORM=osx-64
if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" = 1 ] && [ "${LTD_MAC_CHIP:-}" != x86_64 ]; then      # (LTD_MAC_CHIP=x86_64: a test of the Intel version through Rosetta)
    CHIP=arm64 PLATFORM=osx-arm64
fi
if [ "$(uname -m)" != "$CHIP" ]; then exec /usr/bin/arch "-$CHIP" /bin/bash "$0" ${JOBS:+--jobs "$JOBS"} "${INPUT[@]}"; fi
case "$ROOT" in *[\"\'\\\$\`:]*) stop "Move LTDLauncher to a folder without quotes, \$, \\ or : in its path." ;; esac
if ! xcode-select -p >/dev/null 2>&1 || ! /usr/bin/clang --version >/dev/null 2>&1; then
    xcode-select --install 2>/dev/null || true
    stop "Apple's compiler is needed. A window asks you to install the Command Line Tools: say yes, wait for the end, then run this again."
fi

# ---- Python, GTK, SDL, FFmpeg, MoltenVK and the others, from conda-forge: the files listed in parts-<chip>.txt, each checked
MAMBA_VERSION=2.10.0-1
MAMBA_SHA_arm64=488515013ecdeb3756bb81439a58d612866abecd0b3f3bbbc69de5e31a04efff
MAMBA_SHA_x86_64=0d6a447ffb45a422089b10da0ee284a975e3c511e8445d561ce527626c542324
PARTS="$UP/deps/venv"
if ! cmp -s "$HERE/parts-$CHIP.txt" "$PARTS/ltdlauncher-parts.txt"; then
    say "The parts it needs (about 150 MB)"
    TMP="$UP/deps/parts-tmp"
    mkdir -p "$TMP"
    SHA="MAMBA_SHA_$CHIP"
    if [ "$(shasum -a 256 "$TMP/micromamba" 2>/dev/null | cut -d' ' -f1)" != "${!SHA}" ]; then
        rm -f "$TMP/micromamba"
        curl -L --fail --progress-bar --retry 5 -o "$TMP/micromamba" "https://github.com/mamba-org/micromamba-releases/releases/download/$MAMBA_VERSION/micromamba-$PLATFORM"
        [ "$(shasum -a 256 "$TMP/micromamba" | cut -d' ' -f1)" = "${!SHA}" ] || { rm -f "$TMP/micromamba"; stop "The download of micromamba is damaged. Run this again."; }
    fi
    chmod +x "$TMP/micromamba"
    for try in 1 2 3 4 5 6; do                                  # (what has arrived stays, so each try goes on)
        rm -rf "$PARTS"
        if MAMBA_ROOT_PREFIX="$TMP/root" MAMBA_REMOTE_READ_TIMEOUT_SECS=600 MAMBA_REMOTE_CONNECT_TIMEOUT_SECS=60 MAMBA_REMOTE_MAX_RETRIES=20 MAMBA_DOWNLOAD_THREADS=2 \
            PATH="$TMP:$PATH" caffeinate -i "$TMP/micromamba" create --yes --no-rc --platform "$PLATFORM" --prefix "$PARTS" --file "$HERE/parts-$CHIP.txt"; then break; fi
        [ "$try" != 6 ] || stop "The parts did not arrive. Check your internet connection and run this again: it goes on where it stopped."
        echo "The connection broke off. Trying again."
        sleep 10
    done
    "$PARTS/bin/glib-compile-schemas" "$PARTS/share/glib-2.0/schemas"      # GTK's colour and file windows need them
    rm -rf "$TMP"
    cp "$HERE/parts-$CHIP.txt" "$PARTS/ltdlauncher-parts.txt"
fi
PY="$PARTS/bin/python"
export PATH="$PARTS/bin:$PATH" PKG_CONFIG_LIBDIR="$PARTS/lib/pkgconfig:$PARTS/share/pkgconfig"

say "The port's own parts"
if ! command -v sha256sum >/dev/null; then                      # (older macOS has it under another name)
    printf '#!/bin/sh\nexec /usr/bin/shasum -a 256 "$@"\n' > "$PARTS/bin/sha256sum"
    chmod +x "$PARTS/bin/sha256sum"
fi
bash "$UP/scripts/linux/install_deps.sh" --no-system

say "LTDLauncher's renderer fixes"
( cd "$ROOT/renderer/changed" && find . -type f -print0 ) | while IFS= read -r -d '' f; do
    cmp -s "$ROOT/renderer/changed/$f" "$UP/$f" || { mkdir -p "$(dirname "$UP/$f")"; cp "$ROOT/renderer/changed/$f" "$UP/$f"; echo "  ${f#./}"; }
done

say "Your game"
OUT="$("$PY" "$ROOT/linux/prepare_game.py" "${INPUT[@]}" --out "$ROOT/native-test/game-files" | tee /dev/stderr)"
DUMP="$(printf '%s\n' "$OUT" | tail -n 1)"

say "Building the game (the long part; it goes on where it stopped if you run this again)"
caffeinate -i "$PY" "$UP/scripts/setup.py" --target macos --dump "$DUMP" ${JOBS:+--jobs "$JOBS"}

bash "$HERE/app.sh"
"$PY" "$ROOT/linux/ltdlauncher.py" --theme || true          # the menu pattern, logo and font out of your own game, for the launcher's window
say "Done. Start LTDLauncher from the Applications folder in your home folder, or with Spotlight."