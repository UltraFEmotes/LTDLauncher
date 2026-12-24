/* What a Mii has beyond the game's limits.
 *
 * The game checks every number of a look and refuses a Mii when one is too high, so more cannot be written there. But each look has
 * an inner name of ten letters that is shown nowhere ("no name" for all of them; the name you gave is somewhere else). It holds a
 * ticket: "FM" and a number, FM5d1c03fe. The number leads to a line in free-mii-parts.txt in the island's folder, e.g.
 *
 *   5d1c03fe eyes.height=-5 eyes.left.colour=#FF0000 mouth.size=3
 *
 * The number is made from the line's words. The same words always get the same number, a line never changes, and a new choice is a
 * new line. So everything the game does with looks (copy them, keep them for Undo, save them) works with the ticket, too. Without
 * this mod the game does not see any of it: the Mii has the nearest normal look, and gets its extras back with the mod. */
#include "parts.h"
#define FILE_NAME "free-mii-parts.txt"

static const LtdApi *api;
static const char *const part_names[PARTS] = {"face", "hair", "eyes", "eyebrows", "nose", "mouth", "beard", "moustache", "glasses", "mole", "ears", "front_hair", "back_hair",
    "highlight", "upper_lashes", "lower_lashes", "upper_lids", "lower_lids", "makeup_lower", "makeup_upper", "short_beard", "wrinkles_lower", "wrinkles_upper"};
static const char *const prop_names[PROPS] = {"type", "colour", "size", "stretch", "rotation", "spacing", "height", "", "", "colour2"};
static const char *const side_names[3] = {"", ".left", ".right"};

const Limit limit[PARTS][5] = {
    /*                  size          stretch       turn          across        height */
    [EYES]          = {{80, 0, 7},   {81, 0, 6},   {82, 0, 7},   {83, 0, 12},  {84, 0, 18}},
    [EYEBROWS]      = {{118, 0, 8},  {119, 0, 6},  {120, 0, 11}, {121, 0, 14}, {122, 3, 18}},
    [NOSE]          = {{124, 0, 8},  {0},          {0},          {0},          {125, 0, 18}},
    [MOUTH]         = {{128, 0, 8},  {129, 0, 6},  {130, 0, 31}, {0},          {131, 0, 18}},
    [MOUSTACHE]     = {{138, 0, 8},  {139, 0, 4},  {0},          {0},          {140, 0, 16}},
    [GLASSES]       = {{143, 0, 7},  {144, 0, 6},  {0},          {0},          {145, 0, 20}},
    [MOLE]          = {{148, 0, 8},  {0},          {0},          {149, 0, 16}, {150, 0, 30}},
    [EARS]          = {{76, 0, 4},   {0},          {0},          {0},          {77, 0, 7}},
    [HIGHLIGHT]     = {{87, 0, 14},  {88, 0, 6},   {89, 0, 31},  {90, 0, 32},  {91, 0, 32}},
    [UPPER_LASHES]  = {{93, 0, 14},  {94, 0, 6},   {95, 0, 31},  {96, 0, 31},  {97, 0, 31}},
    [LOWER_LASHES]  = {{99, 0, 14},  {100, 0, 6},  {101, 0, 31}, {102, 0, 31}, {103, 0, 31}},
    [UPPER_LIDS]    = {{105, 0, 14}, {106, 0, 6},  {107, 0, 31}, {108, 0, 31}, {109, 0, 36}},
    [LOWER_LIDS]    = {{111, 0, 14}, {112, 0, 6},  {113, 0, 31}, {114, 0, 31}, {115, 0, 36}},
};

/* ---------------------------------------------------------------- all lists, by number */
enum { ROOM = 1 << 15, LONGEST = 200 };
static const Extras *volatile all[ROOM]; static int known; static LtdLock lock;

