/* LTDSDK example code mod: more genders and pronouns to choose from. Game 1.0.0.
 *
 * Every line of settings.txt is one more button in the game's own screens: genders in the Mii editor and on its Dating Preferences
 * page, pronouns in the Mii editor and in Mii Menu > Lingo > Pronouns. They are added under the game's own, which work as before. The
 * buttons are copies in the menus' layouts (recipe.json, "layout clone"); this code names them, remembers who chose them, puts the
 * words into the game's sentences and answers the game when it asks whether two Miis could fall in love. Who chose what is in
 * genders-and-pronouns.txt in the island's folder, by the Mii's own number.
 *
 * In the save, such a Mii has the game's gender that settings.txt names, and he (for "xe is") or they (for "xe are"): the island
 * works without the mod too. */
#include "ltdmod.h"

/* sentences and labels */
#define PRONOUN_OF_MII 0x71006f4f00ull   /* x0 = a Mii (its stamp and place in the list); returns 0 he, 1 she, 2 they */
#define PRONOUN_WORD   0x7101e77480ull   /* x0 = that (3 and 4: several Miis), x1 = the case; writes {UTF-16 text, length, ...} to x8 */
#define MESSAGE        0x71005ef6e4ull   /* a message by its label (x1) */
#define SCREEN_LABEL   0x710231e360ull   /* the same for a screen (x0) */
#define MII_LIST       0x71032cb268ull
#define MII_NAME       0x3c              /* in the Mii's data: UTF-16, up to 32 letters */
#define MII_ID         0x1548            /* 16 bytes, never two the same */
/* buttons */
#define SET_TEXT       0x71006eb968ull   /* screen, 0, text pane, label, 0 */
#define BUTTON_TEXT    0x7100958c5cull   /* a button's layout, text pane, message, 1, 0 */
#define FIND_PANE      0x710231595cull   /* layout, name */
#define FIND_BUTTON    0x7100864e8cull   /* screen, name, part */
#define GET_BUTTON     0x7100833184ull   /* screen, number */
#define TICK           0x7100865fa8ull   /* button, on or off */
#define POINT_AT       0x710231e644ull   /* screen, number, 0 */
#define POINT_NOW      0x71008a8cf8ull   /* screen, number */
#define WAS_PRESSED    0x710215b888ull   /* screen, number */
/* Mii Menu > Lingo > Pronouns */
#define LINGO_NEW      0x710093b460ull   /* makes room for its buttons... */
#define LIST_ROOM      0x71007df154ull   /* ...here: x0 = a list, x1 = for how many */
#define LINGO_FILL     0x710093b664ull   /* names the three buttons and gives them their text */
#define ADD_BUTTON     0x7100884898ull   /* screen, part, button, number */
#define LINGO_OPEN     0x710207e87cull   /* screen, Mii: ticks what the Mii has */
#define TICK_AND_POINT 0x710207ea30ull   /* screen, number */
#define LINGO_ON       0x710207ee34ull   /* screen, button: takes the tick off the others */
#define LINGO_PRESSED  0x710207eeccull   /* screen, button: keeps the number and closes the screen */
/* the Mii editor */
#define EDITOR         0x71039013e0ull   /* +0x98: which resident, 0 to 69 (more: a new Mii); +0xa8: the draft; +0xd9: one thing is edited, not step by step */
#define EDITED_MII     0x71039013f0ull   /* the Mii that is shown there: a stand-in, with the resident's id at +0x2c */
#define DRAFT_NAME     0x100
#define DRAFT_CLEAR    0x7101ad6174ull
#define DRAFT_TO_NEW   0x7101b384a4ull   /* x1 = the draft: a new Mii is made of it */
#define GENDER_NEW     0x7101b115c0ull   /* a page: +8 its screen, +0x10 its part, +0x28 what is chosen */
#define GENDER_TICKS   0x7101b11798ull   /* page, what is chosen */
#define GENDER_OPEN    0x7101b119ccull
#define GENDER_ON      0x7101b11c50ull   /* page, button */
#define PRONOUN_NEW    0x7101b18d40ull
#define PRONOUN_TICKS  0x7101b18e2cull
#define PRONOUN_OPEN   0x7101b18ee4ull
#define PRONOUN_ON     0x7101b191c4ull
#define DATES_NEW      0x7101b16448ull   /* the Dating Preferences page */
#define DATES_TICKS    0x7101b16534ull   /* page, a bit for each of the game's genders */
#define DATES_READ     0x7101b165a4ull   /* page; returns those bits */
#define DATES_OPEN     0x7101b1661cull
#define CHECK_BOX      0x7101b0b064ull   /* screen, number: a button that can be ticked; +0x89: is it? */
#define SET_GENDER     0x7101ad6c80ull   /* draft, gender: OK was pressed */
#define SET_DATES      0x7101ad6cdcull   /* draft, bits */
#define SET_PRONOUN    0x7101ad71b8ull   /* draft, 0 to 2, or -1: none yet */
#define DRAFT_GENDER   0x1e8
#define DRAFT_DATES    0x1ec
#define DRAFT_PRONOUN  0x334
#define GO_TO_STEP     0x7101afc250ull   /* the editor's steps (+0x20: the step it is at, +0xbb1: one more step before it is done), number, 1: done with this one */
#define HAS_PRONOUNS   0x7101bdeca0ull   /* does the game's language have them? */
/* love */
#define RESIDENTS      0x71032cb258ull
#define COULD_LOVE     0x71005e1550ull   /* the numbers of two residents: would each date the other's gender? */
#define STILL_LIKED    0x7101be2e6cull   /* the editor asks before a love would end: +8 the new gender, x1 = the other one's number */
#define STILL_LIKES    0x7101be2f30ull   /* the same for new Dating Preferences: +8 the bits */

enum { NAME = 33, WORD = 25, MOST = 200, MORE = 3, GAMES = 3, UNSET = -1,
       GENDER_1 = 10014, GENDER_2 = 10017, PRONOUN_1 = 20081,                     /* the game's numbers for its first buttons */
       MY_GENDER_1 = 31000, MY_GENDER_2 = 31010, MY_PRONOUN = 31020, MY_DATES = 31030,
       GENDER_STEP = 7, BIRTHDAY_STEP = 8, PRONOUN_STEP = 11, DATES_STEP = 19, STYLE_STEP = 20,
       ASK = -1, OWN = 3, NOTHING = -2 };                                          /* a gender's pronouns, when they are not 0 he, 1 she, 2 they */
typedef struct { uint16_t word[4][WORD], label[2 * WORD + 2]; int base; } Set;     /* the words in the game's order: xe, xyr, xem, xyrs */
typedef struct { uint16_t label[WORD], own[WORD]; int base, pronouns; } Gender;  /* base: the game's, 0 male, 1 female, 2 nonbinary; own: the first word of one of our sets */
typedef struct { int count; struct { uint16_t label[WORD]; int yes; } box[2 * MORE]; } Dates;   /* Dating Preferences: our genders that were asked about */
typedef struct { uint8_t id[16]; int is_new; uint16_t name[NAME]; const Set *volatile set; const Gender *volatile gender; Set own_set; Gender own_gender; Dates dates; } Choice;
typedef struct { uint64_t text; uint32_t length, more; uint64_t rest[6]; } Message;

