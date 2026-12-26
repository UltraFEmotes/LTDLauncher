/* LTDLauncher.app's program: Python inside the app itself, so that macOS shows our name and icon and not Python's.
 * LTDL_ROOT (the LTDLauncher folder) is set by app.sh when it compiles this. */
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <Python.h>

#define PYTHON LTDL_ROOT "/native-test/upstream/deps/venv/bin/python"

int main(int argc, char **argv) {
    if (access(PYTHON, X_OK)) {
        system("/usr/bin/osascript -e 'display alert \"LTDLauncher is not installed\" message \"Its folder was moved or its install did not finish. Run mac/install.sh again.\" as critical' >/dev/null");
        return 1;
    }
    setenv("__PYVENV_LAUNCHER__", PYTHON, 1);          /* the project's own Python packages (deps/venv) */
    char **args = calloc((size_t)argc + 2, sizeof *args);
    args[0] = PYTHON;
    args[1] = LTDL_ROOT "/linux/ltdlauncher.py";
    for (int i = 1; i < argc; i++) args[i + 1] = argv[i];
    int code = Py_BytesMain(argc + 1, args);
    if (code && argc == 1)                             /* opened from the Finder: nobody sees the terminal's text */
        system("/usr/bin/osascript -e 'display alert \"LTDLauncher could not start\" message \"To see why, open Terminal and run:\n~/Applications/LTDLauncher.app/Contents/MacOS/LTDLauncher\" as critical' >/dev/null");
    return code;
}
