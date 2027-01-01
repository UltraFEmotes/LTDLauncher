/* Questions and events: asks the player something, keeps the answer, and reacts to what happens on the island.
 * The player changes some of it in the launcher: settings.json lists those settings, ltd_setting... reads them. */
#include "ltdevents.h"

static const char *hello;
static int money, birthdays, mottos;

static void new_day(const LtdEvent *e) {
    char motto[64] = "";
    (void)e;
    if (!mottos) { ltd_say("%s", hello); return; }
    if (!*ltd_remembered(0, "motto", "")) {                    /* 0: for the whole island */
        static const char *const ideas[] = {"Naps first", "More hats", "Party every day", "Be nice", "Eat the last slice"};
        if (!ltd_type(motto, sizeof motto, "What is your island's motto?", ideas, 5)) return;      /* the player went back: ask again tomorrow */
        ltd_remember(0, "motto", motto);
    }
    ltd_say("%s\nRemember: [[motto]]!", hello);        /* [[...]] works in the game's own texts too */
}

static void moves_in(const LtdEvent *e) {
    static const char *const colors[] = {"red", "orange", "yellow", "green", "blue", "purple", "pink", "black", "white"};
    char color[64] = "", title[160];
    ltd_scene_api->format(title, sizeof title, "What is %s's favorite color?", e->mii.name);
    if (ltd_type(color, sizeof color, title, colors, 9)) ltd_remember(e->mii.id, "color", color);
}

static void birthday(const LtdEvent *e) {
    if (!birthdays) return;
    ltd_say("Today is %s's birthday!\nSomething %s would be a nice present.", e->mii.name, ltd_remembered(e->mii.id, "color", "sweet"));
}

static void married(const LtdEvent *e) {
    if (!money) { ltd_say("%s and %s are married!", e->mii.name, e->other.name); return; }
    ltd_say("%s and %s are married!\nHere is $%d for the party.", e->mii.name, e->other.name, money);
    ltd_money(money * 100);                                    /* in cents */
}

LTD_EXPORT int tomo_mod_init(const LtdApi *api) {
    static char words[128];
    api->format(words, sizeof words, "%s", ltd_setting(api, "hello", "Good to see you!")); hello = words;
    mottos = ltd_setting_on(api, "motto", 1);
    money = ltd_setting_int(api, "money", 50);
    birthdays = !strcmp(ltd_setting(api, "birthday", "Tell me"), "Tell me");
    return ltd_events_init(api) && ltd_on(LTD_NEW_DAY, new_day) && ltd_on(LTD_MOVES_IN, moves_in) &&
           ltd_on(LTD_BIRTHDAY, birthday) && ltd_on(LTD_MARRY, married);
}
