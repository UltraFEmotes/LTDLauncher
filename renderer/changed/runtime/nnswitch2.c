/* nnswitch2.c: what a Nintendo Switch 2 controller says over Bluetooth LE, and its virtual gamepad for SDL.
 * SDL 3.4 knows these controllers only over USB and with another driver; over Bluetooth they are not HID devices at all.
 * The protocol facts (characteristics, commands, report layout) were worked out by the community and published with
 * seedds/mkw-neo and adriadam10/mkw-recomp (both MIT); this file is written from those facts. Motion is not used. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <windows.h>
#include <SDL3/SDL.h>
#include "nnswitch2.h"
#include "nnpad.h"

const char *nnpad_config_path(void);

/* ================================================================ state for the launcher */
static char g_state[24] = "off", g_text[160] = "";
static SRWLOCK g_txt = SRWLOCK_INIT;
void s2_say(const char *state, const char *text) {
    AcquireSRWLockExclusive(&g_txt);
    snprintf(g_state, sizeof g_state, "%s", state); snprintf(g_text, sizeof g_text, "%s", text ? text : "");
    ReleaseSRWLockExclusive(&g_txt);
    printf("nn::switch2: %s%s%s\n", state, text && text[0] ? ": " : "", text ? text : ""); fflush(stdout);
}
void s2_status(char *state, int sn, char *text, int tn) {
    AcquireSRWLockShared(&g_txt); snprintf(state, (size_t)sn, "%s", g_state); snprintf(text, (size_t)tn, "%s", g_text); ReleaseSRWLockShared(&g_txt);
}
static const char *pid_name(int pid) { return pid == S2_PID_PRO ? "Switch 2 Pro Controller" : pid == S2_PID_L ? "Joy-Con 2 (L)" : "Joy-Con 2 (R)"; }

/* a file beside controllers.ini says that a Switch 2 controller was used here: only then the game looks for them (nobody else's PC scans) */
static void known_path(char *o, size_t n) { const char *c = nnpad_config_path(), *s = strrchr(c, '\\'), *t = strrchr(c, '/'); if (t > s) s = t; snprintf(o, n, "%.*sswitch2.txt", s ? (int)(s - c + 1) : 0, c); }
int s2_known(void) { char p[MAX_PATH]; known_path(p, sizeof p); return GetFileAttributesA(p) != INVALID_FILE_ATTRIBUTES; }
static void remember_known(void) {
    char p[MAX_PATH]; FILE *f; if (s2_known()) return;
    known_path(p, sizeof p); if ((f = fopen(p, "wb")) != NULL) { fputs("A Switch 2 controller was connected here, so the game looks for it at the start.\r\nDelete this file and it stops looking.\r\n", f); fclose(f); }
}

/* ================================================================ the pads */
typedef struct { int used, pro; SDL_JoystickID id; SDL_Joystick *js; S2Link *half[2]; Sint16 ax[6]; uint32_t btn; volatile LONG rumble; char name[48]; } Pad;      /* half: 0 = left or the whole Pro Controller, 1 = right */
static Pad g_pad[S2_MAX];
static SRWLOCK g_lock = SRWLOCK_INIT;

