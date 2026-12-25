/* nnpad_serve.c: `<exe> --pad-serve`: the launcher's Controllers page talks to the game's own controller code, so the page
 * shows and changes exactly what the game will do. No game is started. One line per message, parts divided by tabs.
 *
 * Out (each line starts with @, everything else is the log):
 *   @ready <controllers.ini>       @pads <count>, then per pad: @pad <index> <player> <kind> <name> <fixed player or -1>
 *   @state <index> <buttons, hex> <lx> <ly> <rx> <ry>            as the game sees it (buttons = the 24 targets of nnpad.h)
 *   @map <index> <target> <0 built-in, 1 changed, 2 this one only> <what it is on>     @mapend <index>
 *   @bind <index> <target> <wait|done|cancel>    @key <target> <keys>    @keyend    @badkey <target>
 *   @switch2 <state> <text>        @pair <state> <text>
 * In:
 *   map <index>   bind <index> <target>   stop   default <index> <target>   reset <index>   player <index> <0..7|-1>
 *   rumble <index>   keys   key <target> <virtual key>   keydefault <target>   keyreset   connect   quit
 * It ends when its input ends, so it never outlives the launcher. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <windows.h>
#include "nnpad.h"
#include "nnswitch2.h"

void nnpad_vk_name(int vk, char *o, int n);
const char *nnpad_config_path(void);
int  nnpad_kb_default(int idx);

static SRWLOCK g_out = SRWLOCK_INIT;
static void tell(const char *fmt, ...) {
    char b[600]; int n; va_list a;
    va_start(a, fmt); n = vsnprintf(b, sizeof b - 2, fmt, a); va_end(a);
    if (n < 0) return;
    if (n > (int)sizeof b - 3) n = (int)sizeof b - 3;
    b[n++] = '\n';
    AcquireSRWLockExclusive(&g_out); fwrite(b, 1, (size_t)n, stdout); fflush(stdout); ReleaseSRWLockExclusive(&g_out);
}

/* ---------------------------------------------------------------- the launcher's lines */
static char g_in[64][200]; static volatile LONG g_head, g_tail, g_eof;
static DWORD WINAPI reader(LPVOID unused) {
    char b[200]; (void)unused;
    while (fgets(b, sizeof b, stdin)) {
        size_t n = strlen(b);
        while (n && (b[n - 1] == '\n' || b[n - 1] == '\r')) b[--n] = 0;
        while (g_head - g_tail >= 64) Sleep(2);
        memcpy(g_in[g_head & 63], b, sizeof b); InterlockedExchange(&g_head, g_head + 1);
    }
    InterlockedExchange(&g_eof, 1);
    return 0;
}