static const LtdApi *api;
static Set sets[MORE];
static Gender genders[MORE];
static Choice choices[MOST];
static int set_count, gender_count, choice_count;
static const Set *new_set;                              /* what is chosen for a Mii that is being made */
static const Gender *new_gender;
static Dates new_dates;
static const Gender *tapped;                            /* on the gender page, until OK */
static int picking, after = NOTHING, boxes[MORE];       /* is that page in use? the pronouns that go with what was chosen there; the dating page's ticks */
typedef struct { const uint8_t *id; const uint16_t *name; } Who;
static Who lingo_mii;                                    /* the Mii in Lingo > Pronouns */
static char text[MOST * 400];
static LtdCtx *volatile making;
static struct { LtdCtx *c; const Set *set; uint32_t kind; } last[64];               /* per game thread */
static LtdOrig orig_of, orig_word, orig_message, orig_lingo_new, orig_room, orig_fill, orig_lingo_open, orig_lingo_on, orig_lingo_pressed, orig_was_pressed,
               orig_clear, orig_to_new, orig_gender_new, orig_gender_ticks, orig_gender_open, orig_gender_on, orig_pronoun_new, orig_pronoun_ticks, orig_pronoun_open, orig_pronoun_on,
               orig_dates_new, orig_dates_ticks, orig_dates_read, orig_dates_open, orig_set_gender, orig_set_dates, orig_set_pronoun, orig_step, orig_love, orig_still_liked, orig_still_likes;
static const char *const GENDERS[GAMES] = {"male", "female", "nonbinary"}, *const PRONOUNS[GAMES] = {"he", "she", "they"};

/* ---- text ---- */
static void trim(const char **s, const char **end) {
    while (*s < *end && (**s == ' ' || **s == '\t')) ++*s;
    while (*end > *s && ((*end)[-1] == ' ' || (*end)[-1] == '\t' || (*end)[-1] == '\r')) --*end;
}

/* UTF-8 up to `end` as UTF-16, without the spaces around it; 0 when it is empty or too long */
static int wide(uint16_t *out, int size, const char *s, const char *end) {
    int n = 0;
    trim(&s, &end);
    while (s < end) {
        uint32_t ch = (uint8_t)*s++;
        int more = ch < 0x80 ? 0 : ch < 0xE0 ? 1 : ch < 0xF0 ? 2 : 3;
        if (more) ch &= 0x3F >> more;
        while (more-- && s < end) ch = ch << 6 | ((uint8_t)*s++ & 0x3F);
        if (n + (ch > 0xFFFF ? 2 : 1) >= size) return 0;
        if (ch > 0xFFFF) { out[n++] = (uint16_t)(0xD7C0 + (ch >> 10)); ch = 0xDC00 | (ch & 0x3FF); }
        out[n++] = (uint16_t)ch;
    }
    out[n] = 0;
    return n;
}

static int narrow(char *out, const uint16_t *s) {
    int n = 0;
    while (*s) {
        uint32_t ch = *s++;
        if ((ch & 0xFC00) == 0xD800 && (*s & 0xFC00) == 0xDC00) ch = 0x10000 + ((ch & 0x3FF) << 10) + (*s++ & 0x3FF);
        if (ch < 0x80) out[n++] = (char)ch;
        else {
            int more = ch < 0x800 ? 1 : ch < 0x10000 ? 2 : 3;
            out[n++] = (char)((0xF00 >> more & 0xFF) | ch >> (6 * more));
            while (more--) out[n++] = (char)(0x80 | (ch >> (6 * more) & 0x3F));
        }
    }
    return n;
}

static int length(const uint16_t *s) { int n = 0; while (s[n]) n++; return n; }

static int same(const uint16_t *a, const uint16_t *b) { while (*a && *a == *b) a++, b++; return *a == *b; }

static uint16_t capital(uint16_t c) { return (c >= 'a' && c <= 'z') || (c >= 0xE0 && c <= 0xFE && c != 0xF7) ? (uint16_t)(c - 32) : c; }

/* is the text exactly this word? */
static int is(const char *s, const char *end, const char *word) {
    trim(&s, &end);
    return (size_t)(end - s) == strlen(word) && !strncmp(s, word, (size_t)(end - s));
}

/* "xe, xem, xyr, xyrs, is" (or are; is when it is left out) */
static int read_set(Set *to, const char *s, const char *end) {
    static const int place[4] = {0, 2, 1, 3};
    for (int i = 0; i < 4; i++) {
        const char *q = s;
        while (s < end && *s != ',') s++;
        if (!wide(to->word[place[i]], WORD, q, s)) return 0;
        if (s < end) s++;
        else if (i < 3) return 0;
    }
    to->base = is(s, end, "are") ? 2 : 0;
    int n = 0;
    for (int i = 0; i < 2; i++) {                       /* Xe/Xem; It/Its when the first two are the same */
        const uint16_t *w = to->word[!i ? 0 : same(to->word[0], to->word[2]) ? 1 : 2];
        if (i) to->label[n++] = '/';
        for (int k = 0; w[k]; k++) to->label[n++] = k ? w[k] : capital(w[k]);
    }
    to->label[n] = 0;
    return 1;
}

/* "Genderfluid = nonbinary", and maybe its pronouns: ", ask", ", she" or ", xe" */
static int read_gender(Gender *to, const char *s, const char *end) {
    const char *q = s, *r;
    while (q < end && *q != '=') q++;
    if (q == end || !wide(to->label, WORD, s, q)) return 0;
    for (r = ++q; r < end && *r != ','; ) r++;
    for (to->base = 0; to->base < GAMES && !is(q, r, GENDERS[to->base]); ) to->base++;
    if (to->base == GAMES) return 0;
    to->pronouns = to->base == 2 ? ASK : to->base;       /* like the game's own */
    if (r == end) return 1;
    if (!wide(to->own, WORD, ++r, end)) return 0;
    if (is(r, end, "ask")) { to->pronouns = ASK; return 1; }
    for (to->pronouns = 0; to->pronouns < GAMES && !is(r, end, PRONOUNS[to->pronouns]); ) to->pronouns++;
    return 1;                                           /* (GAMES is OWN) */
}

/* "Genderfluid = yes, Demigirl = no" */
static int read_dates(Dates *to, const char *s, const char *end) {
    for (to->count = 0; s < end && to->count < 2 * MORE; to->count++) {
        const char *q = s, *r;
        while (q < end && *q != '=') q++;
        for (r = q; r < end && *r != ','; ) r++;
        if (q == end || !wide(to->box[to->count].label, WORD, s, q)) return 0;
        to->box[to->count].yes = is(q + 1, r, "yes");
        s = r + 1;
    }
    return to->count > 0;
}