static uint32_t place_of(uint32_t id) {                         /* its place, or the free one where it would go */
    uint32_t i = id * 2654435761u >> 17;
    while (all[i] && all[i]->id != id) i = (i + 1) & (ROOM - 1);
    return i;
}
static const Extras *find(uint32_t id) { return all[place_of(id)]; }
static int same(const Extras *a, const Extra *list, int n) {
    if (a->count != n) return 0;
    for (int i = 0; i < n; i++) if (a->list[i].part != list[i].part || a->list[i].prop != list[i].prop || a->list[i].side != list[i].side || a->list[i].value != list[i].value) return 0;
    return 1;
}
/* finds the list, or adds it; *new_one says which */
static const Extras *add(const Extra *list, int n, uint32_t id, int *new_one) {
    *new_one = 0;
    if (!id) {
        id = 2166136261u;
        for (int i = 0; i < n; i++) { uint32_t v[2] = {(uint32_t)(list[i].part << 16 | list[i].prop << 8 | list[i].side), (uint32_t)list[i].value}; for (int k = 0; k < 8; k++) id = (id ^ (v[k / 4] >> k % 4 * 8 & 255)) * 16777619u; }
        while (!id || (find(id) && !same(find(id), list, n))) id++;
    }
    const Extras *old = find(id);
    if (old) return old;
    if (known > ROOM * 3 / 4) { api->log("[Free Mii Parts] too many lists"); return 0; }
    Extras *e = malloc(sizeof *e + (size_t)n * sizeof(Extra));
    if (!e) return 0;
    e->id = id; e->count = n; memcpy(e->list, list, (size_t)n * sizeof(Extra));
    ltd_lock(&lock);
    uint32_t i = place_of(id);
    __sync_synchronize();                                       /* other threads read this without the lock: first the list, then its place */
    all[i] = e; known++;
    ltd_unlock(&lock);
    *new_one = 1;
    return e;
}

/* ---------------------------------------------------------------- as text */
static int write_line(const Extras *e, char *out, int size) {
    int n = api->format(out, (size_t)size, "%08x", e->id);
    for (int i = 0; i < e->count && n < size - 60; i++) {
        const Extra *x = &e->list[i];
        n += api->format(out + n, (size_t)(size - n), x->prop == COLOUR || x->prop == COLOUR_2 ? " %s%s.%s=#%06X" : " %s%s.%s=%d", part_names[x->part], side_names[x->side], prop_names[x->prop], (int)x->value);
    }
    n += api->format(out + n, (size_t)(size - n), "\n");
    return n;
}
static int which(const char *s, size_t n, const char *const *names, int count) {
    for (int i = 0; i < count; i++) if (strlen(names[i]) == n && n && !strncmp(names[i], s, n)) return i;
    return -1;
}
static int read_word(const char *w, Extra *x) {                 /* eyes.left.colour=#FF0000 */
    const char *is = strchr(w, '='), *dot = strchr(w, '.');
    if (!is || !dot || dot > is) return 0;
    int part = which(w, (size_t)(dot - w), part_names, PARTS), side = BOTH;
    if (!strncmp(dot, ".left.", 6)) { side = LEFT; dot += 5; } else if (!strncmp(dot, ".right.", 7)) { side = RIGHT; dot += 6; }
    int prop = which(dot + 1, (size_t)(is - dot - 1), prop_names, PROPS);
    if (part < 0 || prop < COLOUR) return 0;
    int colour = prop == COLOUR || prop == COLOUR_2, value = (int)strtol(is + 1 + (is[1] == '#'), 0, colour ? 16 : 10);
    if (colour ? value < 0 || value > 0xffffff : value < -MOST || value > MOST) return 0;
    *x = (Extra){(uint8_t)part, (uint8_t)prop, (uint8_t)side, value};
    return 1;
}

static const char no_name[] = "no name";
static uint32_t ticket(const uint8_t *name) {                   /* FM5d1c03fe, two bytes a letter; 0: another name */
    uint32_t id = 0;
    if (name[0] != 'F' || name[1] || name[2] != 'M' || name[3]) return 0;
    for (int i = 4; i < 20; i += 2) {
        int c = name[i], v = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
        if (v < 0 || name[i + 1]) return 0;
        id = id << 4 | (uint32_t)v;
    }
    return id;
}
static void set_name(uint64_t look, const char *name) {
    size_t n = strlen(name);
    for (size_t i = 0; i < 11; i++) ltd_write16(look + INNER_NAME + 2 * i, i < n ? (uint8_t)name[i] : 0);        /* behind its end all is 0, else the game refuses the Mii */
}

