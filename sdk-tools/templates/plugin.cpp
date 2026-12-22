// Original, log-only mod starter. Get tomo_mod.h from your pinned upstream source.
extern "C" {
#include "tomo_mod.h"
}

extern "C" TOMO_MOD_EXPORT int tomo_mod_init(const TomoModApi* api)
{
    if (!api || api->version != TOMO_MOD_API_VERSION || !api->log) return 0;
    // Documented size is a coarse smoke check, not an exact fingerprint.
    if (api->game_text_size != @TEXT_SIZE@) return 0;
    api->log("[LTDSDK starter] log-only plugin loaded; expected game @GAME_VERSION@");
    return 1;
}