static int read_id(Choice *to, const char *s, const char *end) {
    trim(&s, &end);
    if (is(s, end, "new")) { to->is_new = 1; return 1; }
    if (end - s != 32) return 0;
    for (int i = 0; i < 32; i++) {
        int c = s[i], v = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
        if (v < 0) return 0;
        to->id[i / 2] = (uint8_t)(to->id[i / 2] << 4 | v);
    }
    return 1;
}

/* settings.txt: "gender: ..." and "pronouns: ..."; the island's file: the Mii's number and a colon before that, its name after a # */
static void read_lines(const char *file, int island) {
    char *t = text;
    int n = island ? ltd_read_island_file(api, file, text, sizeof text) : ltd_read_mod_file(api, file, text, sizeof text);
    if (n < 0) return;
    if (n >= 3 && memcmp(t, "\xEF\xBB\xBF", 3) == 0) t += 3;
    for (int number = 1; *t; number++) {
        char *newline = strchr(t, '\n'), *line = newline ? newline : t + strlen(t), *end = t;
        const char *s = t, *e;
        while (end < line && *end != '#') end++;
        e = end;
        trim(&s, &e);
        if (s < e) {
            Choice who;
            const char *q = s;
            int ok = 1;
            if (island) {
                memset(&who, 0, sizeof who);
                while (q < e && *q != ':') q++;
                ok = q < e && read_id(&who, s, q) && end < line && wide(who.name, NAME, end + 1, line);
                s = q < e ? ++q : e;
            }
            while (q < e && *q != ':') q++;
            if (ok && q < e) {
                int g = is(s, q, "gender"), p = is(s, q, "pronouns"), d = is(s, q, "dates");
                if (!island) ok = (g && gender_count < MORE && read_gender(&genders[gender_count], q + 1, e) && ++gender_count)
                               || (p && set_count < MORE && read_set(&sets[set_count], q + 1, e) && ++set_count);
                else {
                    int i = 0;
                    while (i < choice_count && !(who.is_new ? choices[i].is_new && same(choices[i].name, who.name) : !choices[i].is_new && !memcmp(choices[i].id, who.id, 16))) i++;
                    ok = i < MOST;
                    if (ok && i == choice_count) choices[choice_count++] = who;
                    if (ok && g) { ok = read_gender(&choices[i].own_gender, q + 1, e); choices[i].gender = ok ? &choices[i].own_gender : 0; }
                    else if (ok && p) { ok = read_set(&choices[i].own_set, q + 1, e); choices[i].set = ok ? &choices[i].own_set : 0; }
                    else ok = ok && d && read_dates(&choices[i].dates, q + 1, e);
                }
            } else ok = 0;
            if (!ok) api->log("[Genders] %s, line %d is not used", file, number);
        }
        t = newline ? newline + 1 : line;
    }
}

static void save_choices(void) {
    int n = 0;
    for (int i = 0; i < choice_count; i++) {
        const Choice *o = &choices[i];
        for (int what = 0; what < 3; what++) {
            if (what == 0 ? !o->gender : what == 1 ? !o->set : !o->dates.count) continue;
            if (n > (int)sizeof text - 900) break;
            if (o->is_new) n += api->format(text + n, 8, "new");
            else for (int k = 0; k < 16; k++) n += api->format(text + n, 4, "%02x", o->id[k]);
            if (what == 2) {
                n += api->format(text + n, 16, ": dates: ");
                for (int k = 0; k < o->dates.count; k++) { n += narrow(text + n, o->dates.box[k].label); n += api->format(text + n, 16, " = %s%s", o->dates.box[k].yes ? "yes" : "no", k < o->dates.count - 1 ? ", " : ""); }
            } else if (what) {
                static const int place[4] = {0, 2, 1, 3};
                n += api->format(text + n, 16, ": pronouns");
                for (int k = 0; k < 4; k++) { text[n++] = k ? ',' : ':'; text[n++] = ' '; n += narrow(text + n, o->set->word[place[k]]); }
                n += api->format(text + n, 8, ", %s", o->set->base ? "are" : "is");
            } else {
                n += api->format(text + n, 16, ": gender: ");
                n += narrow(text + n, o->gender->label);
                n += api->format(text + n, 16, " = %s", GENDERS[o->gender->base]);
            }
            n += api->format(text + n, 8, "  # ");
            n += narrow(text + n, o->name);
            text[n++] = '\n';
        }
    }
    if (ltd_write_island_file(api, "genders-and-pronouns.txt", text, n) != n) api->log("[Genders] could not save genders-and-pronouns.txt");
}

/* ---- which Mii, which words ---- */
/* a part of the Mii's data (0x88: who it is; 0xac: what it is like), 0 when it is gone */
static uint64_t mii_part(uint64_t mii, int part) {
    uint32_t stamp = ltd_read32(mii);
    int32_t place = (int32_t)ltd_read32(mii + 4);
    uint64_t list = ltd_read64(ltd_read64(MII_LIST)), items = ltd_read64(list + 8);
    if (place < 0 || !items || (uint32_t)place >= ltd_read32(list)) return 0;
    items += 16 * (uint64_t)place;
    uint64_t object = ltd_read32(items + 4) == stamp ? ltd_read64(items + 8) : 0;
    int32_t to_data = object ? (int32_t)ltd_read32(object + (uint64_t)part) : 0;
    return to_data ? object + (uint64_t)part + (uint64_t)(int64_t)to_data : 0;
}

/* resident 0 to 69 */
static uint64_t resident(uint32_t number) {
    uint64_t list = number < 70 ? ltd_read64(ltd_read64(ltd_read64(RESIDENTS)) + 0x19a8d8) : 0, object = list ? ltd_read64(list + 0x28 + 8 * (uint64_t)number) : 0;
    return object ? object + 0x400 : 0;
}

static void copy_name(uint16_t *to, const uint16_t *from) {
    int n = 0;
    for (; n < NAME - 1 && from[n]; n++) to[n] = from[n];
    to[n] = 0;
}

static Who who_is(uint64_t mii) {
    uint64_t data = mii_part(mii, 0x88);
    Who w = {data ? (const uint8_t *)(uintptr_t)(data + MII_ID) : 0, data ? (const uint16_t *)(uintptr_t)(data + MII_NAME) : 0};
    static const uint8_t nobody[16];
    if (w.id && !memcmp(w.id, nobody, 16)) w.id = 0;
    return w;
}

/* what is remembered of a Mii; a Mii that was just made is found by its name, once */
static Choice *choice_of(Who w, int make) {
    const uint8_t *id = w.id;
    const uint16_t *name = w.name;
    if (!id) return 0;
    for (int i = 0; i < choice_count; i++) if (!choices[i].is_new && !memcmp(choices[i].id, id, 16)) return &choices[i];
    for (int i = 0; i < choice_count; i++) if (choices[i].is_new && same(choices[i].name, name)) {
        memcpy(choices[i].id, id, 16);
        choices[i].is_new = 0;
        save_choices();
        return &choices[i];
    }
    if (!make || choice_count == MOST) return 0;
    Choice *o = &choices[choice_count];
    memset(o, 0, sizeof *o);
    memcpy(o->id, id, 16);
    copy_name(o->name, name);
    choice_count++;
    return o;
}