/* ---------------------------------------------------------------- names as they are printed on the controller */
static void friendly_one(int type, const char *s, char *o, size_t n) {
    static const struct { const char *src, *xbox, *ps, *sw, *other; } T[] = {
        {"south", "A", "Cross", "B", "Bottom button"}, {"east", "B", "Circle", "A", "Right button"}, {"west", "X", "Square", "Y", "Left button"}, {"north", "Y", "Triangle", "X", "Top button"},
        {"back", "View", "Create / Share", "Minus", "Back"}, {"start", "Menu", "Options", "Plus", "Start"}, {"leftshoulder", "LB", "L1", "L", "Left shoulder"}, {"rightshoulder", "RB", "R1", "R", "Right shoulder"},
        {"lefttrigger", "LT", "L2", "ZL", "Left trigger"}, {"righttrigger", "RT", "R2", "ZR", "Right trigger"}, {"leftstick", "Left stick press", "L3", "Left stick press", "Left stick press"}, {"rightstick", "Right stick press", "R3", "Right stick press", "Right stick press"},
        {"dpup", "Up", "Up", "Up", "Up"}, {"dpdown", "Down", "Down", "Down", "Down"}, {"dpleft", "Left", "Left", "Left", "Left"}, {"dpright", "Right", "Right", "Right", "Right"},
        {"leftx-", "Left stick left", "Left stick left", "Left stick left", "Left stick left"}, {"leftx+", "Left stick right", "Left stick right", "Left stick right", "Left stick right"}, {"lefty-", "Left stick up", "Left stick up", "Left stick up", "Left stick up"}, {"lefty+", "Left stick down", "Left stick down", "Left stick down", "Left stick down"},
        {"rightx-", "Right stick left", "Right stick left", "Right stick left", "Right stick left"}, {"rightx+", "Right stick right", "Right stick right", "Right stick right", "Right stick right"}, {"righty-", "Right stick up", "Right stick up", "Right stick up", "Right stick up"}, {"righty+", "Right stick down", "Right stick down", "Right stick down", "Right stick down"},
        {"leftpaddle1", "Paddle P3", "Left paddle", "GL", "Left paddle"}, {"rightpaddle1", "Paddle P1", "Right paddle", "GR", "Right paddle"}, {"leftpaddle2", "Paddle P4", "Left paddle 2", "Left SR", "Left paddle 2"}, {"rightpaddle2", "Paddle P2", "Right paddle 2", "Right SL", "Right paddle 2"},
        {"misc2", "Extra button", "Extra button", "C", "Extra button"}, {"touchpad", "Touchpad", "Touchpad", "Touchpad", "Touchpad"}, {"none", "Nothing", "Nothing", "Nothing", "Nothing"}};
    int k; char e[8] = "";
    for (int i = 0; i < (int)(sizeof T / sizeof T[0]); i++) if (!strcmp(s, T[i].src)) { snprintf(o, n, "%s", type == 0 ? T[i].xbox : type == 1 ? T[i].ps : type == 2 ? T[i].sw : T[i].other); return; }
    if (sscanf(s, "button%d", &k) == 1) snprintf(o, n, "Button %d", k + 1);
    else if (sscanf(s, "axis%d%1[+-]", &k, e) >= 1) snprintf(o, n, "Axis %d%s", k + 1, e);
    else if (!strncmp(s, "hat", 3)) { const char *d = s + 3; while (*d >= '0' && *d <= '9') d++; snprintf(o, n, "Hat %s", d); }
    else snprintf(o, n, "%s", s);
}
static int parts(const char *list, char out[4][40]) {    /* "east, dpup" -> the single names */
    int n = 0; const char *p = list;
    while (*p && n < 4) { size_t k; while (*p == ' ' || *p == ',') p++; k = strcspn(p, ","); if (!k) break; if (k > 39) k = 39; memcpy(out[n], p, k); out[n][k] = 0; while (k && out[n][k - 1] == ' ') out[n][--k] = 0; n++; p += strcspn(p, ","); }
    return n;
}

/* ---------------------------------------------------------------- a controller's buttons. A change counts for every controller of its kind: people have one or two of the same, and the
 * same pad has another number over a cable than over Bluetooth */