static bool SDLCALL rumble_cb(void *u, Uint16 lo, Uint16 hi) { InterlockedExchange(&g_pad[(intptr_t)u].rumble, (LONG)((lo >> 1) << 16 | hi)); return true; }      /* sent by the controllers' own threads */
static void pad_open(int i) {
    SDL_VirtualJoystickDesc d; Pad *p = &g_pad[i];
    SDL_INIT_INTERFACE(&d);
    snprintf(p->name, sizeof p->name, "%s", p->pro ? "Switch 2 Pro Controller" : "Joy-Con 2 (L/R)");
    d.type = SDL_JOYSTICK_TYPE_GAMEPAD; d.vendor_id = S2_VID; d.product_id = p->pro ? 0x2009 : 0x2008;      /* SDL's ids for a Pro Controller and a Joy-Con pair: their names for the buttons are the same */
    d.naxes = SDL_GAMEPAD_AXIS_COUNT; d.nbuttons = SDL_GAMEPAD_BUTTON_COUNT; d.name = p->name; d.userdata = (void *)(intptr_t)i; d.Rumble = rumble_cb;
    p->id = SDL_AttachVirtualJoystick(&d);
    if (!p->id) { printf("nn::switch2: no virtual gamepad: %s\n", SDL_GetError()); return; }
    p->js = SDL_OpenJoystick(p->id);
    memset(p->ax, 0, sizeof p->ax); p->ax[4] = p->ax[5] = -32768; p->btn = 0;
    if (p->js) for (int k = 0; k < 6; k++) SDL_SetJoystickVirtualAxis(p->js, k, p->ax[k]);      /* a virtual trigger rests at the bottom of its range */
}
static void pad_close(Pad *p) { if (p->js) SDL_CloseJoystick(p->js); if (p->id) SDL_DetachVirtualJoystick(p->id); memset(p, 0, sizeof *p); }
static int join(S2Link *l) {             /* a Pro Controller is a pad; a Joy-Con 2 goes to the first pad that misses its side */
    int at = -1;
    AcquireSRWLockExclusive(&g_lock);
    l->side = l->pid == S2_PID_R;
    if (l->pid != S2_PID_PRO) for (int i = 0; i < S2_MAX && at < 0; i++) if (g_pad[i].used && !g_pad[i].pro && !g_pad[i].half[l->side]) at = i;
    for (int i = 0; i < S2_MAX && at < 0; i++) if (!g_pad[i].used) { at = i; g_pad[i].used = 1; g_pad[i].pro = l->pid == S2_PID_PRO; pad_open(i); }
    if (at >= 0) { g_pad[at].half[l->side] = l; l->pad = at; l->ready = 1; }
    ReleaseSRWLockExclusive(&g_lock);
    return at;
}
static void apply(Pad *p);
static void leave(S2Link *l) {
    AcquireSRWLockExclusive(&g_lock);
    if (l->ready) { Pad *p = &g_pad[l->pad]; l->ready = 0; p->half[l->side] = NULL; if (!p->half[0] && !p->half[1]) pad_close(p); else apply(p); }
    ReleaseSRWLockExclusive(&g_lock);
}

/* the buttons of a report (32 bits at 4) */
enum { B_Y = 0x1, B_X = 0x2, B_B = 0x4, B_A = 0x8, B_SRR = 0x10, B_SLR = 0x20, B_R = 0x40, B_ZR = 0x80, B_MINUS = 0x100, B_PLUS = 0x200, B_RS = 0x400, B_LS = 0x800, B_HOME = 0x1000,
    B_CAP = 0x2000, B_C = 0x4000, B_DOWN = 0x10000, B_UP = 0x20000, B_RIGHT = 0x40000, B_LEFT = 0x80000, B_SRL = 0x100000, B_SLL = 0x200000, B_L = 0x400000, B_ZL = 0x800000, B_GR = 0x1000000, B_GL = 0x2000000 };