static void remember(Who w, const Set *set, const Gender *gender, int what) {
    Choice *o = choice_of(w, what ? set != 0 : gender != 0);
    if (!o) return;
    copy_name(o->name, w.name);
    if (what) o->set = set;
    else o->gender = gender;
    save_choices();
}

static int slot(LtdCtx *c) { return (int)(((uintptr_t)c >> 6) & 63); }

static void on_mii(LtdCtx *c, void *user) {
    const Choice *found = choice_of(who_is(c->x[0]), 0);
    int i = slot(c);
    (void)user;
    orig_of(c);
    last[i].c = c;
    last[i].set = found ? found->set : 0;
    last[i].kind = (uint32_t)c->x[0];
}

static void answer(uint64_t result, const uint16_t *word) {
    if (!ltd_read64(result)) return;
    ltd_write64(result, (uint64_t)(uintptr_t)word);
    ltd_write32(result + 8, (uint32_t)length(word));
}

static void on_word(LtdCtx *c, void *user) {
    int i = slot(c);
    uint32_t kind = ltd_read32(c->x[0]), which = ltd_read32(c->x[1]);
    uint64_t result = c->x[8];
    (void)user;
    orig_word(c);
    if (which < 4 && kind < GAMES && last[i].c == c && last[i].kind == kind && last[i].set) answer(result, last[i].set->word[which]);
}

/* the resident in the editor; nobody for a new Mii */
static Who edited(void) {
    uint64_t e = ltd_read64(EDITOR), p = ltd_read64(EDITED_MII), draft = e ? ltd_read64(e + 0xa8) : 0;
    Who w = {0, 0};
    if (p && draft && ltd_read32(e + 0x98) < 70 && ltd_read64(draft + DRAFT_NAME)) {
        w.id = (const uint8_t *)(uintptr_t)(p + 0x2c);
        w.name = (const uint16_t *)(uintptr_t)ltd_read64(draft + DRAFT_NAME);
    }
    return w;
}

static const Set *edited_set(void) { Who w = edited(); const Choice *o = choice_of(w, 0); return w.id ? o ? o->set : 0 : new_set; }
static const Gender *edited_gender(void) { Who w = edited(); const Choice *o = choice_of(w, 0); return w.id ? o ? o->gender : 0 : new_gender; }
static const Dates *edited_dates(void) { Who w = edited(); const Choice *o = choice_of(w, 0); return w.id ? o ? &o->dates : 0 : &new_dates; }
static uint64_t edited_draft(void) { uint64_t e = ltd_read64(EDITOR); return e ? ltd_read64(e + 0xa8) : 0; }

/* the button that belongs to it: its place in settings.txt, or UNSET */
static int place_of_set(const Set *s) {
    for (int i = 0; s && i < set_count; i++) {
        int k = 0;
        while (k < 4 && same(s->word[k], sets[i].word[k])) k++;
        if (k == 4) return i;
    }
    return UNSET;
}

static int place_of_gender(const Gender *g) {
    for (int i = 0; g && i < gender_count; i++) if (same(g->label, genders[i].label)) return i;
    return UNSET;
}

/* the settings' gender that the Mii in the editor has, 0 when it has one of the game's */
static const Gender *settings_gender(void) {
    uint64_t draft = edited_draft();
    const Gender *g = edited_gender();
    int i = place_of_gender(g);
    return i >= 0 && draft && (int)ltd_read32(draft + DRAFT_GENDER) == g->base ? &genders[i] : 0;
}

/* the pronouns that a gender is linked to: 0 to 2, and our set when it is one of ours; or ASK */
static int linked(const Gender *g, const Set **set) {
    *set = 0;
    for (int i = 0; i < set_count && g->pronouns == OWN; i++) if (same(sets[i].word[0], g->own)) { *set = &sets[i]; return sets[i].base; }
    return g->pronouns == OWN ? g->base == 2 ? ASK : g->base : g->pronouns;
}

/* ---- love ---- */
/* does somebody with these Dating Preferences date this gender of ours? It goes by the game's box until ours was seen */
static int dates(const Dates *d, const Gender *g, uint32_t bits) {
    for (int i = 0; d && i < d->count; i++) if (same(d->box[i].label, g->label)) return d->box[i].yes;
    return (int)(bits >> g->base & 1);
}

typedef struct { const Gender *gender; const Dates *dates; int base; uint32_t bits; } Heart;

static int heart_of(uint32_t number, Heart *to) {
    uint64_t mii = resident(number), like = mii ? mii_part(mii, 0xac) : 0;
    if (!like) return 0;
    const Choice *o = choice_of(who_is(mii), 0);
    to->base = (int)ltd_read32(like + 0x540);
    to->bits = ltd_read8(like + 0x648);
    to->gender = o && o->gender && o->gender->base == to->base ? o->gender : 0;
    to->dates = o ? &o->dates : 0;
    return to->base >= 0 && to->base < GAMES;
}

static int would_date(const Heart *a, const Heart *b) { return b->gender ? dates(a->dates, b->gender, a->bits) : (int)(a->bits >> b->base & 1); }

static void on_love(LtdCtx *c, void *user) {
    Heart a, b;
    (void)user;
    if (heart_of(ltd_read32(c->x[0]), &a) && heart_of(ltd_read32(c->x[1]), &b) && (a.gender || b.gender)) c->x[0] = (uint64_t)(would_date(&a, &b) && would_date(&b, &a));
    else orig_love(c);
}

static void on_still_liked(LtdCtx *c, void *user) {
    Heart other;
    (void)user;
    if (tapped && (int)ltd_read32(c->x[0] + 8) == tapped->base && heart_of(ltd_read32(c->x[1]), &other)) c->x[0] = (uint64_t)dates(other.dates, tapped, other.bits);
    else orig_still_liked(c);
}

static void on_still_likes(LtdCtx *c, void *user) {
    Heart other;
    int i = heart_of(ltd_read32(c->x[1]), &other) ? place_of_gender(other.gender) : UNSET;
    (void)user;
    if (i >= 0) c->x[0] = (uint64_t)boxes[i];
    else orig_still_likes(c);
}

/* ---- buttons ---- */
static uint64_t call8(LtdCtx *c, uint64_t function, uint64_t a, uint64_t b, uint64_t d, uint64_t e, uint64_t f, uint64_t result) {
    c->x[0] = a; c->x[1] = b; c->x[2] = d; c->x[3] = e; c->x[4] = f; c->x[8] = result;
    api->call(c, function);
    return c->x[0];
}
static uint64_t call(LtdCtx *c, uint64_t function, uint64_t a, uint64_t b, uint64_t d) { return call8(c, function, a, b, d, 0, 0, 0); }
static uint64_t at(const void *p) { return (uint64_t)(uintptr_t)p; }