static NnPadDev g_dev[16]; static int g_n;
static NnPadDev *pad_of(int index) { for (int i = 0; i < g_n; i++) if (g_dev[i].index == index) return &g_dev[i]; return NULL; }
static void put(int ix, int t, const char *src) {        /* NULL = the built-in one */
    char now[160];
    if (nnpad_scope_text(ix, 0, t, now, sizeof now)) nnpad_target_set(ix, 0, t, NULL);
    if (nnpad_scope_text(ix, 1, t, now, sizeof now)) nnpad_target_set(ix, 1, t, NULL);
    if (!src) return;
    nnpad_target_text(ix, t, now, sizeof now);
    if (strcmp(now, src)) nnpad_target_set(ix, 1, t, src);       /* (putting back what was there leaves no line in the file) */
}
static void give(int ix, int t, const char *src) {       /* src now does t. What it did before gets what t had: no button is lost */
    char had[160], old[4][40], now[160], p[4][40], list[180]; int nold, n;
    if (nnpad_target_text(ix, t, had, sizeof had) < 0) return;
    nold = parts(had, old);
    for (int i = 0; i < nold; i++) if (!strcmp(old[i], src)) { if (nold > 1) put(ix, t, src); return; }
    for (int u = 0; u < 24; u++) {
        int hit = 0, o = 0; if (u == t || nnpad_target_text(ix, u, now, sizeof now) < 0) continue;
        n = parts(now, p); list[0] = 0;
        for (int i = 0; i < n; i++) {
            const char *w = p[i];
            if (!strcmp(w, src)) { hit = 1; w = nold && strcmp(old[0], "none") ? old[0] : NULL; }
            if (w) o += snprintf(list + o, sizeof list - (size_t)o, "%s%s", o ? ", " : "", w);
        }
        if (hit) put(ix, u, o ? list : "none");
    }
    put(ix, t, src);
}
static void send_map(int ix) {
    const NnPadDev *d = pad_of(ix); char s[160], p[4][40], f[40], line[200];
    if (!d) return;
    for (int t = 0; t < 24; t++) {
        int from = nnpad_target_text(ix, t, s, sizeof s), n = parts(s, p), o = 0;
        line[0] = 0;
        for (int i = 0; i < n; i++) { friendly_one(d->type, p[i], f, sizeof f); o += snprintf(line + o, sizeof line - (size_t)o, "%s%s", i ? " or " : "", f); }
        tell("@map\t%d\t%d\t%d\t%s", ix, t, from, line);
    }
    tell("@mapend\t%d", ix);
}
static void send_pads(void) {
    tell("@pads\t%d", g_n);
    for (int i = 0; i < g_n; i++) { char nm[80]; snprintf(nm, sizeof nm, "%s", g_dev[i].name); for (char *c = nm; *c; c++) if ((unsigned char)*c < 32) *c = ' '; tell("@pad\t%d\t%d\t%s\t%s\t%d", g_dev[i].index, g_dev[i].player, nnpad_type_key(g_dev[i].type), nm, nnpad_player_cfg(g_dev[i].index)); }
}

/* ---------------------------------------------------------------- the keyboard */
static void send_keys(void) { char t[80]; for (int i = 0; i < 24; i++) { nnpad_kb_text(i, t, sizeof t); tell("@key\t%d\t%s", i, t); } tell("@keyend"); }
static void give_key(int t, int vk) {                    /* swapped like the buttons */
    char nm[16]; int had;
    if (t < 0 || t > 23) return;
    nnpad_vk_name(vk, nm, sizeof nm);
    if (!vk || !strncmp(nm, "0x", 2) || vk == VK_ESCAPE || vk == VK_TAB || (vk >= VK_F1 && vk <= VK_F12)) { tell("@badkey\t%d", t); return; }      /* no name in the file, or a key of the game window itself */
    had = nnpad_kb_vk(t);
    if (had == vk) return;
    for (int u = 0; u < 24; u++) for (int k = 0; u != t && k < 3; k++) if (nnpad_kb_vk_at(u, k) == vk) { nnpad_kb_bind(u, had); break; }
    nnpad_kb_bind(t, vk);
}

/* ---------------------------------------------------------------- the first Switch's controllers: Bluetooth pairing without a trip to Windows' settings */
#ifdef _WIN32
#include <bluetoothapis.h>
static volatile LONG g_pair_on;
typedef struct { HMODULE m;
    HBLUETOOTH_RADIO_FIND (WINAPI *radio)(const BLUETOOTH_FIND_RADIO_PARAMS *, HANDLE *); BOOL (WINAPI *radio_end)(HBLUETOOTH_RADIO_FIND);
    HBLUETOOTH_DEVICE_FIND (WINAPI *first)(const BLUETOOTH_DEVICE_SEARCH_PARAMS *, BLUETOOTH_DEVICE_INFO *); BOOL (WINAPI *next)(HBLUETOOTH_DEVICE_FIND, BLUETOOTH_DEVICE_INFO *); BOOL (WINAPI *end)(HBLUETOOTH_DEVICE_FIND);
    DWORD (WINAPI *reg)(const BLUETOOTH_DEVICE_INFO *, HBLUETOOTH_AUTHENTICATION_REGISTRATION *, PFN_AUTHENTICATION_CALLBACK_EX, PVOID); BOOL (WINAPI *unreg)(HBLUETOOTH_AUTHENTICATION_REGISTRATION);
    DWORD (WINAPI *auth)(HWND, HANDLE, BLUETOOTH_DEVICE_INFO *, PBLUETOOTH_OOB_DATA_INFO, AUTHENTICATION_REQUIREMENTS); DWORD (WINAPI *answer)(HANDLE, PBLUETOOTH_AUTHENTICATE_RESPONSE);
    DWORD (WINAPI *service)(HANDLE, const BLUETOOTH_DEVICE_INFO *, const GUID *, DWORD); } Bt;
