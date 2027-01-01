/* Morning helper: a menu page of its own (hold L and R on the island). What the player picks there is used every morning. */
#include "ltdevents.h"
#include "ltdpage.h"

static const char *const amounts[] = {"Nothing", "$5", "$10", "$50"};
static const int cents[] = {0, 500, 1000, 5000};

static int kept_amount(void) {
    for (int i = 0; i < 4; i++) if (!strcmp(amounts[i], ltd_remembered(0, "pocket money", ""))) return i;
    return 0;
}

static void page(void *data) {
    (void)data;
    int greet = strcmp(ltd_remembered(0, "greet", "on"), "off") != 0, amount = kept_amount(), what;
    char words[LTD_TYPED * 3];
    ltd_scene_api->format(words, sizeof words, "%s", ltd_remembered(0, "greeting", "Good morning!"));

    ltd_page("Morning helper");
    ltd_page_tab("Morning");
    ltd_page_switch("Greet me", &greet);
    ltd_page_text("What it says", words, sizeof words);
    ltd_page_choice("Pocket money", &amount, amounts, 4);
    ltd_page_tab("Now");
    int count = ltd_page_button("Who lives here?", "Count");
    int star = ltd_page_button("Star of the day", "Pick");

    while ((what = ltd_page_show()) != LTD_PAGE_BACK) {        /* after a button, the page comes back */
        static LtdMii miis[70];
        ltd_remember(0, "greet", greet ? "on" : "off");
        ltd_remember(0, "greeting", words);
        ltd_remember(0, "pocket money", amounts[amount]);
        if (what == LTD_PAGE_OK) return;
        int n = ltd_miis(miis, 70);
        if (what == count) ltd_say("%d Miis live on your island.", n);
        if (what == star && n) ltd_say("Today's star is %s!", miis[GetTickCount() % (unsigned)n].name);
    }
}

static void new_day(const LtdEvent *e) {
    (void)e;
    if (!strcmp(ltd_remembered(0, "greet", "on"), "off")) return;
    ltd_say("%s", ltd_remembered(0, "greeting", "Good morning!"));
    if (cents[kept_amount()]) ltd_money(cents[kept_amount()]);
}

LTD_EXPORT int tomo_mod_init(const LtdApi *api) {
    return ltd_events_init(api) && ltd_page_init(api, "MorningPage") && ltd_on(LTD_NEW_DAY, new_day) && ltd_on_keys(LTD_KEY_L | LTD_KEY_R, page, 0);
}
