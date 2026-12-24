/* Puts the extras on the face.
 *
 * Most parts are pictures that the game paints on the face, one after the other. For each it asks PART_PLACE where it goes, and gets
 * a matrix. We let the game work that out for the look's own numbers and then move, turn and size the result. Noses, glasses and ears
 * are models; HEAD_PLACE says where they are. Colours are numbers from 0 to 99, looked up by the system's GetCommonColor: we put a
 * number of our own there, 0x01RRGGBB, and answer it ourselves. */
#include "parts.h"
#define MODEL_CHECK  0x71000b08acull   /* x0 = model: does it need a new face? Its look at +8, the one it should get at +176 when +344 is set */
#define FACE_NEW     0x710030cb90ull   /* x0 = face, x6 = look */
#define PART_PLACE   0x710016faccull   /* face, result, expression, picture, gamma: a matrix at result + 48, four columns of four */
#define HEAD_NEW     0x710030af08ull   /* x0 = head, x5 = look */
#define HEAD_PLACE   0x710010b420ull   /* head, which model, place (3 floats), turn (4), size (3) */
#define COLOURS_NEW  0x71002ff4bcull   /* x0 = colours, x1 = look */
#define BEARD_COLOUR 0x7100309c74ull   /* x0 = colours, x5 = look: skin, make-up, beard */

static const LtdApi *api;
static LtdOrig model_check, face_new, part_place, head_new, head_place, colours_new, beard_colour;

/* ---------------------------------------------------------------- which Mii is it? A face or head by its address */
typedef struct { volatile uint64_t key; const Extras *volatile e; uint8_t look[LOOK]; } Known;
enum { ROOM = 2048, NEAR = 32 };
static Known faces[ROOM], heads[ROOM]; static LtdLock lock;

static Known *recall(Known *t, uint64_t key) {
    for (uint32_t i = (uint32_t)((key >> 4) * 0x9E3779B97F4A7C15ull >> 53), n = 0; n < NEAR; n++, i = (i + 1) % ROOM) if (t[i].key == key) return &t[i];
    return 0;
}
static void remember(Known *t, uint64_t key, uint64_t look) {
    const Extras *e = extras_of(look);
    Known *k = recall(t, key);
    if (!k && !e) return;
    ltd_lock(&lock);
    if (!k) {
        uint32_t home = (uint32_t)((key >> 4) * 0x9E3779B97F4A7C15ull >> 53), i = home;
        for (int n = 0; n < NEAR && t[i].key && t[i].e; n++) i = (i + 1) % ROOM;     /* a free place, or one nobody needs any more */
        k = t[i].key && t[i].e ? &t[home] : &t[i];
        k->e = 0;
    }
    k->e = 0;
    memcpy(k->look, (void *)(uintptr_t)look, LOOK);
    k->key = key;
    __sync_synchronize();
    k->e = e;
    ltd_unlock(&lock);
}

/* ---------------------------------------------------------------- colours */
typedef struct { const char *symbol; float shade; uint64_t orig; } Lookup;
static Lookup lookup[] = {
    {"_ZN2nn3mii14GetCommonColorENS0_11CommonColorENS0_9GammaTypeE", 1, 0},
    {"_ZN2nn3mii15GetEyeBlueColorENS0_11CommonColorENS0_9GammaTypeE", 1, 0},
    {"_ZN2nn3mii16GetMouthRedColorENS0_11CommonColorENS0_9GammaTypeE", 1, 0},
    {"_ZN2nn3mii18GetMouthGreenColorENS0_11CommonColorENS0_9GammaTypeE", 0.6f, 0},      /* the darker lip */
};
static uint32_t code(int rgb) { return 0x01000000u | (uint32_t)rgb; }
static uint32_t skin_code(int rgb) { return 0x81000000u | (uint32_t)rgb; }              /* below 0: else the game takes it for one of the 14 skin tones */

float to_linear(float v) { return v <= 0.04045f ? v / 12.92f : powf((v + 0.055f) / 1.055f, 2.4f); }