#define LEFT_BITS  (B_MINUS | B_LS | B_CAP | B_DOWN | B_UP | B_RIGHT | B_LEFT | B_SRL | B_SLL | B_L | B_ZL)
#define RIGHT_BITS (B_Y | B_X | B_B | B_A | B_SRR | B_SLR | B_R | B_ZR | B_PLUS | B_RS | B_HOME | B_C)
static void apply(Pad *p) {              /* both halves -> the gamepad; g_lock held */
    static const struct { uint32_t bit; int b; } map[] = {
        {B_A, SDL_GAMEPAD_BUTTON_EAST}, {B_B, SDL_GAMEPAD_BUTTON_SOUTH}, {B_X, SDL_GAMEPAD_BUTTON_NORTH}, {B_Y, SDL_GAMEPAD_BUTTON_WEST}, {B_MINUS, SDL_GAMEPAD_BUTTON_BACK}, {B_PLUS, SDL_GAMEPAD_BUTTON_START},
        {B_HOME, SDL_GAMEPAD_BUTTON_GUIDE}, {B_CAP, SDL_GAMEPAD_BUTTON_MISC1}, {B_C, SDL_GAMEPAD_BUTTON_MISC2}, {B_LS, SDL_GAMEPAD_BUTTON_LEFT_STICK}, {B_RS, SDL_GAMEPAD_BUTTON_RIGHT_STICK},
        {B_L, SDL_GAMEPAD_BUTTON_LEFT_SHOULDER}, {B_R, SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER}, {B_UP, SDL_GAMEPAD_BUTTON_DPAD_UP}, {B_DOWN, SDL_GAMEPAD_BUTTON_DPAD_DOWN}, {B_LEFT, SDL_GAMEPAD_BUTTON_DPAD_LEFT},
        {B_RIGHT, SDL_GAMEPAD_BUTTON_DPAD_RIGHT}, {B_GL | B_SLL, SDL_GAMEPAD_BUTTON_LEFT_PADDLE1}, {B_SRL, SDL_GAMEPAD_BUTTON_LEFT_PADDLE2}, {B_GR | B_SRR, SDL_GAMEPAD_BUTTON_RIGHT_PADDLE1}, {B_SLR, SDL_GAMEPAD_BUTTON_RIGHT_PADDLE2}};
    uint32_t b = 0, out = 0, diff; float s[4] = {0, 0, 0, 0}; Sint16 ax[6];
    if (p->pro) { if (p->half[0]) { b = p->half[0]->btn; memcpy(s, p->half[0]->st, sizeof s); } }
    else {      /* a report of one Joy-Con has stray bits in the other side's places */
        if (p->half[0]) { b |= p->half[0]->btn & LEFT_BITS; s[0] = p->half[0]->st[0]; s[1] = p->half[0]->st[1]; }
        if (p->half[1]) { b |= p->half[1]->btn & RIGHT_BITS; s[2] = p->half[1]->st[2]; s[3] = p->half[1]->st[3]; }
    }
    if (!p->js) return;
    for (int i = 0; i < (int)(sizeof map / sizeof map[0]); i++) if (b & map[i].bit) out |= 1u << map[i].b;
    for (int i = 0; i < 4; i++) ax[i] = (Sint16)((i & 1 ? -s[i] : s[i]) * 32767.0f);      /* SDL: down is positive */
    ax[4] = b & B_ZL ? 32767 : -32768; ax[5] = b & B_ZR ? 32767 : -32768;
    diff = out ^ p->btn; p->btn = out;
    for (int i = 0; diff; i++, diff >>= 1) if (diff & 1) SDL_SetJoystickVirtualButton(p->js, i, (out >> i & 1) != 0);
    for (int i = 0; i < 6; i++) if (ax[i] != p->ax[i]) { p->ax[i] = ax[i]; SDL_SetJoystickVirtualAxis(p->js, i, ax[i]); }
}

