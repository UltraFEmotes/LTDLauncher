/* macOS on Apple silicon: room for the hook table (hook_arm64.h) inside the game library. A hooked function's entry can only jump
 * 128 MB far, the library is larger than that, and what the system puts around it leaves no free memory in reach. build.py links
 * this file into the middle of the library, where every function reaches it. */
#include <stdint.h>
#define HOOK_ISLANDS 4096
__attribute__((visibility("default"))) uint64_t hook_heads[HOOK_ISLANDS];      /* island i goes where word i says */
__asm__(".text\n"
        ".globl _hook_islands\n"
        ".p2align 14\n"                                /* whole pages: they are replaced while the game runs */
        "_hook_islands:\n"
        ".fill 32768, 4, 0xd4200000\n");               /* HOOK_ISLANDS * 32 bytes of brk */
