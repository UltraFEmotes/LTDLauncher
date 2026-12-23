/* ltdastc.c - the per-block part of LTDSDK's ASTC encoder (ltdformats/texenc.py builds every table from the port's
 * decoder rules and chooses the block mode; this file only does the arithmetic, which was ~2 minutes per 1024x1024
 * texture in Python). Same method as texenc._AstcMode.encode: one partition, endpoint mode 8 (RGB) or 12 (RGBA), the
 * principal axis by power iteration, nearest quantised endpoints and grid weights, uniform blocks as void extent.
 * Original code for this SDK, C99, no dependencies. */
#include <math.h>
#include <stdint.h>
#include <string.h>

#define EXPORT __declspec(dllexport)

typedef struct {
    int bw, bh, gw, gh, mode, cem, alpha;
    int w_bits, w_trits, w_quints, c_bits, c_trits, c_quints;
    int nw; int w_val[64], w_m[64], w_tq[64];          /* encodable weights, sorted by value */
    int nc; int c_val[256], c_m[256], c_tq[256];       /* encodable colour values, sorted by value */
    int infill_n[144], infill_i[144][4], infill_w[144][4];
    int gather_off[65], gather_t[1024], gather_w[1024];
    uint8_t trits[243], quints[125];                   /* T / Q byte of each trit / quint group */
} AstcParams;

typedef struct { uint64_t lo, hi; int n; } Bits;
static void put(Bits *b, uint32_t v, int cnt) {
    for (int i = 0; i < cnt; i++, b->n++) {
        uint64_t bit = (v >> i) & 1;
        if (b->n < 64) b->lo |= bit << b->n; else if (b->n < 128) b->hi |= bit << (b->n - 64);
    }
}

static void ise(Bits *b, int bits, int trits, int quints, const int *m, const int *tq, int n, const AstcParams *p) {
    if (trits) {
        static const int sz[5] = {2, 2, 1, 2, 1};
        for (int g = 0; g < n; g += 5) {
            int t[5] = {0}, cnt = n - g < 5 ? n - g : 5;
            for (int k = 0; k < cnt; k++) t[k] = tq[g + k];
            int T = p->trits[t[0] + 3 * t[1] + 9 * t[2] + 27 * t[3] + 81 * t[4]], sh = 0;
            for (int k = 0; k < cnt; k++) { put(b, (uint32_t)m[g + k], bits); put(b, (uint32_t)(T >> sh), sz[k]); sh += sz[k]; }
        }
    } else if (quints) {
        static const int sz[3] = {3, 2, 2};
        for (int g = 0; g < n; g += 3) {
            int q[3] = {0}, cnt = n - g < 3 ? n - g : 3;
            for (int k = 0; k < cnt; k++) q[k] = tq[g + k];
            int Q = p->quints[q[0] + 5 * q[1] + 25 * q[2]], sh = 0;
            for (int k = 0; k < cnt; k++) { put(b, (uint32_t)m[g + k], bits); put(b, (uint32_t)(Q >> sh), sz[k]); sh += sz[k]; }
        }
    } else
        for (int i = 0; i < n; i++) put(b, (uint32_t)m[i], bits);
}

static int nearest(const int *val, int n, double v) {
    int lo = 0, hi = n - 1;
    while (lo < hi) { int mid = (lo + hi) / 2; if (val[mid] < v) lo = mid + 1; else hi = mid; }
    if (lo && fabs(val[lo - 1] - v) <= fabs(val[lo] - v)) lo--;
    return lo;
}

static double clamp255(double v) { return v < 0 ? 0 : v > 255 ? 255 : v; }