static void on_lookup(LtdCtx *c, void *user) {
    static float ring[256][4]; static volatile int next;
    const Lookup *l = user; uint32_t n = (uint32_t)c->x[0]; int srgb = (int)c->x[1];
    if ((n >> 24 & 0x7f) != 1) { api->call(c, l->orig); return; }
    float *to = ring[__sync_fetch_and_add(&next, 1) & 255];
    for (int i = 0; i < 3; i++) { float v = (float)(n >> (16 - 8 * i) & 255) / 255.0f * l->shade; to[i] = srgb ? v : to_linear(v); }
    to[3] = 1;
    c->x[0] = (uint64_t)(uintptr_t)to;
}
void common_colour(LtdCtx *c, int index, float srgb[3]) {
    LtdCtx saved = *c;
    c->x[0] = (uint64_t)(uint32_t)index; c->x[1] = 1;
    api->call(c, lookup[0].orig);
    memcpy(srgb, (void *)(uintptr_t)c->x[0], 12);
    *c = saved;
}

static void on_colours_new(LtdCtx *c, void *user) {
    uint64_t to = c->x[0], look = c->x[1]; int rgb;
    (void)user;
    const Extras *e = extras_of(look); int flags = ltd_read8(look + 43);
    colours_new(c);
    if (!e) return;
    if (colour_of(e, FACE, COLOUR, BOTH, &rgb)) ltd_write32(to + 156, skin_code(rgb));
    if (colour_of(e, HAIR, COLOUR, BOTH, &rgb)) { ltd_write32(to + 160, code(rgb)); if (!(flags & 4)) ltd_write32(to + 164, code(rgb)); if (!(flags & 8)) ltd_write32(to + 168, code(rgb)); }
    if (colour_of(e, HAIR, COLOUR_2, BOTH, &rgb)) { if (flags & 4) ltd_write32(to + 164, code(rgb)); if (flags & 8) ltd_write32(to + 168, code(rgb)); }
    if (colour_of(e, GLASSES, COLOUR, BOTH, &rgb)) ltd_write32(to + 172, code(rgb));
    if (colour_of(e, GLASSES, COLOUR_2, BOTH, &rgb)) ltd_write32(to + 180, code(rgb));
}
static void on_beard_colour(LtdCtx *c, void *user) {
    static const struct { uint8_t part; uint16_t at; } all[] = {{MAKEUP_LOWER, 260}, {MAKEUP_UPPER, 264}, {BEARD, 268}, {SHORT_BEARD, 272}};
    uint64_t to = c->x[0]; int rgb;
    (void)user;
    const Extras *e = extras_of(c->x[5]);
    beard_colour(c);
    if (!e) return;
    if (colour_of(e, FACE, COLOUR, BOTH, &rgb)) ltd_write32(to + 256, skin_code(rgb));
    for (int i = 0; i < 4; i++) if (colour_of(e, all[i].part, COLOUR, BOTH, &rgb)) ltd_write32(to + all[i].at, code(rgb));
}

/* ---------------------------------------------------------------- a picture's place
   In steps: one step across is one unit, x to the right, y down. x and y are the picture's own directions. */
typedef struct { float x[2], y[2], at[2]; } Spot;
static const float unit_x = 0.8896146f, unit_y = 0.9276675f, step_y = 1.0760943f / 0.9276675f;       /* in dots of the 64 x 64 face */

static int read_spot(Spot *s, const float *m, const float *view) {      /* the matrix is view x spot */
    float d = view[0] * view[5] - view[4] * view[1], *to[3] = {s->x, s->y, s->at};
    if (d > -1e-12f && d < 1e-12f) return 0;
    for (int i = 0; i < 3; i++) {
        const float *from = m + (i == 2 ? 12 : i * 4); float a = from[0] - (i == 2 ? view[12] : 0), b = from[1] - (i == 2 ? view[13] : 0);
        to[i][0] = (a * view[5] - b * view[4]) / d / unit_x; to[i][1] = (b * view[0] - a * view[1]) / d / unit_y;
    }
    return 1;
}
static void write_spot(const Spot *s, float *m, const float *view) {
    const float *from[3] = {s->x, s->y, s->at};
    for (int i = 0; i < 3; i++) {
        float *to = m + (i == 2 ? 12 : i * 4), a = from[i][0] * unit_x, b = from[i][1] * unit_y;
        to[0] = view[0] * a + view[4] * b + (i == 2 ? view[12] : 0); to[1] = view[1] * a + view[5] * b + (i == 2 ? view[13] : 0);
    }
}
static float size_of(float steps) { return steps >= 0 ? 1 + 0.4f * steps : powf(0.8f, -steps); }              /* the game's own formula, and smaller and smaller below 0 */
static float stretch_of(float steps) { return steps >= -3 ? 0.64f + 0.12f * steps : 0.28f * powf(0.8f, -3 - steps); }

