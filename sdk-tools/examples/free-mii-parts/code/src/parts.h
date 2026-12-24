/* Free Mii Parts: what the files of this mod know of each other.
 *
 *   extras.c   what a Mii has beyond the game's limits: kept in a small text file of the island, found again by a "ticket" in its look
 *   draw.c     puts it on the face: places, sizes, turns, colours
 *   editor.c   the Mii editor: buttons that go on past the limit, one side at a time, more colours */
#ifndef PARTS_H
#define PARTS_H
#include "ltdmod.h"

/* ---- the look: 152 bytes, the same in the save, in the editor and in the game's memory ---- */
enum { LOOK = 152, INNER_NAME = 16 };
enum { FACE, HAIR, EYES, EYEBROWS, NOSE, MOUTH, BEARD, MOUSTACHE, GLASSES, MOLE, EARS, FRONT_HAIR, BACK_HAIR, HIGHLIGHT, UPPER_LASHES, LOWER_LASHES,
       UPPER_LIDS, LOWER_LIDS, MAKEUP_LOWER, MAKEUP_UPPER, SHORT_BEARD, WRINKLES_LOWER, WRINKLES_UPPER, PARTS };              /* the game's own numbers */
enum { TYPE, COLOUR, SIZE, STRETCH, TURN, ACROSS, HEIGHT, COLOUR_2 = 9, PROPS };
enum { BOTH, LEFT, RIGHT };                                     /* as you look at the Mii */

typedef struct { uint8_t at, min, max; } Limit;                 /* where the look has it, and the game's limits; at 0: this part has no such thing */
extern const Limit limit[PARTS][5];                             /* SIZE to HEIGHT */
static inline int has_sides(int part) { return part == EYES || part == EYEBROWS || part == EARS || (part >= HIGHLIGHT && part <= LOWER_LIDS); }
static inline int can_move(int part) { return part >= 0 && part < PARTS && limit[part][HEIGHT - SIZE].at; }

/* ---- extras.c ---- */
typedef struct { uint8_t part, prop, side; int32_t value; } Extra;           /* steps more than the look says, or a colour 0xRRGGBB */
typedef struct { uint32_t id; int count; Extra list[]; } Extras;             /* never changes: a new choice makes a new one */
enum { MOST = 60 };                                                          /* steps past the limit */

void extras_load(const LtdApi *api);
const Extras *extras_of(uint64_t look);                                      /* 0: a Mii like the game's */
const Extra *extra(const Extras *e, int part, int prop, int side);
int steps(const Extras *e, int part, int prop, int side);                    /* 0 when there are none */
int colour_of(const Extras *e, int part, int prop, int side, int *rgb);      /* this side's, else the one for both */
void extras_set(uint64_t look, int part, int prop, int side, int32_t value); /* the look gets the ticket of the new list */
void extras_drop(uint64_t look, int part, int prop, int side);               /* side -1: all */

/* ---- draw.c ---- */
int draw_init(const LtdApi *api);
void common_colour(LtdCtx *c, int index, float srgb[3]);                     /* one of the game's 100 colours */
float to_linear(float v);

/* ---- editor.c ---- */
int editor_init(const LtdApi *api);
#endif
