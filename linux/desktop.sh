#!/usr/bin/env bash
# Adds LTDLauncher to your application menu and opens .ltdlmod files with it (for your user only).
#   linux/desktop.sh             add it (again after moving this folder)
#   linux/desktop.sh --remove    take it away; the game, mods and islands stay
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
SHARE="${XDG_DATA_HOME:-$HOME/.local/share}"
ENTRY="$SHARE/applications/ltdlauncher.desktop"
MIME="$SHARE/mime/packages/ltdlauncher.xml"
START="$SHARE/ltdlauncher/start.sh"

refresh() {
    if command -v update-mime-database >/dev/null; then update-mime-database "$SHARE/mime" 2>/dev/null || true; fi
    if command -v update-desktop-database >/dev/null; then update-desktop-database "$SHARE/applications" 2>/dev/null || true; fi
}
if [ "${1:-}" = --remove ]; then
    rm -f "$ENTRY" "$MIME" "$START"
    refresh
    echo "LTDLauncher is out of the application menu. Everything in $ROOT is still there."
    exit 0
fi
mkdir -p "$SHARE/applications" "$SHARE/mime/packages" "$SHARE/ltdlauncher"
# a small script, so that the menu entry holds no quoting of paths with spaces; in a container (SteamOS, Bazzite) it enters it
{
    echo '#!/bin/sh'
    if [ -n "${CONTAINER_ID:-}" ]; then echo "exec distrobox enter $CONTAINER_ID -- \"$HERE/ltdlauncher.sh\" \"\$@\""
    else echo "exec \"$HERE/ltdlauncher.sh\" \"\$@\""; fi
} > "$START"
chmod +x "$START"
cat > "$MIME" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="application/x-ltdlmod">
    <comment>LTDLauncher mod</comment>
    <glob pattern="*.ltdlmod"/>
  </mime-type>
</mime-info>
EOF
cat > "$ENTRY" <<EOF
[Desktop Entry]
Type=Application
Name=LTDLauncher
Comment=Play and mod Tomodachi Life: Living the Dream (unofficial)
Exec="$START" %f
Icon=$ROOT/assets/logo.png
Terminal=false
Categories=Game;
MimeType=application/x-ltdlmod;
StartupWMClass=ltdlauncher
EOF
refresh
echo "LTDLauncher is in your application menu."