/* Every press of a button in the editor makes a list. When there are many, those that no saved Mii has are thrown away. */
static void clean(void) {
    static const char *const saves[] = {"save/Mii.sav", "save/Player.sav", "save/Map.sav"};
    enum { BIG = 8 << 20 };
    uint8_t *used = calloc(ROOM, 1); char *save = malloc(BIG);
    int read = 0, kept = 0;
    for (int k = 0; used && save && k < 3; k++) {
        int n = ltd_read_island_file(api, saves[k], save, BIG);
        if (n <= 0) continue;
        if (k == 0) read = 1;
        for (int i = 0; i + 20 <= n; i++) if (save[i] == 'F' && save[i + 2] == 'M') { uint32_t id = ticket((const uint8_t *)save + i); if (id) used[place_of(id)] = 1; }
    }
    if (read) {
        FILE *f = ltd_open_island_file(api, FILE_NAME, "wb");
        for (int s = 0; f && s < ROOM; s++) if (all[s] && used[s]) { char line[LONGEST * 40]; int n = write_line(all[s], line, sizeof line); fwrite(line, 1, (size_t)n, f); kept++; }
        if (f) fclose(f);
        api->log("[Free Mii Parts] cleaned up: %d of %d lists are in use", kept, known);
    }
    free(used); free(save);
}
void extras_load(const LtdApi *a) {
    enum { BIG = 4 << 20 };
    api = a;
    char *text = malloc(BIG);
    int n = text ? ltd_read_island_file(api, FILE_NAME, text, BIG) : -1;
    for (char *line = n > 0 ? strtok(text, "\r\n") : 0, *next; line; line = next) {
        next = strtok(0, "\r\n");
        Extra list[LONGEST]; int count = 0, new_one; char *w = line;
        uint32_t id = (uint32_t)strtoul(line, &w, 16);
        while (*w && count < LONGEST) {
            while (*w == ' ') w++;
            char *end = w + strcspn(w, " "), was = *end;
            *end = 0;
            if (*w && read_word(w, &list[count])) count++;
            else if (*w) api->log("[Free Mii Parts] %s: what is \"%s\"?", FILE_NAME, w);
            w = end + (was != 0);
        }
        if (id && count) add(list, count, id, &new_one);
    }
    free(text);
    api->log("[Free Mii Parts] %d list(s)", known);
    if (known > 3000) clean();
}

/* ---------------------------------------------------------------- a look's list */
const Extras *extras_of(uint64_t look) {
    uint32_t id = look ? ticket((const uint8_t *)(uintptr_t)(look + INNER_NAME)) : 0;
    return id ? find(id) : 0;
}
const Extra *extra(const Extras *e, int part, int prop, int side) {
    for (int i = 0; e && i < e->count; i++) if (e->list[i].part == part && e->list[i].prop == prop && e->list[i].side == side) return &e->list[i];
    return 0;
}
int steps(const Extras *e, int part, int prop, int side) { const Extra *x = extra(e, part, prop, side); return x ? x->value : 0; }
int colour_of(const Extras *e, int part, int prop, int side, int *rgb) {
    const Extra *x = side ? extra(e, part, prop, side) : 0;
    if (!x) x = extra(e, part, prop, BOTH);
    if (x) *rgb = x->value;
    return x != 0;
}
static void change(uint64_t look, int part, int prop, int side, int keep, int32_t value) {
    const Extras *e = extras_of(look); Extra list[LONGEST]; int n = 0, put = 0, new_one;
    for (int i = 0; e && i < e->count; i++) {                   /* in the order of part, prop, side */
        Extra x = e->list[i];
        int before = x.part != part ? x.part < part : x.prop != prop ? x.prop < prop : side >= 0 && x.side < side;
        if (!before && !put) { put = 1; if (keep && n < LONGEST) list[n++] = (Extra){(uint8_t)part, (uint8_t)prop, (uint8_t)side, value}; }
        if (x.part == part && x.prop == prop && (side < 0 || x.side == side)) continue;
        if (n < LONGEST) list[n++] = x;
    }
    if (!put && keep && n < LONGEST) list[n++] = (Extra){(uint8_t)part, (uint8_t)prop, (uint8_t)side, value};
    if (!n) { set_name(look, no_name); return; }
    e = add(list, n, 0, &new_one);
    if (!e) return;
    char name[12];
    api->format(name, sizeof name, "FM%08x", e->id);
    set_name(look, name);
    if (new_one) {
        char line[LONGEST * 40]; int size = write_line(e, line, sizeof line);
        FILE *f = ltd_open_island_file(api, FILE_NAME, "ab");
        if (f) { fwrite(line, 1, (size_t)size, f); fclose(f); }
    }
}
void extras_set(uint64_t look, int part, int prop, int side, int32_t value) { change(look, part, prop, side, value || prop == COLOUR || prop == COLOUR_2, value); }
void extras_drop(uint64_t look, int part, int prop, int side) { if (extras_of(look)) change(look, part, prop, side, 0, 0); }
