#!/usr/bin/env bash
# LTDLauncher for Linux: the whole install in one command. It installs the build tools (asks for your password once),
# unpacks your own copy of the game, builds it on this PC (once, about 1.5 to 2 hours on a 4-core laptop, less on a faster PC;
# run it again after an interruption and it goes on), and adds LTDLauncher to your application menu.
#
#   linux/install.sh <game file> <prod.keys>     your own game 1.0.0 (.nsp, .nsz or .xci) and your console's keys
#   linux/install.sh <folder>                    the game unpacked already (a folder holding exefs and romfs)
#
# Options:  --no-system    do not install packages (you did it yourself; linux/packages.sh --list names them)
#           --jobs N       build with N compilers at once (default: by your processor and memory)
#           --container    build and play in a distrobox container (automatic on SteamOS, Bazzite, Silverblue, ...)
#           --no-container never use one
#
# Nothing of the game, your keys or your saves leaves this PC.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
UP="$ROOT/native-test/upstream"
BOX=ltdlauncher
SYSTEM=1 CONTAINER=auto JOBS=() INPUT=()
usage() { sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; }
while [ $# -gt 0 ]; do
    case "$1" in
        --no-system) SYSTEM=0 ;;
        --container) CONTAINER=yes ;;
        --no-container) CONTAINER=no ;;
        --jobs) [ $# -ge 2 ] && [[ "$2" =~ ^[0-9]+$ ]] || { usage; exit 2; }; JOBS=(--jobs "$2"); shift ;;
        -h|--help) usage; exit 0 ;;
        -*) echo "unknown option $1" >&2; exit 2 ;;
        *) [ -e "$1" ] || { echo "There is no file or folder: $1" >&2; exit 2; }; INPUT+=("$(realpath "$1")") ;;
    esac
    shift
done
if [ ${#INPUT[@]} -lt 1 ] || [ ${#INPUT[@]} -gt 2 ]; then usage; exit 2; fi
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }

[ "$(uname -m)" = x86_64 ] || { echo "LTDLauncher needs a 64-bit Intel or AMD processor (this is $(uname -m))." >&2; exit 1; }
case "$ROOT" in *[\"\'\\\$\`]*) echo "Move LTDLauncher to a folder without quotes, \$ or \\ in its path." >&2; exit 1 ;; esac

# Systems whose own files are read-only (SteamOS, Bazzite, Silverblue, Kinoite, ...): the tools go into a container in your
# home folder, which survives system updates. The game runs from it with your graphics card and sound.
if [ "$CONTAINER" = auto ]; then
    CONTAINER=no
    if [ -z "${CONTAINER_ID:-}" ] && [ "$SYSTEM" = 1 ]; then
        . /etc/os-release
        if [ "${ID:-}" = steamos ] || [ -e /run/ostree-booted ]; then CONTAINER=yes; fi
    fi
fi
if [ "$CONTAINER" = yes ] && [ -z "${CONTAINER_ID:-}" ]; then
    command -v distrobox >/dev/null || { echo "This system needs distrobox (with podman or docker) for the build tools. Install it, then run this again." >&2; exit 1; }
    case "$ROOT/" in "$HOME"/*) ;; *) echo "Move LTDLauncher into your home folder first: the container only sees that." >&2; exit 1 ;; esac
    if ! distrobox list --no-color | awk -F'|' '{gsub(/ /, "", $2); print $2}' | grep -qx "$BOX"; then
        say "Making the container \"$BOX\""
        NV=(); [ -e /proc/driver/nvidia/version ] && NV=(--nvidia)
        distrobox create --yes --no-entry --name "$BOX" --image docker.io/library/archlinux:latest "${NV[@]}"
    fi
    exec distrobox enter "$BOX" -- "$HERE/install.sh" --no-container "${JOBS[@]}" "${INPUT[@]}"
fi

if [ "$SYSTEM" = 1 ]; then "$HERE/packages.sh"; fi

say "The port's own parts"
"$UP/scripts/linux/install_deps.sh" --no-system
PY="$UP/deps/venv/bin/python"

say "LTDLauncher's renderer fixes"
( cd "$ROOT/renderer/changed" && find . -type f -print0 ) | while IFS= read -r -d '' f; do
    cmp -s "$ROOT/renderer/changed/$f" "$UP/$f" || { mkdir -p "$(dirname "$UP/$f")"; cp "$ROOT/renderer/changed/$f" "$UP/$f"; echo "  ${f#./}"; }
done

say "Your game"
OUT="$("$PY" "$HERE/prepare_game.py" "${INPUT[@]}" --out "$ROOT/native-test/game-files" | tee /dev/stderr)"
DUMP="$(printf '%s\n' "$OUT" | tail -n 1)"

say "Building the game (the long part; it goes on where it stopped if you run this again)"
"$PY" "$UP/scripts/setup.py" --target linux --dump "$DUMP" "${JOBS[@]}"

"$HERE/desktop.sh"
"$PY" "$HERE/ltdlauncher.py" --theme || true          # the menu pattern, logo and font out of your own game, for the launcher's window
say "Done. Start LTDLauncher from your application menu, or with: $HERE/ltdlauncher.sh"