/* ================================================================ reports */
static unsigned u16(const uint8_t *p) { return p[0] | p[1] << 8; }
static uint32_t u32(const uint8_t *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
static float stick(const uint16_t *c, int axis, int raw) {      /* c: centre x y, travel above x y, travel below x y */
    int d = raw - c[axis]; float v;
    if (d > -40 && d < 40) return 0;
    v = d > 0 ? (float)d / c[2 + axis] : (float)d / c[4 + axis];
    return v > 1 ? 1 : v < -1 ? -1 : v;
}
int s2_report(S2Link *l, const uint8_t *d, int n) {
    if (n < 0x3C || n > 0x50) return 0;
    AcquireSRWLockExclusive(&g_lock);
    l->btn = u32(d + 4);
    for (int k = 0; k < 2; k++) {
        const uint8_t *q = d + 10 + k * 3; const uint16_t *c = l->cal[l->pid == S2_PID_PRO ? k : 0];      /* a single Joy-Con has its stick's numbers in the first place */
        l->st[k * 2] = stick(c, 0, q[0] | (q[1] & 15) << 8); l->st[k * 2 + 1] = stick(c, 1, q[1] >> 4 | q[2] << 4);
    }
    l->battery = (int)u16(d + 0x1F);
    if (l->ready) apply(&g_pad[l->pad]);
    ReleaseSRWLockExclusive(&g_lock);
    return 1;
}
int s2_advert(const uint8_t *d, int n, const uint8_t host[6], int *pid) {
    static const uint8_t none[6];
    if (n < 16 || u16(d + 3) != S2_VID) return S2_IGNORE;
    *pid = (int)u16(d + 5);
    if (*pid != S2_PID_PRO && *pid != S2_PID_L && *pid != S2_PID_R) return S2_IGNORE;
    if (!memcmp(d + 10, none, 6)) return S2_PAIR;               /* Sync is held: no console in there */
    return memcmp(d + 10, host, 6) ? S2_IGNORE : S2_WAKE;       /* it calls its own console: this PC, or somebody's Switch 2 (left alone) */
}

static int fake_cmd(S2Link *l, const uint8_t *d, int n);

/* ================================================================ commands */
void s2_reply(S2Link *l, const uint8_t *d, int n) {
    if (l->rep_n || n < 2) return;                              /* one command at a time: the first answer counts */
    if (n > (int)sizeof l->rep) n = sizeof l->rep;
    memcpy(l->rep, d, (size_t)n); InterlockedExchange(&l->rep_n, n); SetEvent((HANDLE)l->ev);
}
static int command(S2Link *l, int cmd, int sub, const uint8_t *data, int n, int wait_ms) {      /* the answer's length, 0 = none */
    uint8_t f[64] = {(uint8_t)cmd, 0x91, 0x01, (uint8_t)sub, 0, (uint8_t)n, 0, 0}; ULONGLONG t0 = GetTickCount64();
    if (n) memcpy(f + 8, data, (size_t)n);
    ResetEvent((HANDLE)l->ev); InterlockedExchange(&l->rep_n, 0);
    if (l->gone || !l->write_cmd(l, f, n + 8)) return 0;
    while (wait_ms && !l->gone) {
        ULONGLONG el = GetTickCount64() - t0;
        if (el >= (ULONGLONG)wait_ms || WaitForSingleObject((HANDLE)l->ev, (DWORD)(wait_ms - el)) != WAIT_OBJECT_0) return 0;
        if (l->rep[0] == cmd) return (int)l->rep_n;
        ResetEvent((HANDLE)l->ev); InterlockedExchange(&l->rep_n, 0);      /* the late answer of an earlier command */
    }
    return 0;
}
static const uint8_t *memory(S2Link *l, uint32_t addr, int len) {      /* the controller's own memory, or NULL */
    uint8_t p[8] = {(uint8_t)len, 0x7E, 0, 0, (uint8_t)addr, (uint8_t)(addr >> 8), (uint8_t)(addr >> 16), (uint8_t)(addr >> 24)};
    int n = command(l, 0x02, 0x04, p, 8, 2000);
    return n >= 16 + len && l->rep[8] == len ? l->rep + 16 : NULL;
}
static int calibration(S2Link *l, int slot, uint32_t addr) {
    const uint8_t *d = memory(l, addr, 11); uint16_t c[6];
    if (!d || (d[0] == 0xFF && d[1] == 0xFF && d[2] == 0xFF)) return 0;
    for (int i = 0; i < 3; i++) { c[i * 2] = (uint16_t)(d[i * 3] | (d[i * 3 + 1] & 15) << 8); c[i * 2 + 1] = (uint16_t)(d[i * 3 + 1] >> 4 | d[i * 3 + 2] << 4); }
    for (int i = 2; i < 6; i++) if (c[i] <= 100) return 0;
    memcpy(l->cal[slot], c, sizeof c);
    return 1;
}
static void light(S2Link *l) { static const uint8_t pat[8] = {1, 3, 7, 15, 9, 5, 13, 6}; uint8_t p[4] = {pat[l->pad & 7], 0, 0, 0}; command(l, 0x09, 0x07, p, 4, 0); }
static int handshake(S2Link *l) {
    static const uint8_t feat[4] = {0xA7, 0, 0, 0}; uint8_t p[17];
    const uint8_t *id = memory(l, 0x13000, 0x40);
    if (!id) id = memory(l, 0x13000, 0x40);
    if (!id || u16(id + 18) != S2_VID) return 0;
    if (l->pairing) {                    /* it learns this PC's address; the keys are never used again (the link has no encryption) */
        int ok; p[0] = 0; p[1] = 2; memcpy(p + 2, l->host, 6); memcpy(p + 8, l->host, 6); ok = command(l, 0x15, 0x01, p, 14, 2000) > 0;
        for (int k = 0; k < 2 && ok; k++) { p[0] = 0; for (int i = 1; i < 17; i++) p[i] = (uint8_t)SDL_rand_bits(); ok = command(l, 0x15, k ? 0x02 : 0x04, p, 17, 2000) > 0; }
        if (ok) { p[0] = 0; ok = command(l, 0x15, 0x03, p, 1, 2000) > 0; }
        if (!ok) printf("nn::switch2: %s did not store this PC: it needs Sync again next time\n", pid_name(l->pid));
    }
    for (int k = 0; k < 2; k++) { static const uint16_t def[6] = {2048, 2048, 1200, 1200, 1200, 1200}; memcpy(l->cal[k], def, sizeof def); }
    if (!calibration(l, 0, 0x1FC042)) calibration(l, 0, 0x130A8);
    if (l->pid == S2_PID_PRO && !calibration(l, 1, 0x1FC062)) calibration(l, 1, 0x130E8);
    command(l, 0x0C, 0x02, feat, 4, 2000);
    return command(l, 0x0C, 0x04, feat, 4, 2000) > 0 && !l->gone;
}
static void rumble_packet(uint8_t *o, int seq, float lo, float hi) {      /* 33 bytes: 0, then twice a head and three samples of 40 bits */
    float sum = lo + hi, k = sum > 1 ? 0.98f / sum : 0.98f; uint64_t s;
    s = 385ull | (uint64_t)(lo * k * 1023.0f + 0.5f) << 10 | 481ull << 20 | (uint64_t)(hi * k * 1023.0f + 0.5f) << 30;      /* 160 Hz and 320 Hz */
    o[0] = 0;
    for (int b = 0; b < 2; b++) { uint8_t *q = o + 1 + b * 16; q[0] = (uint8_t)(0x70 | (seq & 15)); for (int i = 0; i < 3; i++) for (int j = 0; j < 5; j++) q[1 + i * 5 + j] = (uint8_t)(s >> (8 * j)); }
}
void s2_run(S2Link *l) {
    char t[96]; int seq = 0, silent = 0; ULONGLONG lit = 0;
    l->ev = CreateEventA(NULL, TRUE, FALSE, NULL); l->ready = 0; l->rep_n = 0;
    s2_say("connecting", pid_name(l->pid));
    if (handshake(l) && join(l) >= 0 && l->start_input(l)) {
        if (l->write_cmd != fake_cmd) remember_known(); snprintf(t, sizeof t, "%s", pid_name(l->pid)); s2_say(l->pairing ? "paired" : "connected", t);
        while (!l->gone) {
            ULONGLONG now = GetTickCount64(); LONG r = g_pad[l->pad].rumble; uint8_t pk[33];
            if (now - lit >= 1000) { light(l); lit = now; }     /* without a write every few seconds the controller hangs up */
            if (r || silent) { rumble_packet(pk, seq++, (float)(r >> 16) / 32767.0f, (float)(r & 0xFFFF) / 65535.0f); l->write_rumble(l, pk, 33); silent = r ? 3 : silent - 1; }
            Sleep(15);
        }
        leave(l); s2_say("gone", pid_name(l->pid));
    } else { leave(l); if (!l->gone) s2_say("failed", pid_name(l->pid)); }
    InterlockedExchange(&l->gone, 1);
    CloseHandle((HANDLE)l->ev); l->ev = NULL;
}
int s2_start(int always) {
    static int on; const char *e = getenv("SSBU_SWITCH2");
    if (on) return 1;
    if ((e && e[0] == '0') || (!always && !s2_known())) return 0;
    on = s2_transport_start();
    return on;
}

/* ================================================================ self-test: a pretend controller answers the commands */
typedef struct { int cmds, input, lights, pairs, order_ok, rumbles; uint8_t last_rumble[33]; int stop_after; } Fake;
static int fake_cmd(S2Link *l, const uint8_t *d, int n) {
    Fake *f = l->os; uint8_t r[96] = {d[0], 1}; f->cmds++;
    if (d[0] == 0x02) {
        uint32_t a = u32(d + 12); int len = d[8]; r[8] = (uint8_t)len; uint8_t *m = r + 16;
        if (a == 0x13000) { m[18] = 0x7E; m[19] = 0x05; m[20] = (uint8_t)l->pid; m[21] = (uint8_t)(l->pid >> 8); }
        else if (a == 0x1FC042) memset(m, 0xFF, (size_t)len);                 /* never calibrated by its owner: the factory's numbers */
        else { static const uint16_t w[6] = {2000, 2100, 1500, 1400, 1600, 1300}; for (int i = 0; i < 3; i++) { m[i * 3] = (uint8_t)w[i * 2]; m[i * 3 + 1] = (uint8_t)(w[i * 2] >> 8 | (w[i * 2 + 1] & 15) << 4); m[i * 3 + 2] = (uint8_t)(w[i * 2 + 1] >> 4); } }
        s2_reply(l, r, 16 + len); return 1;
    }
    if (d[0] == 0x15) { static const uint8_t want[4] = {1, 4, 2, 3}; f->order_ok += d[3] == want[f->pairs & 3]; f->pairs++; if (d[3] == 1) f->order_ok += !memcmp(d + 10, l->host, 6) && !memcmp(d + 16, l->host, 6); }
    if (d[0] == 0x09) { f->lights++; return 1; }                               /* (no answer is waited for) */
    s2_reply(l, r, 16); (void)n; return 1;
}
static int fake_rumble(S2Link *l, const uint8_t *d, int n) { Fake *f = l->os; f->rumbles++; if (f->rumbles == 1) memcpy(f->last_rumble, d, (size_t)n); return 1; }
static int fake_input(S2Link *l) { ((Fake *)l->os)->input = 1; return 1; }
static DWORD WINAPI fake_thread(LPVOID a) { s2_run(a); return 0; }
static void fake_report(S2Link *l, uint32_t btn, int lx, int ly, int rx, int ry) {
    uint8_t d[63] = {0}; btn |= 0xE0000000u; for (int i = 0; i < 4; i++) d[4 + i] = (uint8_t)(btn >> (8 * i));
    d[10] = (uint8_t)lx; d[11] = (uint8_t)(lx >> 8 | (ly & 15) << 4); d[12] = (uint8_t)(ly >> 4); d[13] = (uint8_t)rx; d[14] = (uint8_t)(rx >> 8 | (ry & 15) << 4); d[15] = (uint8_t)(ry >> 4);
    s2_report(l, d, 63);
}
int s2_selftest(void) {
    int bad = 0; static const uint8_t host[6] = {1, 2, 3, 4, 5, 6}; uint8_t ad[20] = {0}; int pid = 0; S2Link l[3]; Fake f[3]; HANDLE t[3];
#define CK(c, what) do { int ok_ = (c); if (!ok_) bad++; printf("switch2 test: %s: %s\n", ok_ ? "ok" : "FAILED", what); } while (0)
    ad[3] = 0x7E; ad[4] = 0x05; ad[5] = 0x69; ad[6] = 0x20;
    CK(s2_advert(ad, 20, host, &pid) == S2_PAIR && pid == S2_PID_PRO, "Sync held: pairs");
    memcpy(ad + 10, host, 6); CK(s2_advert(ad, 20, host, &pid) == S2_WAKE, "calls this PC: connects");
    ad[10] = 99; CK(s2_advert(ad, 20, host, &pid) == S2_IGNORE, "calls another console: left alone");
    ad[5] = 0x11; CK(s2_advert(ad, 20, host, &pid) == S2_IGNORE && s2_advert(ad, 9, host, &pid) == S2_IGNORE, "another device or a short message: left alone");
    memset(l, 0, sizeof l); memset(f, 0, sizeof f);
    for (int i = 0; i < 3; i++) { l[i].pid = i == 0 ? S2_PID_PRO : i == 1 ? S2_PID_L : S2_PID_R; l[i].pairing = i == 0; memcpy(l[i].host, host, 6); l[i].os = &f[i]; l[i].write_cmd = fake_cmd; l[i].write_rumble = fake_rumble; l[i].start_input = fake_input; }
    for (int i = 0; i < 3; i++) { t[i] = CreateThread(NULL, 0, fake_thread, &l[i], 0, NULL); for (int k = 0; k < 200 && !f[i].input; k++) Sleep(10); }
    CK(f[0].input && f[1].input && f[2].input, "all three finish their hello");
    CK(f[0].pairs == 4 && f[0].order_ok == 5 && !f[1].pairs, "only the one in Sync learns this PC, in the right order");
    CK(l[0].cal[0][0] == 2000 && l[0].cal[0][1] == 2100 && l[0].cal[1][2] == 1500 && l[0].cal[1][5] == 1300, "stick numbers read from the factory's place");
    CK(l[1].pad == l[2].pad && l[0].pad != l[1].pad, "left and right Joy-Con 2 are one pad, the Pro Controller another");
    Pad *p = &g_pad[l[0].pad], *j = &g_pad[l[1].pad]; SDL_Gamepad *g = SDL_OpenGamepad(p->id), *h = SDL_OpenGamepad(j->id);
    CK(g && h, "SDL takes both as gamepads"); if (!g || !h) return bad + 1;
    CK(SDL_GetGamepadType(g) == SDL_GAMEPAD_TYPE_NINTENDO_SWITCH_PRO && SDL_GetGamepadType(h) == SDL_GAMEPAD_TYPE_NINTENDO_SWITCH_JOYCON_PAIR, "as Switch controllers");
    CK(SDL_GetGamepadButtonLabel(g, SDL_GAMEPAD_BUTTON_EAST) == SDL_GAMEPAD_BUTTON_LABEL_A && SDL_GetGamepadButtonLabel(g, SDL_GAMEPAD_BUTTON_NORTH) == SDL_GAMEPAD_BUTTON_LABEL_X, "A is on the right, X on top");
    SDL_UpdateGamepads(); CK(!SDL_GetGamepadAxis(g, SDL_GAMEPAD_AXIS_LEFT_TRIGGER) && !SDL_GetGamepadButton(g, SDL_GAMEPAD_BUTTON_EAST), "nothing is pressed at the start");
    fake_report(&l[0], B_A | B_ZL | B_UP | B_HOME, 2000 + 1500, 2100, 2000, 2100 + 700); SDL_UpdateGamepads();
    CK(SDL_GetGamepadButton(g, SDL_GAMEPAD_BUTTON_EAST) && !SDL_GetGamepadButton(g, SDL_GAMEPAD_BUTTON_SOUTH) && SDL_GetGamepadButton(g, SDL_GAMEPAD_BUTTON_DPAD_UP) && SDL_GetGamepadButton(g, SDL_GAMEPAD_BUTTON_GUIDE), "A, up and Home arrive");
    CK(SDL_GetGamepadAxis(g, SDL_GAMEPAD_AXIS_LEFT_TRIGGER) > 32000 && !SDL_GetGamepadAxis(g, SDL_GAMEPAD_AXIS_RIGHT_TRIGGER), "ZL pressed, ZR not");
    CK(SDL_GetGamepadAxis(g, SDL_GAMEPAD_AXIS_LEFTX) > 32700 && !SDL_GetGamepadAxis(g, SDL_GAMEPAD_AXIS_LEFTY) && abs(SDL_GetGamepadAxis(g, SDL_GAMEPAD_AXIS_RIGHTY) + 16383) < 200, "sticks: full right, and half way up");
    fake_report(&l[1], B_L | B_A | B_DOWN, 2000 - 1600, 2100, 500, 500); fake_report(&l[2], B_B | B_UP | B_PLUS, 500, 500, 2000, 2100 - 1300); SDL_UpdateGamepads();
    CK(SDL_GetGamepadButton(h, SDL_GAMEPAD_BUTTON_LEFT_SHOULDER) && SDL_GetGamepadButton(h, SDL_GAMEPAD_BUTTON_DPAD_DOWN) && SDL_GetGamepadButton(h, SDL_GAMEPAD_BUTTON_SOUTH) && SDL_GetGamepadButton(h, SDL_GAMEPAD_BUTTON_START)
        && !SDL_GetGamepadButton(h, SDL_GAMEPAD_BUTTON_EAST) && !SDL_GetGamepadButton(h, SDL_GAMEPAD_BUTTON_DPAD_UP), "a Joy-Con pair: each side's own buttons only");
    CK(SDL_GetGamepadAxis(h, SDL_GAMEPAD_AXIS_LEFTX) < -32700 && SDL_GetGamepadAxis(h, SDL_GAMEPAD_AXIS_RIGHTY) > 32700, "a Joy-Con pair: both sticks");
    SDL_RumbleGamepad(g, 0xFFFF, 0, 200); Sleep(80); { const uint8_t *q = f[0].last_rumble; uint64_t s = q[2] | (uint64_t)q[3] << 8 | (uint64_t)q[4] << 16 | (uint64_t)q[5] << 24 | (uint64_t)q[6] << 32;
        CK(f[0].rumbles > 1 && q[0] == 0 && (s & 1023) == 385 && (s >> 10 & 1023) > 990 && (s >> 20 & 1023) == 481 && !(s >> 30), "rumble goes out in the right shape"); }
    SDL_RumbleGamepad(g, 0, 0, 0); Sleep(120); { int n = f[0].rumbles; Sleep(80); CK(f[0].rumbles == n && !f[1].rumbles, "and stops again; the other pad stays still"); }
    Sleep(1000); CK(f[0].lights >= 2, "the light is written again every second (it keeps the connection)");
    InterlockedExchange(&l[2].gone, 1); WaitForSingleObject(t[2], 3000); SDL_UpdateGamepads();
    CK(SDL_GamepadConnected(h) && !SDL_GetGamepadButton(h, SDL_GAMEPAD_BUTTON_SOUTH) && SDL_GetGamepadButton(h, SDL_GAMEPAD_BUTTON_LEFT_SHOULDER), "right Joy-Con off: its buttons are let go, the left one stays");
    InterlockedExchange(&l[1].gone, 1); InterlockedExchange(&l[0].gone, 1); WaitForMultipleObjects(2, t, TRUE, 3000); SDL_UpdateGamepads();
    CK(!SDL_GamepadConnected(g) && !SDL_GamepadConnected(h), "all off: the gamepads are gone");
    SDL_CloseGamepad(g); SDL_CloseGamepad(h); for (int i = 0; i < 3; i++) CloseHandle(t[i]);
#undef CK
    printf("switch2 test: %d failed\n", bad);
    return bad;
}
static S2Link g_pre; static Fake g_pref;
void s2_pretend(unsigned b, double lx, double ly, double rx, double ry) {
    static int on;
    if (!on) {
        on = 1; g_pre.pid = S2_PID_PRO; g_pre.os = &g_pref; g_pre.write_cmd = fake_cmd; g_pre.write_rumble = fake_rumble; g_pre.start_input = fake_input;
        CloseHandle(CreateThread(NULL, 0, fake_thread, &g_pre, 0, NULL)); for (int i = 0; i < 200 && !g_pref.input; i++) Sleep(10);
    }
    fake_report(&g_pre, b, 2000 + (int)(lx * (lx > 0 ? 1500 : 1600)), 2100 + (int)(ly * (ly > 0 ? 1400 : 1300)), 2000 + (int)(rx * (rx > 0 ? 1500 : 1600)), 2100 + (int)(ry * (ry > 0 ? 1400 : 1300)));
}
#ifndef _WIN32                           /* the connecting is Windows' only so far: elsewhere the system has to bring these controllers (Linux 7.4 has a driver of its own) */
int s2_transport_start(void) { return 0; }
void s2_stop(void) {}
#endif
