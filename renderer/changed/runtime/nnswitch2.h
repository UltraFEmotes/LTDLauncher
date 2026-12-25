/* nnswitch2.h: Nintendo Switch 2 controllers (Pro Controller 2, Joy-Con 2) over Bluetooth Low Energy.
 * nnswitch2.c holds the protocol and publishes the pads to SDL as virtual gamepads (as nnpad_gca.c does for the GameCube
 * adapter); nnswitch2_win.cpp finds and connects them through Windows. No pairing in Windows' own settings is needed. */
#ifndef NNSWITCH2_H
#define NNSWITCH2_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

#define S2_COMPANY 0x0553
#define S2_VID     0x057E
#define S2_PID_R   0x2066
#define S2_PID_L   0x2067
#define S2_PID_PRO 0x2069
#define S2_MAX     8                     /* controllers (a Joy-Con 2 pair counts as two) */

typedef struct S2Link S2Link;
struct S2Link {                          /* one controller. The transport fills the first block, then calls s2_run on a thread of its own */
    int pid, pairing;                    /* pairing = its Sync button is held: it learns this PC */
    uint64_t addr;
    uint8_t host[6];                     /* this PC's Bluetooth address, lowest byte first */
    void *os;
    int (*write_cmd)(S2Link *, const uint8_t *, int);      /* 1 = sent */
    int (*write_rumble)(S2Link *, const uint8_t *, int);
    int (*start_input)(S2Link *);        /* the reports start: s2_report for each */
    volatile long gone;                  /* set by the transport when the connection is lost, by s2_stop_all to end it */
    void *ev;                            /* the rest is nnswitch2.c's */
    uint8_t rep[128]; volatile long rep_n;
    uint16_t cal[2][6]; int pad, side, ready; uint32_t btn; float st[4];
    int battery;
};

enum { S2_IGNORE = 0, S2_PAIR, S2_WAKE };
int  s2_advert(const uint8_t *d, int n, const uint8_t host[6], int *pid);     /* the manufacturer data after the company id */
void s2_run(S2Link *l);                  /* the whole life of a connected controller; returns when it is gone */
void s2_reply(S2Link *l, const uint8_t *d, int n);       /* a command's answer arrived */
int  s2_report(S2Link *l, const uint8_t *d, int n);      /* an input report arrived; 1 = understood */
void s2_say(const char *state, const char *text);        /* what the launcher shows */
void s2_status(char *state, int sn, char *text, int tn);
int  s2_start(int always);               /* after SDL_Init. always = 0: only when a Switch 2 controller was used here before. 1 = looking */
int  s2_known(void);
int  s2_transport_start(void);           /* nnswitch2_win.cpp */
void s2_stop(void);                      /* lets every controller go */
void s2_pretend(unsigned buttons, double lx, double ly, double rx, double ry);      /* a pretend Pro Controller 2, for tests of the launcher */
int  s2_selftest(void);                  /* a pretend controller; the number of failed checks */

#ifdef __cplusplus
}
#endif
#endif
