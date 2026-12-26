#!/bin/bash
# Makes LTDLauncher.app in your Applications folder (for your user only) and starts from there.
#   mac/app.sh             make it (again after moving this folder)
#   mac/app.sh --remove    take it away; the game, mods and islands stay
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
APP="${LTD_APP_FOLDER:-$HOME/Applications}/LTDLauncher.app"      # (LTD_APP_FOLDER: for tests)
PY="$ROOT/native-test/upstream/deps/venv/bin/python"
if [ "${1:-}" = --remove ]; then
    rm -rf "$APP"
    echo "LTDLauncher.app is gone. Everything in $ROOT is still there."
    exit 0
fi
[ -x "$PY" ] || { echo "LTDLauncher is not installed yet: run $HERE/install.sh <your game file> <your prod.keys>" >&2; exit 1; }
VERSION="$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' "$ROOT/linux/ltdl_core.py")"
NEW="$(mktemp -d)"
trap 'rm -rf "$NEW"' EXIT
mkdir -p "$NEW/app/Contents/MacOS" "$NEW/app/Contents/Resources" "$NEW/icon.iconset"
for s in 16 32 128 256 512; do
    sips -s format png -z $s $s "$ROOT/assets/logo.png" --out "$NEW/icon.iconset/icon_${s}x${s}.png" >/dev/null
    sips -s format png -z $((s * 2)) $((s * 2)) "$ROOT/assets/logo.png" --out "$NEW/icon.iconset/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$NEW/icon.iconset" -o "$NEW/app/Contents/Resources/icon.icns"
BASE="$("$PY" -c 'import sys; print(sys.base_prefix)')"
NAME="$("$PY" -c 'import sys; print("python%d.%d" % sys.version_info[:2])')"
if [ -e "$BASE/Python" ]; then                     # Homebrew's Python; GTK is found in Homebrew's lib folder
    LIB="$BASE/Python" LIBS="$(PATH="/opt/homebrew/bin:/usr/local/bin:$PATH" brew --prefix)/lib"
else                                               # the one mac/install.sh put into deps/venv, with GTK beside it
    LIB="$BASE/lib/lib$NAME.dylib" LIBS="$BASE/lib"
fi
"${RECOMP_CLANG:-/usr/bin/clang}" -O1 -Wall -mmacosx-version-min=14.4 "-DLTDL_ROOT=\"$ROOT\"" "-I$BASE/include/$NAME" "$HERE/ltdlauncher.c" "$LIB" "-Wl,-rpath,$LIBS" -o "$NEW/app/Contents/MacOS/LTDLauncher"
cat > "$NEW/app/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>LTDLauncher</string>
  <key>CFBundleDisplayName</key><string>LTDLauncher</string>
  <key>CFBundleIdentifier</key><string>io.github.ultrafemotes.ltdlauncher</string>
  <key>CFBundleExecutable</key><string>LTDLauncher</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>LSMinimumSystemVersion</key><string>14.4</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.games</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
EOF
plutil -lint -s "$NEW/app/Contents/Info.plist"
codesign --force --sign - "$NEW/app"
mkdir -p "$(dirname "$APP")"
rm -rf "$APP"
mv "$NEW/app" "$APP"
echo "LTDLauncher is in $APP"