static Bt g_bt;
static BOOL CALLBACK on_auth(LPVOID u, PBLUETOOTH_AUTHENTICATION_CALLBACK_PARAMS p) {      /* "yes": the person just pressed Connect, and holds the controller's Sync button */
    BLUETOOTH_AUTHENTICATE_RESPONSE r; memset(&r, 0, sizeof r);
    r.bthAddressRemote = p->deviceInfo.Address; r.authMethod = p->authenticationMethod;
    if (p->authenticationMethod == BLUETOOTH_AUTHENTICATION_METHOD_NUMERIC_COMPARISON) r.numericCompInfo.NumericValue = p->Numeric_Value;
    g_bt.answer((HANDLE)u, &r);
    return TRUE;
}
static int ours(const WCHAR *w, char *o, int n) {        /* only controllers of the Switch, by name; everything else around stays untouched */
    static const char *const names[] = {"Pro Controller", "Joy-Con (L)", "Joy-Con (R)", "NES Controller (L)", "NES Controller (R)", "SNES Controller", "N64 Controller"};
    if (WideCharToMultiByte(CP_UTF8, 0, w, -1, o, n, NULL, NULL) <= 0) return 0;
    for (int i = 0; i < (int)(sizeof names / sizeof names[0]); i++) if (!strcmp(o, names[i])) return 1;
    return 0;
}
static DWORD WINAPI pair_thread(LPVOID unused) {
    static const GUID hid = {0x00001124, 0x0000, 0x1000, {0x80, 0x00, 0x00, 0x80, 0x5F, 0x9B, 0x34, 0xFB}};
    ULONGLONG until = GetTickCount64() + 60000; int done = 0, told_known = 0; (void)unused;
    BLUETOOTH_FIND_RADIO_PARAMS rp = {sizeof rp}; HANDLE radio = NULL; HBLUETOOTH_RADIO_FIND rf = NULL;
    if (!g_bt.m && (g_bt.m = LoadLibraryA("bthprops.cpl")) != NULL) {
#define F(field, name) g_bt.field = (void *)GetProcAddress(g_bt.m, name)
        F(radio, "BluetoothFindFirstRadio"); F(radio_end, "BluetoothFindRadioClose"); F(first, "BluetoothFindFirstDevice"); F(next, "BluetoothFindNextDevice"); F(end, "BluetoothFindDeviceClose"); F(reg, "BluetoothRegisterForAuthenticationEx");
        F(unreg, "BluetoothUnregisterAuthentication"); F(auth, "BluetoothAuthenticateDeviceEx"); F(answer, "BluetoothSendAuthenticationResponseEx"); F(service, "BluetoothSetServiceState");
#undef F
    }
    if (g_bt.radio && g_bt.radio_end && g_bt.first && g_bt.next && g_bt.end && g_bt.reg && g_bt.unreg && g_bt.auth && g_bt.answer && g_bt.service) rf = g_bt.radio(&rp, &radio);
    if (!rf) { tell("@pair\tnobluetooth\t"); InterlockedExchange(&g_pair_on, 0); return 0; }
    g_bt.radio_end(rf); tell("@pair\tlooking\t");
    while (GetTickCount64() < until && !done) {
        BLUETOOTH_DEVICE_SEARCH_PARAMS sp = {sizeof sp, TRUE, FALSE, TRUE, TRUE, TRUE, 3, radio}; BLUETOOTH_DEVICE_INFO di = {sizeof di}; char nm[80]; HBLUETOOTH_DEVICE_FIND df = g_bt.first(&sp, &di);      /* one round is about 4 seconds */
        if (!df) { Sleep(500); continue; }
        do {
            HBLUETOOTH_AUTHENTICATION_REGISTRATION h = 0; DWORD e;
            if (!ours(di.szName, nm, sizeof nm) || di.fConnected) continue;
            if (di.fAuthenticated) { if (!told_known++) tell("@pair\tknown\t%s", nm); continue; }      /* paired before: a press on it is enough */
            tell("@pair\tpairing\t%s", nm);
            if ((e = g_bt.reg(&di, &h, on_auth, radio)) == ERROR_SUCCESS) { e = g_bt.auth(NULL, radio, &di, NULL, MITMProtectionNotRequired); g_bt.unreg(h); }
            if (e == ERROR_SUCCESS) e = g_bt.service(radio, &di, &hid, BLUETOOTH_SERVICE_ENABLE);
            tell("@pair\t%s\t%s", e == ERROR_SUCCESS ? "paired" : "failed", nm); printf("pad-serve: pairing %s: result %lu\n", nm, (unsigned long)e); done |= e == ERROR_SUCCESS;
        } while (g_bt.next(df, &di));
        g_bt.end(df);
    }
    CloseHandle(radio); if (!done) tell("@pair\tstopped\t");
    InterlockedExchange(&g_pair_on, 0);
    return 0;
}
static void pair_start(void) { if (!InterlockedExchange(&g_pair_on, 1)) { HANDLE h = CreateThread(NULL, 0, pair_thread, NULL, 0, NULL); if (h) CloseHandle(h); } }
#else
static void pair_start(void) { tell("@pair\tsystem\t"); }      /* Linux: the desktop's own Bluetooth settings pair them */
#endif