/* One block of bw*bh texels (RGBA) -> 16 bytes; returns the squared error (8-bit approximation, as texenc). */
static double encode_block(const uint8_t *tx, const AstcParams *p, uint8_t *out) {
    int n = p->bw * p->bh, nc = p->alpha ? 4 : 3, uniform = 1;
    for (int i = 1; i < n && uniform; i++) uniform = !memcmp(tx, tx + 4 * i, 4);
    if (uniform) {
        if (out) {
            uint64_t lo = 0x1FCull | 1ull << 10 | 1ull << 11 | (((1ull << 52) - 1) << 12), hi = 0;
            for (int c = 0; c < 4; c++) hi |= (uint64_t)((tx[c] << 8) | tx[c]) << (16 * c);
            memcpy(out, &lo, 8); memcpy(out + 8, &hi, 8);
        }
        return 0;
    }
    double mean[4] = {0}, axis[4], d[144][4], proj[144];
    for (int c = 0; c < nc; c++) {
        for (int i = 0; i < n; i++) mean[c] += tx[4 * i + c];
        mean[c] /= n;
    }
    for (int i = 0; i < n; i++) for (int c = 0; c < nc; c++) d[i][c] = tx[4 * i + c] - mean[c];
    /* start: how every channel moves with the widest one (never at a right angle to the axis, unlike the plain ranges,
     * which turned blocks going from red to blue into one flat colour) */
    int wide = 0; double most = -1;
    for (int c = 0; c < nc; c++) {
        double s = 0;
        for (int i = 0; i < n; i++) s += d[i][c] * d[i][c];
        if (s > most) { most = s; wide = c; }
    }
    for (int c = 0; c < nc; c++) { axis[c] = 0; for (int i = 0; i < n; i++) axis[c] += d[i][wide] * d[i][c]; }
    for (int it = 0; it < 4; it++) {
        double nx[4] = {0}, norm = 0;
        for (int i = 0; i < n; i++) {
            double pr = 0;
            for (int c = 0; c < nc; c++) pr += d[i][c] * axis[c];
            for (int c = 0; c < nc; c++) nx[c] += pr * d[i][c];
        }
        for (int c = 0; c < nc; c++) norm += nx[c] * nx[c];
        norm = sqrt(norm); if (norm == 0) norm = 1;
        for (int c = 0; c < nc; c++) axis[c] = nx[c] / norm;
    }
    double lo = 1e300, hi = -1e300;
    for (int i = 0; i < n; i++) {
        double pr = 0;
        for (int c = 0; c < nc; c++) pr += d[i][c] * axis[c];
        proj[i] = pr; if (pr < lo) lo = pr; if (pr > hi) hi = pr;
    }
    double e0[4], e1[4];
    for (int c = 0; c < nc; c++) { e0[c] = clamp255(mean[c] + axis[c] * lo); e1[c] = clamp255(mean[c] + axis[c] * hi); }
    if (e1[0] + e1[1] + e1[2] < e0[0] + e0[1] + e0[2]) for (int c = 0; c < nc; c++) { double t = e0[c]; e0[c] = e1[c]; e1[c] = t; }
    int q0[4], q1[4];
    for (int c = 0; c < nc; c++) { q0[c] = nearest(p->c_val, p->nc, e0[c]); q1[c] = nearest(p->c_val, p->nc, e1[c]); }
    if (p->c_val[q1[0]] + p->c_val[q1[1]] + p->c_val[q1[2]] < p->c_val[q0[0]] + p->c_val[q0[1]] + p->c_val[q0[2]])
        for (int c = 0; c < nc; c++) { int t = q0[c]; q0[c] = q1[c]; q1[c] = t; }
    int E0[4] = {0, 0, 0, 255}, E1[4] = {0, 0, 0, 255};
    for (int c = 0; c < nc; c++) { E0[c] = p->c_val[q0[c]]; E1[c] = p->c_val[q1[c]]; }
    double diff[4], dd = 0, ideal[144];
    for (int c = 0; c < nc; c++) { diff[c] = E1[c] - E0[c]; dd += diff[c] * diff[c]; }
    if (dd == 0) dd = 1;
    for (int i = 0; i < n; i++) {
        double s = 0;
        for (int c = 0; c < nc; c++) s += (tx[4 * i + c] - E0[c]) * diff[c];
        double v = 64 * s / dd;
        ideal[i] = v < 0 ? 0 : v > 64 ? 64 : v;
    }
    int ng = p->gw * p->gh, gq[64], gm[64], gtq[64];
    for (int g = 0; g < ng; g++) {
        double tw = 0, s = 0;
        for (int k = p->gather_off[g]; k < p->gather_off[g + 1]; k++) { tw += p->gather_w[k]; s += ideal[p->gather_t[k]] * p->gather_w[k]; }
        int q = nearest(p->w_val, p->nw, tw ? s / tw : 0);
        gq[g] = p->w_val[q]; gm[g] = p->w_m[q]; gtq[g] = p->w_tq[q];
    }
    if (out) {
        int cm[8], ctq[8];
        for (int c = 0; c < nc; c++) { cm[2 * c] = p->c_m[q0[c]]; ctq[2 * c] = p->c_tq[q0[c]]; cm[2 * c + 1] = p->c_m[q1[c]]; ctq[2 * c + 1] = p->c_tq[q1[c]]; }
        Bits b = {0, 0, 0}, w = {0, 0, 0};
        put(&b, (uint32_t)p->mode, 11); put(&b, 0, 2); put(&b, (uint32_t)p->cem, 4);
        ise(&b, p->c_bits, p->c_trits, p->c_quints, cm, ctq, 2 * nc, p);
        ise(&w, p->w_bits, p->w_trits, p->w_quints, gm, gtq, ng, p);
        for (int i = 0; i < w.n && i < 128; i++) {          /* weight bit i -> block bit 127 - i */
            uint64_t bit = i < 64 ? (w.lo >> i) & 1 : (w.hi >> (i - 64)) & 1;
            int pos = 127 - i;
            if (pos < 64) b.lo |= bit << pos; else b.hi |= bit << (pos - 64);
        }
        memcpy(out, &b.lo, 8); memcpy(out + 8, &b.hi, 8);
    }
    double err = 0;
    for (int i = 0; i < n; i++) {
        int s = 0;
        for (int k = 0; k < p->infill_n[i]; k++) s += gq[p->infill_i[i][k]] * p->infill_w[i][k];
        int wt = (s + 8) >> 4;
        for (int c = 0; c < 4; c++) { int v = (E0[c] * (64 - wt) + E1[c] * wt + 32) >> 6; err += (double)(v - tx[4 * i + c]) * (v - tx[4 * i + c]); }
    }
    return err;
}

