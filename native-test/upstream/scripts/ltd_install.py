#!/usr/bin/env python3
"""LTDLauncher's start of scripts/install.py (GPL-3.0, as the rest of this folder): the same steps, held to game 1.0.0.

    python scripts/ltd_install.py <install.py's options>

install.py takes the update 1.0.4 by itself when it finds one on the PC. LTDLauncher's mods, code hooks and renderer build are
for 1.0.0, so here an update found by the search is not used, nor is a dump folder found by the search (its version is not
known); a dump given with --dump is the user's own choice. --update is refused.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import find_inputs  # noqa: E402
import install  # noqa: E402

_scan = find_inputs.scan


def scan_base_only(extra=()):
    r = _scan(extra)
    r['updates'] = []
    for k in ('update', 'build', 'dump'):
        r['best'].pop(k, None)
    return r


def main(argv):
    if any(a == '--update' or a.startswith('--update=') for a in argv):
        print('STOPPED: LTDLauncher builds game 1.0.0; the update is not used')
        return 1
    find_inputs.scan = scan_base_only
    # the launcher's own tree is not a checkout of the upstream repository: it never updates itself from there
    for fixed in ('--no-gui', '--no-self-update', '--no-shortcuts', '--progress-json'):
        if fixed not in argv:
            argv.append(fixed)
    return install.main(argv)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
