/* macOS: AppKit takes window calls from the process's first thread only. That thread runs the window (display.c window_thread)
 * and the game's program, boot.c's main, runs on a thread of its own (compiled as tomo_main: build.py). */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <CoreFoundation/CoreFoundation.h>
#include <SDL3/SDL.h>

int tomo_main(int argc, char **argv);                 /* boot.c */

static int g_argc;
static char **g_argv;
static LPTHREAD_START_ROUTINE volatile g_window_loop;

/* display_init: the first thread leaves its wait below and runs the window's loop, which does not return */
void mac_window_thread_start(LPTHREAD_START_ROUTINE loop) { g_window_loop = loop; }

static DWORD WINAPI program(LPVOID arg) {
    (void)arg;
    exit(tomo_main(g_argc, g_argv));
}

int main(int argc, char **argv) {
    g_argc = argc;
    g_argv = argv;
    SDL_SetHint(SDL_HINT_NO_SIGNAL_HANDLERS, "1");
    if (!SDL_Init(SDL_INIT_EVENTS)) { printf("mac: SDL cannot start: %s\n", SDL_GetError()); return 5; }      /* here, so that SDL knows this thread as the main one */
    if (!CreateThread(NULL, 0, program, NULL, 0, NULL)) { printf("mac: cannot start the program's thread\n"); return 5; }
    while (!g_window_loop) CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0.005, false);      /* an error box shown before the window needs this thread's run loop */
    return (int)g_window_loop(NULL);
}