static uint64_t button(LtdCtx *c, uint64_t screen, int number) { return call(c, GET_BUTTON, screen, (uint64_t)(uint32_t)number, 0); }

/* a button's own function: 0x150 and 0x40 take the tick off, 0x48 the same at once, 0x58 puts it on */
static void own(LtdCtx *c, uint64_t b, int which) { if (b) call(c, ltd_read64(ltd_read64(b) + (uint64_t)which), b, 0, 0); }

static uint64_t pane(LtdCtx *c, uint64_t screen, const char *part, const char *name) {
    static char path[64];
    api->format(path, sizeof path, "%s/%s", part, name);
    uint64_t found = call(c, FIND_PANE, ltd_read64(screen + 0x28), at(path), 0);
    if (!found) api->log("[Genders] the menu has no %s", path);
    return found;
}

static void show(uint64_t p) { if (p) ltd_write8(p + 0x58, ltd_read8(p + 0x58) | 1); }

static void put(uint64_t p, float y, float scale) {
    if (!p) return;
    *(float *)(uintptr_t)(p + 0x34) = y;
    *(float *)(uintptr_t)(p + 0x48) = *(float *)(uintptr_t)(p + 0x4c) = scale;
    ltd_write8(p + 0x58, ltd_read8(p + 0x58) | 0x10);   /* (work its place out again) */
}

static void name_button(LtdCtx *c, uint64_t screen, int number, const uint16_t *label) {
    static Message m;
    uint64_t b = button(c, screen, number);
    if (!b) return;
    call8(c, SCREEN_LABEL, screen, at("T_MiiProfile_Gender_02"), 0, 0, 0, at(&m));
    answer(at(&m), label);
    call8(c, BUTTON_TEXT, ltd_read64(b + 0x20), at("T_Text_00"), at(&m), 1, 0, 0);
}

static void number_button(LtdCtx *c, uint64_t page, const char *name, int number) {
    static const char *pointer;
    pointer = name;
    uint64_t b = call(c, FIND_BUTTON, ltd_read64(page + 8), at(&pointer), ltd_read64(page + 0x10));
    if (b) ltd_write32(b + 0x44, (uint32_t)number);
    else api->log("[Genders] no button %s", name);
}

/* ---- Mii Menu > Lingo > Pronouns ---- */
static void on_lingo_new(LtdCtx *c, void *user) { (void)user; making = c; orig_lingo_new(c); making = 0; }

static void on_room(LtdCtx *c, void *user) {
    (void)user;
    if (making == c && (uint32_t)c->x[1] == GAMES) c->x[1] = (uint64_t)(GAMES + set_count);
    orig_room(c);
}

static void on_fill(LtdCtx *c, void *user) {
    static const char part[] = "L_Pronoun_00";
    static char name[MORE][24], path[MORE][64], label[MORE][16];
    static const char *names[4][MORE];                                                /* the game takes the address of a pointer to a text */
    uint64_t screen = c->x[0];
    (void)user;
    orig_fill(c);
    for (int i = 0; i < set_count; i++) {
        api->format(name[i], sizeof name[i], "L_BtnGlobal_%02d", GAMES + i);
        api->format(path[i], sizeof path[i], "%s/%s/T_Text_00", part, name[i]);
        api->format(label[i], sizeof label[i], "Pronoun_%02d", GAMES + i);
        names[0][i] = part; names[1][i] = name[i]; names[2][i] = path[i]; names[3][i] = label[i];
        call8(c, ADD_BUTTON, screen, at(&names[0][i]), at(&names[1][i]), (uint64_t)(GAMES + i), 0, 0);
        call8(c, SET_TEXT, screen, 0, at(&names[2][i]), at(&names[3][i]), 0, 0);
        show(pane(c, screen, part, name[i]));
    }
}

static void on_lingo_open(LtdCtx *c, void *user) {
    uint64_t screen = c->x[0];
    (void)user;
    lingo_mii = who_is(c->x[1]);
    orig_lingo_open(c);
    const Choice *found = choice_of(lingo_mii, 0);
    int mine = found ? place_of_set(found->set) : UNSET;
    for (int i = mine < 0 ? GAMES : 0; i < GAMES + set_count; i++) {
        uint64_t b = button(c, screen, i);
        if (b) call(c, TICK, b, 0, 0);
    }
    if (mine >= 0) call(c, TICK_AND_POINT, screen, (uint64_t)(GAMES + mine), 0);
}

static void on_lingo_on(LtdCtx *c, void *user) {
    uint64_t screen = c->x[0];
    int number = (int)ltd_read32(c->x[1] + 0x44);
    (void)user;
    orig_lingo_on(c);
    for (int i = number < GAMES ? GAMES : 0; i < GAMES + set_count; i++) if (i != number) own(c, button(c, screen, i), 0x150);
}

static void on_lingo_pressed(LtdCtx *c, void *user) {
    uint64_t b = c->x[1];
    int number = (int)ltd_read32(b + 0x44), mine = number - GAMES;
    (void)user;
    if (mine >= set_count) mine = UNSET;
    remember(lingo_mii, mine >= 0 ? &sets[mine] : 0, 0, 1);
    if (mine >= 0) ltd_write32(b + 0x44, (uint32_t)sets[mine].base);
    orig_lingo_pressed(c);
    if (mine >= 0) ltd_write32(b + 0x44, (uint32_t)number);
}

/* ---- the Mii editor ---- */
static int step_by_step(void) { uint64_t e = ltd_read64(EDITOR); return e && !ltd_read8(e + 0xd9); }

static void on_clear(LtdCtx *c, void *user) {
    (void)user;
    new_set = 0; new_gender = tapped = 0; new_dates.count = 0; picking = 0; after = NOTHING;
    orig_clear(c);
}

static void on_to_new(LtdCtx *c, void *user) {
    uint64_t name = ltd_read64(c->x[1] + DRAFT_NAME);
    (void)user;
    if (name && (new_set || new_gender || new_dates.count) && !edited().id && choice_count < MOST) {
        int i = 0;
        while (i < choice_count && !(choices[i].is_new && same(choices[i].name, (const uint16_t *)(uintptr_t)name))) i++;
        Choice *o = &choices[i];
        memset(o, 0, sizeof *o);
        o->is_new = 1; o->set = new_set; o->gender = new_gender; o->dates = new_dates;
        copy_name(o->name, (const uint16_t *)(uintptr_t)name);
        if (i == choice_count) choice_count++;
        save_choices();
    }
    orig_to_new(c);
}

