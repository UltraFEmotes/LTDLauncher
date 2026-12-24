/* Free Mii Parts: an example for LTDSDK 0.2.1 (game 1.0.0). See parts.h for what is where. */
#include "parts.h"

LTD_EXPORT int tomo_mod_init(const LtdApi *api) {
    if (strcmp(api->game_version, "1.0.0") != 0) { api->log("[Free Mii Parts] made for game 1.0.0"); return 0; }
    extras_load(api);
    int drawing = draw_init(api), editor = editor_init(api);
    api->log("[Free Mii Parts] drawing %s, editor %s", drawing ? "ready" : "NOT ready", editor ? "ready" : "NOT ready");
    return 1;
}
