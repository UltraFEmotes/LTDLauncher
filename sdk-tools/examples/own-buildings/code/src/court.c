/* Judgment Bay: two residents have a quarrel, and the player is the judge. */
#include "buildings.h"
enum { FEE = 1200, MOST = 70 };
/* %1 brings the case, %2 is accused */
static const struct { const char *claim, *defence, *truth; } cases[] = {
    {"%1: I left one pancake on the table. ONE. And now there is only syrup, all the way to %2's house!",
     "%2: Syrup? I always smell like this.",
     "The pancake was found under %1's own hat."},
    {"%1: %2 borrowed my umbrella on a sunny day and gave it back on a rainy one. Wet!",
     "%2: It was dry when I took it. Umbrellas get wet, that is their job.",
     "It turned out to be the shop's umbrella all along."},
    {"%1: %2 has been humming the same song outside my window for three days.",
     "%2: Because you never clap!",
     "Now the whole island hums it."},
    {"%1: We built a sandcastle together, and %2 put only ONE name on it.",
     "%2: There was no room for two. It is a very small castle.",
     "The sea has settled the matter since."},
    {"%1: %2 told everybody that I am afraid of ducks.",
     "%2: I only said it to the duck.",
     "The duck had no comment."},
    {"%1: I lent %2 a book, and it came back with a new ending.",
     "%2: The old one was sad.",
     "The new ending is very good, to be fair."},
};

static const char *tell(const char *line, const LtdMii *a, const LtdMii *b) {      /* the line with the two names in it */
    static char out[LTD_TEXT];
    int n = 0;
    for (; *line && n < (int)sizeof out - 100; line++) {
        if (*line != '%') { out[n++] = *line; continue; }
        n += api->format(out + n, 100, "%s", *++line == '1' ? a->name : b->name);
    }
    out[n] = 0;
    return out;
}

void judgment_bay(void *unused) {
    static LtdMii mii[MOST];
    (void)unused;
    int count = ltd_miis(mii, MOST);
    if (count < 2) { ltd_say("The court is empty. It takes two to quarrel, so come back when more Miis live here."); return; }
    srand((unsigned)GetTickCount());
    const LtdMii *a = &mii[rand() % count], *b = a;
    while (b == a) b = &mii[rand() % count];
    int n = rand() % (int)(sizeof cases / sizeof *cases);

    ltd_say("Order! Order in the court!\nToday: %s against %s.", a->name, b->name);
    if (!ltd_ask("Will you be the judge?", "Not today", "I will")) { ltd_say("Then they will have to shout a little longer."); return; }
    ltd_say("%s", tell(cases[n].claim, a, b));
    ltd_say("%s", tell(cases[n].defence, a, b));
    ltd_say("The court has heard enough. Judge, who is right?");
    const char *answers[] = {a->name, b->name, "Both of them", "Nobody. Go home!"};
    int verdict = ltd_choose(answers, 4);
    if (verdict < 2) ltd_say("%s wins the case!\n%s has to say sorry. Nicely.", mii[verdict ? b - mii : a - mii].name, mii[verdict ? a - mii : b - mii].name);
    else if (verdict == 2) ltd_say("Both are right! %s and %s shake hands. For a little too long.", a->name, b->name);
    else ltd_say("Nobody is right! %s and %s finally agree on something: that you are mean.", a->name, b->name);
    ltd_say("%s", tell(cases[n].truth, a, b));
    ltd_money(FEE);
    ltd_say("Case closed. Here is your fee: $%d.%02d.", FEE / 100, FEE % 100);
}