/* the game asks for each of its buttons whether it was pressed: one of ours counts as the game's that it stands for */
static void on_was_pressed(LtdCtx *c, void *user) {
    uint64_t screen = c->x[0];
    int number = (int)c->x[1], mine[3 * MORE], n = 0;
    (void)user;
    for (int i = 0; i < gender_count; i++) {
        if (number == GENDER_1 + genders[i].base) mine[n++] = MY_GENDER_1 + i;
        if (number == GENDER_2 + genders[i].base) mine[n++] = MY_GENDER_2 + i;
    }
    for (int i = 0; i < set_count; i++) if (number == PRONOUN_1 + sets[i].base) mine[n++] = MY_PRONOUN + i;
    orig_was_pressed(c);
    if (picking && (c->x[0] & 1) && number >= GENDER_1 && number < GENDER_2 + GAMES) tapped = 0;
    for (int i = 0; i < n && !(c->x[0] & 1); i++) {
        c->x[0] = screen;
        c->x[1] = (uint64_t)mine[i];
        orig_was_pressed(c);
        if ((c->x[0] & 1) && mine[i] < MY_PRONOUN) tapped = &genders[mine[i] % 10];
    }
}

static void on_gender_new(LtdCtx *c, void *user) {
    static char name[2][MORE][24];
    uint64_t page = c->x[0], result;
    (void)user;
    orig_gender_new(c);
    result = c->x[0];
    for (int i = 0; i < gender_count; i++) for (int k = 0; k < 2; k++) {
        api->format(name[k][i], sizeof name[k][i], "L_BtnXGender_%d%d", k + 1, i);
        number_button(c, page, name[k][i], (k ? MY_GENDER_2 : MY_GENDER_1) + i);
    }
    c->x[0] = result;
}

/* the ticks: ours when the Mii has one of ours, and none of ours otherwise */
static void gender_ticks(LtdCtx *c, uint64_t page) {
    uint64_t screen = ltd_read64(page + 8);
    const Gender *g = edited_gender();
    int steps = step_by_step(), first = steps ? MY_GENDER_2 : MY_GENDER_1, mine = place_of_gender(g);
    if (mine >= 0 && (int)ltd_read32(page + 0x28) != g->base) mine = UNSET;
    for (int i = 0; i < gender_count; i++) {
        uint64_t b = button(c, screen, first + i);
        if (!b) continue;
        if (steps) own(c, b, i == mine ? 0x58 : 0x48);
        else call(c, TICK, b, i == mine, 0);
    }
    if (mine < 0) return;
    uint64_t b = button(c, screen, (steps ? GENDER_2 : GENDER_1) + g->base);
    if (steps) own(c, b, 0x48);
    else if (b) call(c, TICK, b, 0, 0);
}

static void on_gender_ticks(LtdCtx *c, void *user) {
    uint64_t page = c->x[0];
    (void)user;
    orig_gender_ticks(c);
    gender_ticks(c, page);
}

static void on_gender_open(LtdCtx *c, void *user) {
    static const char part[] = "L_ListGender_00", *const games[2][GAMES] = {{"L_BtnMale_00", "L_BtnFemale_00", "L_BtnXGender_00"}, {"L_BtnMale_01", "L_BtnFemale_01", "L_BtnXGender_01"}};
    uint64_t page = c->x[0], screen = ltd_read64(page + 8);
    int steps = step_by_step(), all = GAMES + gender_count, mine;
    float room = steps ? 516.0f : 800.0f, step = all > GAMES ? room / (float)(all - 1) : 170.0f, middle = steps && all > GAMES ? 17.0f : 0.0f;
    (void)user;
    if (step > 170.0f) step = 170.0f;
    for (int i = 0; i < all && gender_count; i++) {
        char name[24];
        api->format(name, sizeof name, "L_BtnXGender_%d%d", steps + 1, i - GAMES);
        uint64_t p = pane(c, screen, part, i < GAMES ? games[steps][i] : name);
        put(p, middle + step * (0.5f * (float)(all - 1) - (float)i), step < 125.0f ? step / 125.0f : 1.0f);
        if (i >= GAMES) { show(p); name_button(c, screen, (steps ? MY_GENDER_2 : MY_GENDER_1) + i - GAMES, genders[i - GAMES].label); }
    }
    c->x[0] = page;
    orig_gender_open(c);
    gender_ticks(c, page);
    tapped = settings_gender();
    picking = 1;
    after = NOTHING;
    const Gender *g = edited_gender();
    mine = place_of_gender(g);
    if (mine < 0 || (int)ltd_read32(page + 0x28) != g->base) return;
    call(c, POINT_AT, screen, (uint64_t)((steps ? MY_GENDER_2 : MY_GENDER_1) + mine), 0);
    call(c, POINT_NOW, screen, (uint64_t)((steps ? MY_GENDER_2 : MY_GENDER_1) + mine), 0);
}

static void choose_gender(const Gender *g) {
    Who w = edited();
    if (w.id) remember(w, 0, g, 0);
    else new_gender = g;
}

static void choose_set(const Set *s) {
    Who w = edited();
    if (w.id) remember(w, s, 0, 1);
    else new_set = s;
}

/* OK on the gender page: ours is kept, and the pronouns that it is linked to; those of a linked gender go when it is changed again */
static void on_set_gender(LtdCtx *c, void *user) {
    uint64_t draft = c->x[0];
    int base = (int)c->x[1], steps = step_by_step(), kind;
    const Gender *old = picking ? settings_gender() : 0, *mine = tapped && tapped->base == base ? tapped : 0;
    const Set *set, *had = edited_set();
    (void)user;
    orig_set_gender(c);
    if (!picking) return;
    choose_gender(mine);
    kind = old ? linked(old, &set) : ASK;
    int still = kind != ASK && kind == (int)ltd_read32(draft + DRAFT_PRONOUN) && place_of_set(had) == place_of_set(set);
    kind = mine ? linked(mine, &set) : ASK;
    if (kind != ASK) { choose_set(set); call(c, SET_PRONOUN, draft, (uint64_t)(uint32_t)kind, 0); }
    else if (still) { choose_set(0); call(c, SET_PRONOUN, draft, (uint64_t)(uint32_t)(steps && (mine || base == 2) ? ASK : base), 0); }
    after = steps && mine ? kind : NOTHING;
}

/* the game gives a male or female Mii its pronouns right after that */
static void on_set_pronoun(LtdCtx *c, void *user) {
    (void)user;
    if (after != NOTHING) c->x[1] = (uint64_t)(uint32_t)after;
    after = NOTHING;
    orig_set_pronoun(c);
}

/* from page to page: a gender that asks gets the pronoun page, one that is linked does not */
static void on_step(LtdCtx *c, void *user) {
    uint64_t state = c->x[0], e = ltd_read64(EDITOR), extra = 0;
    int now = (int)ltd_read32(state + 0x20), to = (int)c->x[1], back = (int)c->x[2] & 1, steps = step_by_step();
    const Gender *g = settings_gender();
    const Set *set;
    (void)user;
    if (g && (to == PRONOUN_STEP || to == BIRTHDAY_STEP || to == GENDER_STEP) && (call(c, HAS_PRONOUNS, 0, 0, 0) & 0xffffffff)) {
        int asks = linked(g, &set) == ASK;
        if (now == GENDER_STEP && to == PRONOUN_STEP && !asks) to = ltd_read8(e + 0xe1) ? STYLE_STEP : DATES_STEP;
        else if (now == GENDER_STEP && to == BIRTHDAY_STEP && asks) {
            to = PRONOUN_STEP;
            back = 0;
            if (!steps) { extra = ltd_read8(state + 0xbb1) + 1; ltd_write8(state + 0xbb1, 1); }
        } else if (steps && (now == DATES_STEP || now == STYLE_STEP) && to == PRONOUN_STEP && !asks) to = GENDER_STEP;
        else if (steps && now == BIRTHDAY_STEP && to == GENDER_STEP && asks) to = PRONOUN_STEP;
    }
    c->x[0] = state; c->x[1] = (uint64_t)to; c->x[2] = (uint64_t)back;
    orig_step(c);
    if (extra) ltd_write8(state + 0xbb1, (uint8_t)(extra - 1));
}

