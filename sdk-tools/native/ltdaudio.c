/* ltdaudio.c - DSP-ADPCM encoder for LTDSDK (the game's streams are DSP-ADPCM; its stream player plays nothing else:
 * a PCM16 stream came out as clipped noise, 18 Dec 2026). Original code for this SDK, C99, no dependencies.
 *
 * DSP-ADPCM: frames of 14 samples in 8 bytes; header (predictor index << 4 | scale exponent), then 14 signed nibbles.
 * Decoding: s = ((nibble * 2^scale) << 11 + 1024 + c1 * hist1 + c2 * hist2) >> 11, clamped to 16 bits.
 *
 * Encoding here: (1) each frame's best second-order predictor by least squares over the frame; (2) the frames grouped
 * into 8 predictors by k-means where a frame belongs to the predictor that predicts it best (each group's predictor is
 * re-solved from its frames' sums); (3) every frame encoded closed-loop: each of the 8 predictors with the scale exponents
 * around the open-loop estimate, keeping the choice with the smallest error against the decoded result. */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define EXPORT __declspec(dllexport)

typedef struct { double r0, r1, r2, R11, R12, R22; } Stats;     /* sums for x[k] ~ a1 x[k-1] + a2 x[k-2] */

static void frame_stats(const int16_t *x, int n, int f, Stats *s) {
    memset(s, 0, sizeof *s);
    for (int k = f * 14; k < f * 14 + 14 && k < n; k++) {
        double a = x[k], b = k >= 1 ? x[k - 1] : 0, c = k >= 2 ? x[k - 2] : 0;
        s->r0 += a * a; s->r1 += a * b; s->r2 += a * c; s->R11 += b * b; s->R12 += b * c; s->R22 += c * c;
    }
}

static double pred_error(const Stats *s, double a1, double a2) {
    return s->r0 - 2 * (a1 * s->r1 + a2 * s->r2) + a1 * a1 * s->R11 + 2 * a1 * a2 * s->R12 + a2 * a2 * s->R22;
}

static void solve(const Stats *s, double *a1, double *a2) {
    double reg = 1e-3 * (s->R11 + s->R22) + 1.0;          /* a little ridge: stable on silence and pure tones */
    double A = s->R11 + reg, B = s->R12, D = s->R22 + reg, det = A * D - B * B;
    if (det <= 0) { *a1 = 0; *a2 = 0; return; }
    *a1 = (s->r1 * D - s->r2 * B) / det;
    *a2 = (s->r2 * A - s->r1 * B) / det;
    if (*a1 > 15.9) *a1 = 15.9; if (*a1 < -15.9) *a1 = -15.9;
    if (*a2 > 15.9) *a2 = 15.9; if (*a2 < -15.9) *a2 = -15.9;
}

static int16_t clamp16(long v) { return (int16_t)(v > 32767 ? 32767 : v < -32768 ? -32768 : v); }

/* coefs_out: 16 values (8 pairs, 11-bit fraction). out: frame bytes; the last frame holds only the nibbles needed
 * ((n % 14 + 1) / 2 + 1 bytes), as the game's files do. dec (optional): the decoded samples. Returns the byte count. */
