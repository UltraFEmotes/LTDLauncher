/* Own Buildings: what the files of this mod know of each other.
 *
 *   shop.c      shops with a stock of their own (settings.txt)
 *   court.c     Judgment Bay: a scene with the game's own windows
 *   main.c      which building was entered, and what happens then */
#ifndef BUILDINGS_H
#define BUILDINGS_H
#include "ltdscene.h"

extern const LtdApi *api;
/* ---- shop.c ---- */
int shop_init(void);
void shop_entered(uint32_t kind);                               /* 0, or a building that is none of ours: the game's own stock */
/* ---- court.c ---- */
void judgment_bay(void *unused);
#endif