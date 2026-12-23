#!/usr/bin/env bash
# The system packages LTDLauncher's build and window need (linux/install.sh runs this).
#   linux/packages.sh           install them (asks for your password)
#   linux/packages.sh --list    only say what they are
# (gcc and the Python headers: a Python newer than the ready-made libraries compiles lz4 itself, e.g. Fedora 45.)
# Arch, Manjaro, EndeavourOS, CachyOS: pacman.  Debian, Ubuntu, Mint, Pop!_OS: apt.  Fedora, Nobara: dnf.  openSUSE: zypper.
set -euo pipefail
. /etc/os-release
SUDO=""; [ "$(id -u)" = 0 ] || SUDO=sudo
YES="${LTDL_YES:-}"                 # LTDL_YES=1: answer the package manager's question (tests)
BOX="${CONTAINER_ID:-}"

if command -v pacman >/dev/null; then
    PKGS=(clang lld pkgconf sdl3 ffmpeg glslang vulkan-icd-loader libglvnd opus gcc python tk python-gobject python-cairo gtk4 git curl zenity)
    [ -z "$BOX" ] || PKGS+=(vulkan-radeon vulkan-intel libpulse ttf-dejavu)      # a container has no graphics driver of its own
    CMD=($SUDO pacman -Syu --needed ${YES:+--noconfirm})                          # (Arch does not support installing without the update)
elif command -v apt-get >/dev/null; then
    PKGS=(clang lld pkg-config libavformat-dev libavcodec-dev libswscale-dev libswresample-dev libavutil-dev glslang-dev glslang-tools
          libvulkan-dev libgl-dev libopus0 gcc python3-venv python3-dev python3-tk python3-gi python3-cairo gir1.2-gtk-4.0 git curl zenity)
    [ "${1:-}" = --list ] || $SUDO apt-get update
    if [ -n "$(apt-cache madison libsdl3-dev 2>/dev/null)" ]; then PKGS+=(libsdl3-dev)
    else PKGS+=(cmake ninja-build libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxfixes-dev libxi-dev libxss-dev libxtst-dev
                libxkbcommon-dev libwayland-dev libdecor-0-dev libegl-dev libgbm-dev libdrm-dev libasound2-dev libpulse-dev
                libpipewire-0.3-dev libudev-dev libdbus-1-dev libibus-1.0-dev)      # no SDL3 here: it is built from source
    fi
    CMD=($SUDO apt-get install ${YES:+-y})
elif command -v dnf >/dev/null; then
    # by what they provide: Fedora's own FFmpeg and RPM Fusion's full one both do
    PKGS=(clang lld pkgconf-pkg-config "pkgconfig(sdl3)" "pkgconfig(libavformat)" "pkgconfig(libavcodec)" "pkgconfig(libswscale)"
          "pkgconfig(libswresample)" "pkgconfig(libavutil)" glslang-devel vulkan-loader-devel libglvnd-devel opus gcc python3 python3-devel python3-tkinter python3-gobject python3-cairo gtk4 git curl zenity)
    CMD=($SUDO dnf install ${YES:+-y})
elif command -v zypper >/dev/null; then
    PKGS=(clang lld pkgconf-pkg-config "pkgconfig(sdl3)" "pkgconfig(libavformat)" "pkgconfig(libavcodec)" "pkgconfig(libswscale)"
          "pkgconfig(libswresample)" "pkgconfig(libavutil)" glslang-devel vulkan-devel "pkgconfig(gl)" libopus0 gcc python3 python3-devel python3-tk python3-gobject python3-gobject-Gdk python3-cairo typelib-1_0-Gtk-4_0 git curl zenity)
    CMD=($SUDO zypper ${YES:+--non-interactive} install)
else
    echo "${PRETTY_NAME:-This system} has none of the package managers this script knows. Install these with yours, then run"
    echo "linux/install.sh again with --no-system:"
    echo "  clang and lld, gcc, pkg-config, git, curl, Python 3.10 or newer with its headers, venv, Tk, PyGObject, pycairo and GTK 4, the Opus library, and the development"
    echo "  files of SDL3, FFmpeg (libavformat libavcodec libswscale libswresample libavutil), glslang, the Vulkan loader, OpenGL"
    [ "${1:-}" = --list ] && exit 0 || exit 1
fi
if [ "${1:-}" = --list ]; then printf '%s\n' "${PKGS[@]}"; exit 0; fi
printf '\033[1m==> %s: %d packages\033[0m\n' "${PRETTY_NAME:-Linux}" "${#PKGS[@]}"
"${CMD[@]}" "${PKGS[@]}"
