/* The guest addresses this port chooses itself. The game's image stays at GUEST_BASE (hostrt.h): its code holds that address.
 * macOS puts its malloc heap at a random place from 0x7180000000 to 0x7fffffffff before any of our code runs, so the
 * addresses the other systems use were taken on 43 % of 400 starts (macOS 27.2, Apple silicon). 0x7000000000 to 0x717fffffff stayed
 * free on 1500 starts: everything lives there on macOS, after the 256 MB of the game's image (nvn_vk_m4.c tests addr >> 28).
 * sdklift.py lifts the SDK code for SDK_BASE and must hold the same value. */
#ifndef LTD_GUEST_MAP_H
#define LTD_GUEST_MAP_H
#ifdef __APPLE__
#define IMPORT_BASE 0x7110000000ULL      /* placeholder addresses for symbols of other modules */
#define HOSTFN_BASE 0x7120000000ULL      /* placeholder addresses for host functions handed out at run time */
#define SDK_BASE 0x7130000000ULL         /* where the SDK image is mapped (text, rodata, data, bss) */
#else
#define IMPORT_BASE 0x7300000000ULL
#define HOSTFN_BASE 0x7400000000ULL
#define SDK_BASE 0x7500000000ULL
#endif
#define SDK_IMAGE_SIZE 0xcfb000ULL
#endif