/* everything about a point: the picture's own place, or the eye it belongs to */
static void change(Spot *s, const float about[2], float size, float stretch, float turn, float across, float down) {
    float at[2] = {(s->at[0] - about[0]) * size, (s->at[1] - about[1]) * size * stretch}, a = cosf(turn), b = sinf(turn), *all[3] = {s->x, s->y, at};
    for (int i = 0; i < 2; i++) { s->x[i] *= size; s->y[i] *= size * stretch; }
    for (int i = 0; i < 3; i++) { float x = all[i][0], y = all[i][1]; all[i][0] = x * a - y * b; all[i][1] = x * b + y * a; }
    s->at[0] = about[0] + at[0] + across; s->at[1] = about[1] + at[1] + down;
}
static int sum(const Extras *e, int part, int prop, int side) { return steps(e, part, prop, BOTH) + (side ? steps(e, part, prop, side) : 0); }
static float base(const Known *k, int part, int prop) { int at = limit[part][prop - SIZE].at; return at ? k->look[at] : 0; }
/* how much bigger, more steps than the look has. Lashes, lids and highlights count from a middle that depends on the eye: there each step is a tenth */
static float grown(const Known *k, int part, int more) {
    if (part >= HIGHLIGHT) return powf(1.1f, (float)more);
    float from = base(k, part, SIZE);
    return size_of(from + (float)more) / size_of(from);
}
static float stretched(const Known *k, int part, int more) {
    if (part >= HIGHLIGHT) return powf(1.1f, (float)more);
    float from = limit[part][STRETCH - SIZE].at ? base(k, part, STRETCH) : 3;
    return stretch_of(from + (float)more) / stretch_of(from);
}
static const float turn_step = 11.25f * 3.14159265f / 180;

static void own_changes(Spot *s, const Known *k, const Extras *e, int part, int side, const float about[2]) {
    int out = side == LEFT ? -1 : 1, turn = side ? -out : part == MOUTH ? 1 : -1;      /* out: away from the middle, or to the right */
    float across = part == HIGHLIGHT ? -1 : 1, down = step_y;
    if (part == MOLE) across = 2;
    if (part >= HIGHLIGHT) { float bit = 0.04f * 5.34375f * size_of(k->look[limit[EYES][0].at]) / unit_x; across *= bit; down = bit; }      /* these go in parts of the eye */
    change(s, about, grown(k, part, sum(e, part, SIZE, side)), stretched(k, part, sum(e, part, STRETCH, side)),
           (float)(turn * sum(e, part, TURN, side)) * turn_step, (float)(out * sum(e, part, ACROSS, side)) * across, (float)sum(e, part, HEIGHT, side) * down);
}

/* When only the id, name, height or gender of a Mii changed, the game keeps the finished face. The extras hang on the name, so for
   new extras we make the old look differ somewhere else, too (its face shape; it gets replaced right after this). */
static void on_model_check(LtdCtx *c, void *user) {
    uint64_t model = c->x[0], old = model + 8;
    (void)user;
    if (ltd_read8(model + 344) && extras_of(old) != extras_of(model + 176)) ltd_write8(old + 44, ltd_read8(model + 176 + 44) ^ 1);
    model_check(c);
}
static void on_face_new(LtdCtx *c, void *user) { uint64_t face = c->x[0], look = c->x[6]; (void)user; remember(faces, face, look); face_new(c); }

