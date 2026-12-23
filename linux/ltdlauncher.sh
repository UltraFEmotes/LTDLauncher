#!/usr/bin/env bash
# Starts LTDLauncher (ltdlauncher.py --help lists what it does without a window).
set -euo pipefail
HERE="$(cd "$(dirname "$(realpath "${BASH_SOURCE[0]}")")" && pwd)"
PY="$HERE/../native-test/upstream/deps/venv/bin/python"
[ -x "$PY" ] || { echo "LTDLauncher is not installed yet: run $HERE/install.sh <your game file> <your prod.keys>" >&2; exit 1; }
exec "$PY" "$HERE/ltdlauncher.py" "$@"