static void on_gender_on(LtdCtx *c, void *user) {
    uint64_t page = c->x[0], pressed = c->x[1], screen = ltd_read64(page + 8);
    int number = (int)ltd_read32(pressed + 0x44), steps = step_by_step(), first = steps ? MY_GENDER_2 : MY_GENDER_1, theirs = steps ? GENDER_2 : GENDER_1, mine = number - first;
    (void)user;
    if (mine < 0 || mine >= gender_count) mine = UNSET;
    if (mine >= 0) ltd_write32(pressed + 0x44, (uint32_t)(theirs + genders[mine].base));
    orig_gender_on(c);
    if (mine >= 0) ltd_write32(pressed + 0x44, (uint32_t)number);
    else if (number < theirs || number >= theirs + GAMES) return;
    tapped = mine >= 0 ? &genders[mine] : 0;
    for (int i = 0; i < gender_count; i++) if (i != mine) own(c, button(c, screen, first + i), steps ? 0x40 : 0x150);
    if (mine >= 0) own(c, button(c, screen, theirs + genders[mine].base), steps ? 0x40 : 0x150);
}

static void on_pronoun_new(LtdCtx *c, void *user) {
    static char name[MORE][24];
    uint64_t page = c->x[0], result;
    (void)user;
    orig_pronoun_new(c);
    result = c->x[0];
    for (int i = 0; i < set_count; i++) {
        api->format(name[i], sizeof name[i], "L_BtnGlobal_%02d", GAMES + i);
        number_button(c, page, name[i], MY_PRONOUN + i);
    }
    c->x[0] = result;
}

static int pronoun_ticks(LtdCtx *c, uint64_t page) {
    uint64_t screen = ltd_read64(page + 8);
    const Set *s = edited_set();
    int mine = place_of_set(s);
    for (int i = 0; i < set_count; i++) {
        uint64_t b = button(c, screen, MY_PRONOUN + i);
        if (b) call(c, TICK, b, i == mine, 0);
    }
    for (int i = 0; i < GAMES && mine >= 0; i++) {
        uint64_t b = button(c, screen, PRONOUN_1 + i);
        if (b) call(c, TICK, b, 0, 0);
    }
    return mine;
}

static void on_pronoun_ticks(LtdCtx *c, void *user) {
    uint64_t page = c->x[0];
    (void)user;
    orig_pronoun_ticks(c);
    pronoun_ticks(c, page);
}

static void on_pronoun_open(LtdCtx *c, void *user) {
    uint64_t page = c->x[0], screen = ltd_read64(page + 8);
    (void)user;
    for (int i = 0; i < set_count; i++) {
        char name[24];
        api->format(name, sizeof name, "L_BtnGlobal_%02d", GAMES + i);
        show(pane(c, screen, "L_Global_00", name));
    }
    after = NOTHING;
    c->x[0] = page;
    orig_pronoun_open(c);
    for (int i = 0; i < set_count; i++) name_button(c, screen, MY_PRONOUN + i, sets[i].label);
    int mine = pronoun_ticks(c, page);
    if (mine < 0) return;
    call(c, POINT_AT, screen, (uint64_t)(MY_PRONOUN + mine), 0);
    call(c, POINT_NOW, screen, (uint64_t)(MY_PRONOUN + mine), 0);
}

static void on_pronoun_on(LtdCtx *c, void *user) {
    uint64_t page = c->x[0], pressed = c->x[1], screen = ltd_read64(page + 8);
    int number = (int)ltd_read32(pressed + 0x44), mine = number - MY_PRONOUN;
    (void)user;
    if (mine < 0 || mine >= set_count) mine = UNSET;
    if (mine < 0) orig_pronoun_on(c);
    if (mine < 0 && (number < PRONOUN_1 || number >= PRONOUN_1 + GAMES)) return;
    choose_set(mine >= 0 ? &sets[mine] : 0);
    for (int i = 0; i < set_count; i++) if (i != mine) own(c, button(c, screen, MY_PRONOUN + i), 0x150);
    for (int i = 0; i < GAMES && mine >= 0; i++) own(c, button(c, screen, PRONOUN_1 + i), 0x150);
}

/* ---- the editor's Dating Preferences page ---- */
static void on_dates_new(LtdCtx *c, void *user) {
    static char name[MORE][24];
    uint64_t page = c->x[0], result;
    (void)user;
    orig_dates_new(c);
    result = c->x[0];
    for (int i = 0; i < gender_count; i++) {
        api->format(name[i], sizeof name[i], "L_Btn_%02d", GAMES + i);
        number_button(c, page, name[i], MY_DATES + i);
    }
    c->x[0] = result;
}

static void on_dates_ticks(LtdCtx *c, void *user) {
    uint64_t screen = ltd_read64(c->x[0] + 8);
    uint32_t bits = (uint32_t)c->x[1];
    const Dates *d = edited_dates();
    (void)user;
    orig_dates_ticks(c);
    for (int i = 0; i < gender_count; i++) {
        uint64_t b = button(c, screen, MY_DATES + i);
        if (b) call(c, TICK, b, (uint64_t)(boxes[i] = dates(d, &genders[i], bits)), 0);
    }
}

static void on_dates_open(LtdCtx *c, void *user) {
    uint64_t page = c->x[0], screen = ltd_read64(page + 8);
    int all = GAMES + gender_count;
    float step = 590.0f / (float)all;
    (void)user;
    if (step > 170.0f) step = 170.0f;
    for (int i = 0; i < all && gender_count; i++) {
        char name[24];
        api->format(name, sizeof name, "L_Btn_%02d", i);
        uint64_t p = pane(c, screen, "L_LoveTarget_00", name);
        put(p, 10.0f + step * (0.5f * (float)(all - 1) - (float)i), step < 125.0f ? step / 125.0f : 1.0f);
        if (i >= GAMES) { show(p); name_button(c, screen, MY_DATES + i - GAMES, genders[i - GAMES].label); }
    }
    c->x[0] = page;
    orig_dates_open(c);
}

static void on_dates_read(LtdCtx *c, void *user) {
    uint64_t screen = ltd_read64(c->x[0] + 8), result;
    (void)user;
    orig_dates_read(c);
    result = c->x[0];
    for (int i = 0; i < gender_count; i++) {
        uint64_t b = call(c, CHECK_BOX, screen, (uint64_t)(MY_DATES + i), 0);
        boxes[i] = b && ltd_read8(b + 0x89);
    }
    c->x[0] = result;
}