static void on_part_place(LtdCtx *c, void *user) {
    static const struct { uint8_t part, side; } what[21] = {{MOUSTACHE, BOTH}, {MOUSTACHE, BOTH}, {MOUTH, BOTH}, {MOUTH, BOTH}, {EYEBROWS, LEFT}, {EYEBROWS, RIGHT}, {HIGHLIGHT, LEFT}, {HIGHLIGHT, RIGHT},
        {UPPER_LASHES, LEFT}, {UPPER_LASHES, RIGHT}, {LOWER_LASHES, LEFT}, {LOWER_LASHES, RIGHT}, {UPPER_LIDS, LEFT}, {UPPER_LIDS, RIGHT}, {LOWER_LIDS, LEFT}, {LOWER_LIDS, RIGHT},
        {EYES, LEFT}, {EYES, RIGHT}, {EYES, LEFT}, {EYES, RIGHT}, {MOLE, BOTH}};
    static const uint8_t colour_at[4] = {132, 136, 140, 144};    /* moustache, mouth, eyebrows, eyes; the line around the eye is at 148 */
    uint64_t face = c->x[0], result = c->x[1]; uint32_t picture = (uint32_t)c->x[3];
    (void)user;
    const Known *k = recall(faces, face); const Extras *e = k ? k->e : 0;
    if (!e || picture > 20) { part_place(c); return; }
    int part = what[picture].part, side = what[picture].side, rgb, line = -1;
    int at = part == MOUSTACHE ? 0 : part == MOUTH ? 1 : part == EYEBROWS ? 2 : part == EYES ? 3 : -1;
    uint32_t was = at >= 0 ? ltd_read32(face + colour_at[at]) : 0, line_was = ltd_read32(face + 148);
    if (at >= 0 && colour_of(e, part, COLOUR, side, &rgb)) ltd_write32(face + colour_at[at], code(rgb)); else at = -1;      /* only while this picture is asked for */
    if (part == EYES && colour_of(e, EYES, COLOUR_2, side, &rgb)) { line = 1; ltd_write32(face + 148, code(rgb)); }
    part_place(c);
    if (at >= 0) ltd_write32(face + colour_at[at], was);
    if (line > 0) ltd_write32(face + 148, line_was);
    if (!(c->x[0] & 1)) return;                                 /* nothing to paint */
    const float *view = (const float *)(uintptr_t)face; float *m = (float *)(uintptr_t)(result + 48); Spot s;
    if (!read_spot(&s, m, view)) return;
    if (part >= HIGHLIGHT) {                                    /* goes with its eye */
        float spacing = k->look[limit[EYES][ACROSS - SIZE].at], eye[2] = {32 / unit_x + (side == LEFT ? -spacing : spacing), (18.451525f + 1.0760943f * k->look[limit[EYES][HEIGHT - SIZE].at]) / unit_y};
        own_changes(&s, k, e, EYES, side, eye);
    }
    float own[2] = {s.at[0], s.at[1]};
    own_changes(&s, k, e, part, side, own);
    write_spot(&s, m, view);
}

/* ---------------------------------------------------------------- nose, glasses, ears */
static void on_head_new(LtdCtx *c, void *user) { uint64_t head = c->x[0], look = c->x[5]; (void)user; remember(heads, head, look); head_new(c); }

static void on_head_place(LtdCtx *c, void *user) {
    uint64_t head = c->x[0]; uint32_t which = (uint32_t)c->x[1]; float *at = (float *)(uintptr_t)c->x[2], *turn = (float *)(uintptr_t)c->x[3], *size = (float *)(uintptr_t)c->x[4];
    (void)user;
    head_place(c);
    int part = which == 1 ? GLASSES : which == 5 || which == 6 ? NOSE : which == 7 || which == 8 ? EARS : -1;
    if (part < 0) return;
    const Known *k = recall(heads, head); const Extras *e = k ? k->e : 0;
    if (!e) return;
    int side = part != EARS ? BOTH : which == 7 ? LEFT : RIGHT, out = side == LEFT ? -1 : 1;
    float step = 0.015f * ltd_readf(head + 9428 + 32), f = grown(k, part, sum(e, part, SIZE, side)), g = stretched(k, part, sum(e, part, STRETCH, side));
    at[0] += step * (float)(out * sum(e, part, ACROSS, side)); at[1] -= step * (float)sum(e, part, HEIGHT, side);
    size[0] *= f; size[1] *= f * g; size[2] *= f;
    float t = (float)(out * sum(e, part, TURN, side)) * turn_step / 2;
    if (t != 0) {
        float a = cosf(t), b = sinf(t), q[4] = {turn[0], turn[1], turn[2], turn[3]};
        turn[0] = a * q[0] - b * q[1]; turn[1] = a * q[1] + b * q[0]; turn[2] = a * q[2] + b * q[3]; turn[3] = a * q[3] - b * q[2];
    }
}

int draw_init(const LtdApi *a) {
    int ok = 1;
    api = a;
    for (int i = 0; i < 4; i++) ok &= a->hook_import(lookup[i].symbol, on_lookup, &lookup[i], &lookup[i].orig);
    return ok & a->hook(MODEL_CHECK, on_model_check, 0, &model_check) & a->hook(FACE_NEW, on_face_new, 0, &face_new) & a->hook(PART_PLACE, on_part_place, 0, &part_place) & a->hook(HEAD_NEW, on_head_new, 0, &head_new)
        & a->hook(HEAD_PLACE, on_head_place, 0, &head_place) & a->hook(COLOURS_NEW, on_colours_new, 0, &colours_new) & a->hook(BEARD_COLOUR, on_beard_colour, 0, &beard_colour);
}