/* ---------------------------------------------------------------- */
int nnpad_serve(int pretend) {
    ULONGLONG t0 = 0, rumble_end = 0, bind_end = 0; int bind_ix = -1, bind_t = 0, rumble_p = -1; char s2a[24] = "", s2b[160] = ""; NnPadState last[8]; uint32_t last_b[8]; HANDLE th;
    memset(last, 0, sizeof last); memset(last_b, 0, sizeof last_b);
    if (!nnpad_init()) { tell("@error\tthe controller part did not start"); return 1; }
    if ((th = CreateThread(NULL, 0, reader, NULL, 0, NULL)) != NULL) CloseHandle(th);
    tell("@ready\t%s", nnpad_config_path());
    send_keys(); g_n = -1;
    while (!g_eof || g_head != g_tail) {
        NnPadDev d[16]; int n, same; ULONGLONG now = GetTickCount64(); char a[24], b[160], src[40];
        nnpad_poll(1);
        n = nnpad_list(d, 16); same = n == g_n;
        for (int i = 0; same && i < n; i++) same = d[i].index == g_dev[i].index && d[i].player == g_dev[i].player && d[i].type == g_dev[i].type && !strcmp(d[i].name, g_dev[i].name);
        if (!same) { g_n = n; memcpy(g_dev, d, sizeof d); send_pads(); for (int i = 0; i < n; i++) send_map(d[i].index); }
        if (g_head != g_tail) {
            char l[200], *w[4] = {"", "0", "0", "0"}; int k = 0, x, y;
            memcpy(l, g_in[g_tail & 63], sizeof l); InterlockedExchange(&g_tail, g_tail + 1);
            for (char *t = strtok(l, " \t"); t && k < 4; t = strtok(NULL, " \t")) w[k++] = t;
            x = atoi(w[1]); y = atoi(w[2]);
            if (!strcmp(w[0], "quit")) break;
            else if (!strcmp(w[0], "map")) send_map(x);
            else if (!strcmp(w[0], "bind") && pad_of(x) && y >= 0 && y < 24) { bind_ix = x; bind_t = y; bind_end = now + 10000; nnpad_capture_begin(x); tell("@bind\t%d\t%d\twait", x, y); }
            else if (!strcmp(w[0], "stop") && bind_ix >= 0) bind_end = 0;
            else if (!strcmp(w[0], "default") && y >= 0 && y < 24) { put(x, y, NULL); send_map(x); }
            else if (!strcmp(w[0], "reset")) { for (int t = 0; t < 24; t++) put(x, t, NULL); send_map(x); }
            else if (!strcmp(w[0], "player")) { nnpad_player_assign(x, y); g_n = -1; }
            else if (!strcmp(w[0], "rumble") && pad_of(x) && pad_of(x)->player >= 0) { rumble_p = pad_of(x)->player; rumble_end = now + 400; nnpad_rumble(rumble_p, 0.6f, 0.4f); }
            else if (!strcmp(w[0], "keys")) send_keys();
            else if (!strcmp(w[0], "key")) { give_key(x, y); send_keys(); }
            else if (!strcmp(w[0], "keydefault") && x >= 0 && x < 24) { nnpad_kb_reset(x); send_keys(); }
            else if (!strcmp(w[0], "keyreset")) { for (int t = 0; t < 24; t++) nnpad_kb_reset(t); send_keys(); }
            else if (!strcmp(w[0], "connect")) { if (!pretend) { if (!s2_start(1)) tell("@switch2\tnone\t"); pair_start(); } }
            else if (!strcmp(w[0], "pretend") && pretend) s2_pretend((unsigned)strtoul(w[1], NULL, 16), atof(w[2]), atof(w[3]), 0, 0);
        }
        if (bind_ix >= 0) {
            int r = nnpad_capture_poll(src, sizeof src);
            if (!r && now >= bind_end) r = 2;
            if (r) { nnpad_capture_end(); if (r == 1) { give(bind_ix, bind_t, src); send_map(bind_ix); } tell("@bind\t%d\t%d\t%s", bind_ix, bind_t, r == 1 ? "done" : "cancel"); bind_ix = -1; }
        }
        if (rumble_p >= 0 && now >= rumble_end) { nnpad_rumble(rumble_p, 0, 0); rumble_p = -1; }
        if (now - t0 >= 30) {
            t0 = now;
            for (int i = 0; i < g_n; i++) {
                NnPadState s; uint32_t bits; int p = g_dev[i].player;
                if (p < 0 || p > 7 || !nnpad_get(p, &s)) continue;
                bits = (uint32_t)(s.buttons & 0xFFFF);
                if (s.lx < -16000) bits |= 1u << 16; if (s.ly > 16000) bits |= 1u << 17; if (s.lx > 16000) bits |= 1u << 18; if (s.ly < -16000) bits |= 1u << 19;
                if (s.rx < -16000) bits |= 1u << 20; if (s.ry > 16000) bits |= 1u << 21; if (s.rx > 16000) bits |= 1u << 22; if (s.ry < -16000) bits |= 1u << 23;
                if (bits == last_b[p] && abs(s.lx - last[p].lx) + abs(s.ly - last[p].ly) + abs(s.rx - last[p].rx) + abs(s.ry - last[p].ry) < 600) continue;
                last[p] = s; last_b[p] = bits; tell("@state\t%d\t%x\t%d\t%d\t%d\t%d", g_dev[i].index, bits, s.lx, s.ly, s.rx, s.ry);
            }
            s2_status(a, sizeof a, b, sizeof b);
            if (strcmp(a, s2a) || strcmp(b, s2b)) { memcpy(s2a, a, sizeof a); memcpy(s2b, b, sizeof b); tell("@switch2\t%s\t%s", a, b); }
        }
        Sleep(6);
    }
    s2_stop();                                           /* the controller is let go properly, so the game can have it */
    if (!g_eof) { fflush(stdout); _Exit(0); }            /* the reader still waits for a line: a normal end would wait for it (Linux) */
    return 0;
}