/* OK on that page */
static void on_set_dates(LtdCtx *c, void *user) {
    Who w = edited();
    Choice *o = choice_of(w, gender_count > 0);
    Dates *to = w.id ? o ? &o->dates : 0 : &new_dates, d;
    (void)user;
    orig_set_dates(c);
    if (!to || !gender_count) return;
    memset(&d, 0, sizeof d);
    for (int i = 0; i < gender_count; i++) { copy_name(d.box[d.count].label, genders[i].label); d.box[d.count++].yes = boxes[i]; }
    for (int i = 0; i < to->count && d.count < 2 * MORE; i++) {                      /* (a gender that is not in settings.txt now) */
        int k = 0;
        while (k < gender_count && !same(genders[k].label, to->box[i].label)) k++;
        if (k == gender_count) d.box[d.count++] = to->box[i];
    }
    *to = d;
    if (!w.id) return;
    copy_name(o->name, w.name);
    save_choices();
}

/* "Male/Genderfluid", or "Male +2" when that is too long; 0 when the game's text says it all */
static const uint16_t *dates_text(const uint16_t *games) {
    static uint16_t line[80];
    const Dates *d = edited_dates();
    uint64_t draft = edited_draft();
    uint32_t bits = draft ? ltd_read8(draft + DRAFT_DATES) & 7 : 0;
    int n = 0, yes = 0, shown = 0, whole = 0;
    if (!d || !d->count) return 0;
    for (int i = 0; i < gender_count; i++) yes += dates(d, &genders[i], bits) != 0;
    if ((bits == 7 && yes == gender_count) || !yes) return 0;
    if (bits) while (games[n] && n < 40) { line[n] = games[n]; n++; }
    whole = n;
    for (int i = 0; i < gender_count; i++) if (dates(d, &genders[i], bits)) {
        int size = length(genders[i].label);
        if (n + size > 24 && n) break;
        if (n) line[n++] = '/';
        for (int k = 0; k < size; k++) line[n++] = genders[i].label[k];
        shown++;
        whole = n;
    }
    n = whole;
    if (shown < yes) { line[n++] = ' '; line[n++] = '+'; line[n++] = (uint16_t)('0' + yes - shown); }
    line[n] = 0;
    return line;
}

/* the texts that name a gender or pronouns: our button in Lingo, and the boxes on the Mii's page in the editor */
static void on_message(LtdCtx *c, void *user) {
    const char *label = (const char *)(uintptr_t)c->x[1];
    const uint16_t *mine = 0;
    uint64_t result = c->x[8];
    int love = 0;
    (void)user;
    if (label && !strncmp(label, "Pronoun_0", 9) && label[9] >= '3' && !label[10]) {
        int n = label[9] - '3';
        if (n < set_count) { mine = sets[n].label; c->x[1] = at("Pronoun_02"); }
    } else if (label && label[0] == 'T' && !strncmp(label, "T_MiiProfile_", 13)) {
        if (!strncmp(label + 13, "Gender_0", 8)) {
            const Gender *g = edited_gender();
            if (g && label[21] == '0' + g->base) mine = g->label;
        } else if (!strncmp(label + 13, "ThirdPerson_0", 13)) {
            const Set *s = edited_set();
            if (s && label[26] == '0' + s->base) mine = s->label;
        } else love = !strncmp(label + 13, "LoveTarget_0", 12);
    }
    orig_message(c);
    if (love && ltd_read64(result)) mine = dates_text((const uint16_t *)(uintptr_t)ltd_read64(result));
    if (mine) answer(result, mine);
}

LTD_EXPORT int tomo_mod_init(const LtdApi *a) {
    api = a;
    if (strcmp(a->game_version, "1.0.0") != 0) { a->log("[Genders] made for game 1.0.0"); return 0; }
    read_lines("settings.txt", 0);
    for (int i = 0; i < gender_count; i++) {
        int k = 0;
        while (k < set_count && !same(sets[k].word[0], genders[i].own)) k++;
        if (genders[i].pronouns == OWN && k == set_count) a->log("[Genders] settings.txt: gender number %d is linked to pronouns that are not there", i + 1);
    }
    read_lines("genders-and-pronouns.txt", 1);
    a->log("[Genders] %d more genders and %d more pronouns, %d Mii(s) have some", gender_count, set_count, choice_count);
    const struct { uint64_t function; LtdHook hook; LtdOrig *orig; } all[] = {
        {PRONOUN_OF_MII, on_mii, &orig_of}, {PRONOUN_WORD, on_word, &orig_word}, {MESSAGE, on_message, &orig_message}, {LINGO_NEW, on_lingo_new, &orig_lingo_new},
        {LIST_ROOM, on_room, &orig_room}, {LINGO_FILL, on_fill, &orig_fill}, {LINGO_OPEN, on_lingo_open, &orig_lingo_open}, {LINGO_ON, on_lingo_on, &orig_lingo_on},
        {LINGO_PRESSED, on_lingo_pressed, &orig_lingo_pressed}, {WAS_PRESSED, on_was_pressed, &orig_was_pressed}, {DRAFT_CLEAR, on_clear, &orig_clear},
        {DRAFT_TO_NEW, on_to_new, &orig_to_new}, {GENDER_NEW, on_gender_new, &orig_gender_new}, {GENDER_TICKS, on_gender_ticks, &orig_gender_ticks},
        {GENDER_OPEN, on_gender_open, &orig_gender_open}, {GENDER_ON, on_gender_on, &orig_gender_on}, {PRONOUN_NEW, on_pronoun_new, &orig_pronoun_new},
        {PRONOUN_TICKS, on_pronoun_ticks, &orig_pronoun_ticks}, {PRONOUN_OPEN, on_pronoun_open, &orig_pronoun_open}, {PRONOUN_ON, on_pronoun_on, &orig_pronoun_on},
        {DATES_NEW, on_dates_new, &orig_dates_new}, {DATES_TICKS, on_dates_ticks, &orig_dates_ticks}, {DATES_READ, on_dates_read, &orig_dates_read},
        {DATES_OPEN, on_dates_open, &orig_dates_open}, {SET_GENDER, on_set_gender, &orig_set_gender}, {SET_DATES, on_set_dates, &orig_set_dates},
        {SET_PRONOUN, on_set_pronoun, &orig_set_pronoun}, {GO_TO_STEP, on_step, &orig_step}, {COULD_LOVE, on_love, &orig_love},
        {STILL_LIKED, on_still_liked, &orig_still_liked}, {STILL_LIKES, on_still_likes, &orig_still_likes}};
    for (unsigned i = 0; i < sizeof all / sizeof *all; i++)
        if (!a->hook(all[i].function, all[i].hook, 0, all[i].orig)) { a->log("[Genders] could not start (%u)", i); return 0; }
    return 1;
}