EXPORT int dsp_encode(const int16_t *x, int n, int16_t *coefs_out, uint8_t *out, int16_t *dec) {
    int frames = (n + 13) / 14;
    double c[8][2] = {{0, 0}, {1, 0}, {2, -1}, {1.5, -0.6}, {0.5, 0}, {1.9, -0.95}, {1.2, -0.3}, {0.8, -0.1}};
    Stats *st = (Stats *)malloc(sizeof(Stats) * (frames ? frames : 1));
    int *grp = (int *)malloc(sizeof(int) * (frames ? frames : 1));
    if (!st || !grp) { free(st); free(grp); return -1; }
    for (int f = 0; f < frames; f++) frame_stats(x, n, f, &st[f]);
    for (int it = 0; it < 12; it++) {
        Stats sum[8];
        int used[8] = {0};
        memset(sum, 0, sizeof sum);
        for (int f = 0; f < frames; f++) {
            int best = 0; double be = 1e300;
            for (int i = 0; i < 8; i++) { double e = pred_error(&st[f], c[i][0], c[i][1]); if (e < be) { be = e; best = i; } }
            grp[f] = best; used[best]++;
            sum[best].r0 += st[f].r0; sum[best].r1 += st[f].r1; sum[best].r2 += st[f].r2;
            sum[best].R11 += st[f].R11; sum[best].R12 += st[f].R12; sum[best].R22 += st[f].R22;
        }
        for (int i = 0; i < 8; i++) if (used[i]) solve(&sum[i], &c[i][0], &c[i][1]);
    }
    int cf[8][2];
    for (int i = 0; i < 8; i++)
        for (int j = 0; j < 2; j++) {
            long v = lround(c[i][j] * 2048.0);
            cf[i][j] = v > 32767 ? 32767 : v < -32768 ? -32768 : (int)v;
            coefs_out[i * 2 + j] = (int16_t)cf[i][j];
        }
    int h1 = 0, h2 = 0, pos = 0;
    for (int f = 0; f < frames; f++) {
        int base = f * 14, cnt = n - base < 14 ? n - base : 14;
        int best_i = 0, best_s = 0; double best_e = 1e300;
        for (int i = 0; i < 8; i++) {
            /* open-loop estimate of the scale from the source's own history */
            long maxr = 0;
            for (int k = 0; k < cnt; k++) {
                long p = ((long)cf[i][0] * (base + k >= 1 ? x[base + k - 1] : h1) + (long)cf[i][1] * (base + k >= 2 ? x[base + k - 2] : h2)) >> 11;
                long r = labs((long)x[base + k] - p);
                if (r > maxr) maxr = r;
            }
            int s0 = 0;
            while (s0 < 15 && maxr > 7L << s0) s0++;
            for (int s = s0 > 0 ? s0 - 1 : 0; s <= s0 + 1 && s <= 15; s++) {
                int a = h1, b = h2; double e = 0;
                for (int k = 0; k < cnt; k++) {
                    long pnum = (long)cf[i][0] * a + (long)cf[i][1] * b;
                    double want = ((double)x[base + k] * 2048.0 - pnum - 1024) / (double)(2048L << s);
                    long nib = lround(want); if (nib > 7) nib = 7; if (nib < -8) nib = -8;
                    int v = clamp16((nib * (2048L << s) + 1024 + pnum) >> 11);
                    double d = (double)v - x[base + k]; e += d * d;
                    b = a; a = v;
                    if (e >= best_e) break;
                }
                if (e < best_e) { best_e = e; best_i = i; best_s = s; }
            }
        }
        uint8_t fr[8] = {0};
        fr[0] = (uint8_t)(best_i << 4 | best_s);
        for (int k = 0; k < cnt; k++) {
            long pnum = (long)cf[best_i][0] * h1 + (long)cf[best_i][1] * h2;
            double want = ((double)x[base + k] * 2048.0 - pnum - 1024) / (double)(2048L << best_s);
            long nib = lround(want); if (nib > 7) nib = 7; if (nib < -8) nib = -8;
            int v = clamp16((nib * (2048L << best_s) + 1024 + pnum) >> 11);
            fr[1 + k / 2] |= (uint8_t)((nib & 15) << ((k & 1) ? 0 : 4));
            if (dec) dec[base + k] = (int16_t)v;
            h2 = h1; h1 = v;
        }
        int bytes = cnt == 14 ? 8 : 1 + (cnt + 1) / 2;
        memcpy(out + pos, fr, (size_t)bytes);
        pos += bytes;
    }
    free(st); free(grp);
    return pos;
}

/* n samples out of the frames at `in` (`size` bytes); coefs: 8 pairs; h1, h2: the two samples before. Returns the samples made. */
EXPORT int dsp_decode(const uint8_t *in, int size, int n, const int16_t *coefs, int h1, int h2, int16_t *out) {
    int done = 0;
    for (int pos = 0; done < n && pos < size; pos += 8) {
        int64_t scale = (int64_t)2048 << (in[pos] & 15), c1 = coefs[(in[pos] >> 4 & 7) * 2], c2 = coefs[(in[pos] >> 4 & 7) * 2 + 1];
        for (int k = 0; k < 14 && done < n && pos + 1 + k / 2 < size; k++) {
            int nib = k & 1 ? in[pos + 1 + k / 2] & 15 : in[pos + 1 + k / 2] >> 4;
            int64_t v = ((nib > 7 ? nib - 16 : nib) * scale + 1024 + c1 * h1 + c2 * h2) >> 11;
            h2 = h1;
            h1 = v > 32767 ? 32767 : v < -32768 ? -32768 : (int)v;
            out[done++] = (int16_t)h1;
        }
    }
    return done;
}

/* the sum of the samples' squares */
EXPORT int64_t pcm_squares(const int16_t *x, int n) {
    int64_t sum = 0;
    for (int i = 0; i < n; i++) sum += (int64_t)x[i] * x[i];
    return sum;
}

EXPORT int pcm_peak(const int16_t *x, int n) {
    int most = 0;
    for (int i = 0; i < n; i++) { int v = x[i] < 0 ? -(int)x[i] : x[i]; if (v > most) most = v; }
    return most;
}