static void gather_block(const uint8_t *rgba, int w, int h, int bx, int by, const AstcParams *p, uint8_t *tx) {
    for (int y = 0; y < p->bh; y++)
        for (int x = 0; x < p->bw; x++) {
            int sx = bx * p->bw + x, sy = by * p->bh + y;
            if (sx >= w) sx = w - 1;
            if (sy >= h) sy = h - 1;
            memcpy(tx + 4 * (y * p->bw + x), rgba + 4 * ((size_t)sy * w + sx), 4);
        }
}

/* Encodes the whole image into out (blocks in rows) when which is NULL; otherwise only the listed blocks, without
 * output (to compare block modes). Returns the summed squared error. */
EXPORT double astc_encode(const uint8_t *rgba, int w, int h, const AstcParams *p, uint8_t *out, const int *which, int nwhich) {
    int wb = (w + p->bw - 1) / p->bw, hb = (h + p->bh - 1) / p->bh;
    uint8_t tx[144 * 4];
    double err = 0;
    if (which) {
        for (int k = 0; k < nwhich; k++) {
            gather_block(rgba, w, h, which[k] % wb, which[k] / wb, p, tx);
            err += encode_block(tx, p, NULL);
        }
        return err;
    }
    for (int by = 0; by < hb; by++)
        for (int bx = 0; bx < wb; bx++) {
            gather_block(rgba, w, h, bx, by, p, tx);
            err += encode_block(tx, p, out + 16 * ((size_t)by * wb + bx));
        }
    return err;
}
