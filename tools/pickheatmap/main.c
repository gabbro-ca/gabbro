/* the pickheatmap tool: A phase-velocity curve per pair from its zero-crossing dots, by a heatmap.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, November 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 * Algorithm:  after Girard (2026), Kilauea_ambient DELIVERABLES/src
 *             Mheatmap_dispersion.c, a maintainer's program; the
 *             zero-crossing candidates after Ekstrom, Abers and Webb
 *             (2009), Geophysical Research Letters 36(18):L18301,
 *             doi:10.1029/2009GL039131.
 */
/* docs/specs/crossing-heatmap-v1.md sect. 3. The program's arithmetic is
 * kept in binary32 as it wrote it (spec D1), so the picks reproduce its
 * own to rounding and pick=draw draws the cells it drew. Every pair is
 * picked on its own, by one thread, from a stream that is a function of
 * the pair, the pass, ireal= and seed= alone; the reference is formed
 * between passes in pair order. The bytes therefore do not depend on
 * the thread count. */
#include <limits.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include <unistd.h>

#ifdef _OPENMP
#include <omp.h>
#endif

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define PROG  "pickheatmap"
#define HM_PI 3.14159265358979323846

/* spec D1 keeps the program's binary32 order of operations, so no
   multiply and add may fuse; clang on arm64 fuses them by default,
   and gcc does not without an fma target */
#if defined(__clang__)
#pragma STDC FP_CONTRACT OFF
#endif

/* the side outputs */
enum { O_PAIR, O_Q, O_REF, NSIDE };

static const char *const okey[NSIDE] = { "pairout", "qout", "refout" };

/* the heatmap and pick parameters of one run */
typedef struct {
    int   nf, nc, draw;
    float cmin, dc, tdf;
    float fwid, fhgt, vmna, vmxa;
    float pri_up, pri_dn, hw_up, hw_dn, slptol, vel_lo, ref_wt;
    const float *kz;            /* spacing=zeros: the kernel's zeros, else null */
} hm_par;

typedef struct {
    float f, c;
    int   brn;
} hm_dot;

/* one thread's scratch, sized once for the largest pair */
typedef struct {
    hm_dot *dots;
    float  *wgt, *sigf, *sigc, *hmap, *hraw;
    int    *bcnt, *bstart, *ord;
} hm_work;

static int fail_msg(const char *msg)
{
    fprintf(stderr, PROG ": %s\n", msg);
    return 1;
}

static double now_s(void)
{
    struct timespec ts;

    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + 1e-9 * (double)ts.tv_nsec;
}

/* the pairs done in a pass: a line each under verbose=, one updating
 * line when stderr is a terminal, nothing otherwise */
static void progress(int mode, const char *what, int done, int total, double t0)
{
    double now, left;

    if (mode == 0) return;
    now  = now_s();
    left = done > 0 ? (now - t0) * (double)(total - done) / (double)done : 0.0;
    fprintf(stderr, "%s" PROG ": %s: %d of %d pairs, %.0f s elapsed, about %.0f s left%s%s",
            mode == 2 ? "\r" : "", what, done, total, now - t0, left,
            mode == 2 ? "      " : "", (mode == 2 && done < total) ? "" : "\n");
    fflush(stderr);
}

/* (int) of a float past int's range is undefined; saturate, nan to INT_MIN */
static int sat_int(float v)
{
    if (v >= 2147483520.0f)    return INT_MAX;
    if (!(v > -2147483648.0f)) return INT_MIN;
    return (int)v;
}

static int cmpf(const void *a, const void *b)
{
    float fa = *(const float *)a, fb = *(const float *)b;

    return (fa > fb) - (fa < fb);
}

/* the program's streams for pick=draw: mix32 hashes (pair, pass,
 * realization, seed) into a state, xrs32 is xorshift32 */
static unsigned int mix32(unsigned int x)
{
    x += 0x9e3779b9u;
    x ^= x >> 16; x *= 0x21f0aaadu;
    x ^= x >> 15; x *= 0x735a2d97u;
    x ^= x >> 15;
    return x;
}

static unsigned int xrs32(unsigned int *s)
{
    unsigned int x = *s;

    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    if (x == 0u) x = 0x9e3779b9u;
    *s = x;
    return x;
}

/* a uniform deviate on [0, 1) from the top 24 bits */
static float urand(unsigned int *s)
{
    return (float)(xrs32(s) >> 8) / 16777216.0f;
}

/* linear in x, the end values beyond it */
static float lerp1d(const float *x, const float *y, int n, float xi)
{
    int   lo = 0, hi = n - 1;
    float t;

    if (n <= 0)         return 0.0f;
    if (xi <= x[0])     return y[0];
    if (xi >= x[n - 1]) return y[n - 1];
    while (hi - lo > 1) {
        int mid = (lo + hi) / 2;

        if (x[mid] <= xi) lo = mid; else hi = mid;
    }
    t = (xi - x[lo]) / (x[hi] - x[lo] + 1e-30f);
    return y[lo] + t * (y[hi] - y[lo]);
}

/* three passes of a five-point mean, shortened at the ends */
static void smooth_ref(float *v, float *tmp, int n)
{
    int pass, i, ii;

    for (pass = 0; pass < 3; pass++) {
        for (i = 0; i < n; i++) {
            int   lo = (i - 2 > 0) ? i - 2 : 0;
            int   hi = (i + 2 < n - 1) ? i + 2 : n - 1;
            float s  = 0.0f;
            int   cnt = 0;

            for (ii = lo; ii <= hi; ii++) { s += v[ii]; cnt++; }
            tmp[i] = s / (float)cnt;
        }
        memcpy(v, tmp, (size_t)n * sizeof *v);
    }
}

/* gaps filled linearly inside, the end values held outside; fallback
 * everywhere when nothing is known */
static void fill_ref_gaps(float *v, int n, float fallback)
{
    int i, first = -1, last = -1;

    for (i = 0; i < n; i++) {
        if (v[i] > 0.0f) {
            if (first < 0) first = i;
            last = i;
        }
    }
    if (first < 0) {
        for (i = 0; i < n; i++) v[i] = fallback;
        return;
    }
    for (i = 0; i < first; i++) v[i] = v[first];
    for (i = last + 1; i < n; i++) v[i] = v[last];
    for (i = first + 1; i < last; i++) {
        if (v[i] <= 0.0f) {
            int   a = i - 1, b2 = i + 1;
            float t;

            while (b2 < last && v[b2] <= 0.0f) b2++;
            t    = (float)(i - a) / (float)(b2 - a);
            v[i] = v[a] + t * (v[b2] - v[a]);
        }
    }
}

static void clamp_ref(float *v, int n, float lo, float hi)
{
    int i;

    for (i = 0; i < n; i++) {
        if (v[i] < lo) v[i] = lo;
        if (v[i] > hi) v[i] = hi;
    }
}

/* the kernel of spacing=zeros: 0 J0, 1 J0 - J2, 2 J1 (the xsi Bessel
 * functions of libm) */
static double kern_eval(int kern, double x)
{
    if (kern == 0) return j0(x);
    if (kern == 1) return j0(x) - jn(2, x);
    return j1(x);
}

/* the first n positive zeros of the kernel: bracketed on a grid of 0.05
 * from 0.5 (consecutive zeros are about pi apart, and J1's zero at the
 * origin is passed over), then 60 bisections */
static void kernel_zeros(int kern, int n, float *z)
{
    double x0 = 0.5, f0 = kern_eval(kern, x0);
    int    m = 0, it;

    while (m < n) {
        double x1 = x0 + 0.05, f1 = kern_eval(kern, x1);

        if (f0 * f1 < 0.0) {
            double lo = x0, hi = x1, flo = f0;

            for (it = 0; it < 60; it++) {
                double mid = 0.5 * (lo + hi), fm = kern_eval(kern, mid);

                if (flo * fm <= 0.0) hi = mid; else { lo = mid; flo = fm; }
            }
            z[m++] = (float)(0.5 * (lo + hi));
        }
        x0 = x1;
        f0 = f1;
    }
}

/* the median of the positive values of column i over npar pairs (the
 * 75th percentile when q75), or zero when fewer than three; col is
 * scratch of npar */
static float column_stat(const float *t, int npar, int nf, int i, int q75, float *col)
{
    int ip, n = 0;

    for (ip = 0; ip < npar; ip++) {
        float v = t[(size_t)ip * (size_t)nf + (size_t)i];

        if (v > 0.0f) col[n++] = v;
    }
    if (n < 3) return 0.0f;
    qsort(col, (size_t)n, sizeof *col, cmpf);
    return q75 ? col[(int)(0.75f * (float)(n - 1))] : col[n / 2];
}

/* the program's Q-score seed of one pair: of the noff diagonal-offset
 * curves (nbrn points each, f then c, zero where empty), the one with
 * the best 0.4 L + 0.3 B + 0.3 S, linear on the pick frequencies
 * inside its own band; zero elsewhere. tf, tc, bf, bc are scratch of
 * nbrn. Returns the frequencies set. */
static int seed_curve(const gb_complex *cp, int nbrn, int noff, float fmin, float fmax,
                      const float *tfrq, int nf, float *out, float *tf, float *tc, float *bf,
                      float *bc)
{
    float bq = -1.0f;
    int   bko = -1, bn = 0, ko, i, j, cnt = 0;

    for (i = 0; i < nf; i++) out[i] = 0.0f;
    for (ko = 0; ko < noff; ko++) {
        float L, B, S, Q, ss = 0.0f;
        int   n = 0;

        for (j = 0; j < nbrn; j++) {
            float f = cp[j + nbrn * ko].re, c = cp[j + nbrn * ko].im;

            if (f > 0.0f && c > 0.0f) { tf[n] = f; tc[n] = c; n++; }
        }
        if (n < 2) continue;
        L = (float)n / (float)nbrn;
        B = (tf[n - 1] - tf[0]) / (fmax - fmin);
        if (B < 0.0f) B = 0.0f;
        if (B > 1.0f) B = 1.0f;
        for (i = 0; i < n - 1; i++) {
            float d = tf[i + 1] - tf[i];

            if (d > 1e-12f) ss += fabsf(tc[i + 1] - tc[i]) / d;
        }
        S = 1.0f / (1.0f + ss / (float)(n - 1));
        Q = 0.4f * L + 0.3f * B + 0.3f * S;
        if (Q > bq) {
            bq = Q; bko = ko; bn = n;
            memcpy(bf, tf, (size_t)n * sizeof *bf);
            memcpy(bc, tc, (size_t)n * sizeof *bc);
        }
    }
    if (bko < 0 || bn < 2) return 0;
    for (i = 0; i < nf; i++) {
        float fj = tfrq[i], t;
        int   lo = 0;

        if (fj < bf[0] || fj > bf[bn - 1]) continue;
        while (lo < bn - 1 && bf[lo + 1] < fj) lo++;
        t      = (fj - bf[lo]) / (bf[lo + 1] - bf[lo] + 1e-30f);
        out[i] = bc[lo] + t * (bc[lo + 1] - bc[lo]);
    }
    for (i = 0; i < nf; i++) if (out[i] > 0.0f) cnt++;
    return cnt;
}

/* the dots of one branch, from bstart[b] to bstart[b + 1], put in
 * order of frequency in ord (insertion, stable: the producer's order
 * is already ascending, so this is a pass) */
static void order_branch(const hm_dot *d, int *ord, int s, int e)
{
    int i, j;

    for (i = s; i < e; i++) ord[i] = i;
    for (i = s + 1; i < e; i++) {
        int k = ord[i];

        for (j = i - 1; j >= s && d[ord[j]].f > d[k].f; j--) ord[j + 1] = ord[j];
        ord[j + 1] = k;
    }
}

/* the heatmap of one pair and its picks, the program's heatmap_pick:
 * tobs and qual (or null) of nf, zero where there is no pick. nbad
 * counts the non-finite dots dropped. Returns the picks made. */
static int heatmap_pick(const gb_complex *dp, int nz, int nbrn, float dist_m, const hm_par *p,
                        const float *tfrq, unsigned int seed, const float *ref_v, float *tobs,
                        float *qual, hm_work *w, long long *nbad)
{
    const int nf = p->nf, nc = p->nc;
    int       i, j, k, b, nd = 0, npick = 0;
    float     gmax = 0.0f, flr, c_last;

    for (i = 0; i < nf; i++) tobs[i] = 0.0f;
    if (qual != NULL) for (i = 0; i < nf; i++) qual[i] = 0.0f;

    /* the dots, branch by branch, crossing by crossing */
    for (b = 0; b < nbrn; b++) {
        w->bstart[b] = nd;
        for (i = 0; i < nz; i++) {
            float fi = dp[i + nz * b].re, ci = dp[i + nz * b].im;

            if (!isfinite(fi) || !isfinite(ci)) { (*nbad)++; continue; }
            if (fi <= 0.0f || ci < p->vmna || ci > p->vmxa) continue;
            w->dots[nd].f   = fi;
            w->dots[nd].c   = ci;
            w->dots[nd].brn = b;
            nd++;
        }
    }
    w->bstart[nbrn] = nd;
    if (nd < 4) return 0;

    /* one over the dots of the branch */
    for (b = 0; b < nbrn; b++) w->bcnt[b] = w->bstart[b + 1] - w->bstart[b];
    for (k = 0; k < nd; k++) {
        int bn_cnt = w->bcnt[w->dots[k].brn];

        w->wgt[k] = 1.0f / (float)(bn_cnt > 0 ? bn_cnt : 1);
    }

    /* the kernel widths: in frequency the nearest other dot of the
     * branch more than 1e-6 Hz away, found outward in frequency order
     * (the program searched every dot of the branch; the minimum is
     * the same); in velocity the program's branch spacing */
    for (b = 0; b < nbrn; b++) order_branch(w->dots, w->ord, w->bstart[b], w->bstart[b + 1]);
    for (b = 0; b < nbrn; b++) {
        int s = w->bstart[b], e = w->bstart[b + 1], q;

        for (q = s; q < e; q++) {
            int   kk = w->ord[q], t;
            float f0 = w->dots[kk].f, near_f = 1e30f;

            for (t = q - 1; t >= s; t--) {
                float d = fabsf(w->dots[w->ord[t]].f - f0);

                if (d > 1e-6f) { if (d < near_f) near_f = d; break; }
            }
            for (t = q + 1; t < e; t++) {
                float d = fabsf(w->dots[w->ord[t]].f - f0);

                if (d > 1e-6f) { if (d < near_f) near_f = d; break; }
            }
            if (near_f > 1e20f) near_f = 0.05f;
            w->sigf[kk] = p->fwid * near_f;
        }
    }
    for (k = 0; k < nd; k++) {
        float f0 = w->dots[k].f, c0 = w->dots[k].c, del_c;
        int   bn = w->dots[k].brn;
        float c_above, c_below;

        if (p->kz == NULL) {
            /* the program's estimate (spec D6) */
            c_above = (bn > 0)        ? f0 * dist_m / (float)bn       : -1.0f;
            c_below = (bn < nbrn - 1) ? f0 * dist_m / (float)(bn + 2) : -1.0f;
        } else {
            /* the neighbouring branches' own velocities at f0 */
            c_above = (bn > 0)        ? (float)(2.0 * HM_PI) * f0 * dist_m / p->kz[bn - 1] : -1.0f;
            c_below = (bn < nbrn - 1) ? (float)(2.0 * HM_PI) * f0 * dist_m / p->kz[bn + 1] : -1.0f;
        }

        if (c_above > p->vmxa) c_above = -1.0f;
        if (c_below < p->vmna) c_below = -1.0f;
        if (c_above >= 0.0f && c_below >= 0.0f)
            del_c = 0.5f * (fabsf(c_above - c0) + fabsf(c0 - c_below));
        else if (c_above >= 0.0f)
            del_c = fabsf(c_above - c0);
        else if (c_below >= 0.0f)
            del_c = fabsf(c0 - c_below);
        else
            del_c = p->dc * 5.0f;
        w->sigc[k] = p->fhgt * del_c;
    }

    /* the map with the prior, and without it for the quality */
    memset(w->hmap, 0, (size_t)nf * (size_t)nc * sizeof *w->hmap);
    if (qual != NULL) memset(w->hraw, 0, (size_t)nf * (size_t)nc * sizeof *w->hraw);
    for (k = 0; k < nd; k++) {
        float xf = w->dots[k].f, xc = w->dots[k].c, sf = w->sigf[k], sc = w->sigc[k];
        float wk = w->wgt[k], w0 = wk;
        int   i_lo, i_hi, j_lo, j_hi;

        if (sf < 1e-10f || sc < 1e-10f) continue;
        if (p->pri_up > 0.0f && p->pri_dn > 0.0f) {
            float ref_at_f = lerp1d(tfrq, ref_v, nf, xf);
            float sig_pri  = (xc >= ref_at_f) ? p->pri_up * ref_at_f : p->pri_dn * ref_at_f;
            float dv       = (xc - ref_at_f) / (sig_pri + 1.0f);

            wk *= expf(-0.5f * dv * dv);
        }
        i_lo = sat_int(floorf((xf - sf - tfrq[0]) / p->tdf));
        i_hi = sat_int(ceilf ((xf + sf - tfrq[0]) / p->tdf));
        j_lo = sat_int(floorf((xc - sc - p->cmin) / p->dc));
        j_hi = sat_int(ceilf ((xc + sc - p->cmin) / p->dc));
        if (i_lo < 0)       i_lo = 0;
        if (i_hi >= nf)     i_hi = nf - 1;
        if (j_lo < 0)       j_lo = 0;
        if (j_hi >= nc)     j_hi = nc - 1;
        for (j = j_lo; j <= j_hi; j++) {
            float v = (p->cmin + (float)j * p->dc - xc) / sc, kv;

            if (fabsf(v) >= 1.0f) continue;
            kv = cosf((float)HM_PI * 0.5f * v);
            for (i = i_lo; i <= i_hi; i++) {
                float u = (tfrq[i] - xf) / sf;

                if (u * u + v * v < 1.0f) {
                    float kk = cosf((float)HM_PI * 0.5f * u) * kv;
                    size_t o = (size_t)j * (size_t)nf + (size_t)i;

                    w->hmap[o] += wk * kk;
                    if (qual != NULL) w->hraw[o] += w0 * kk;
                }
            }
        }
    }

    /* the ridge, frequency by frequency */
    for (i = 0; i < nf * nc; i++) if (w->hmap[i] > gmax) gmax = w->hmap[i];
    if (gmax < 1e-10f) return 0;
    flr    = 0.1f * gmax;
    c_last = ref_v[0];
    for (i = 0; i < nf; i++) {
        float c_pred = ref_v[i], vel = 0.0f;
        int   jlo, jhi, jflr, jbst = -1;

        if (npick > 0) c_pred = p->ref_wt * ref_v[i] + (1.0f - p->ref_wt) * c_last;
        jlo  = sat_int(floorf((c_pred - p->hw_dn - p->cmin) / p->dc));
        jhi  = sat_int(ceilf ((c_pred + p->hw_up - p->cmin) / p->dc));
        /* the window's lowest cell is the first at or above reflo=, the
         * parabola moves the pick at most half a cell, as ftan's does,
         * and no pick of either kind lies below reflo= (issue #676) */
        jflr = sat_int(ceilf((p->vel_lo - p->cmin) / p->dc));
        if (jlo < jflr) jlo = jflr;
        if (jlo < 0)    jlo = 0;
        if (jhi >= nc)  jhi = nc - 1;
        if (!p->draw) {
            float best = -1.0f;

            for (j = jlo; j <= jhi; j++) {
                if (w->hmap[(size_t)j * (size_t)nf + (size_t)i] > best) {
                    best = w->hmap[(size_t)j * (size_t)nf + (size_t)i];
                    jbst = j;
                }
            }
            if (jbst < 0 || best <= flr) continue;
            vel = p->cmin + (float)jbst * p->dc;
            if (jbst > 0 && jbst < nc - 1) {
                float ym = w->hmap[(size_t)(jbst - 1) * (size_t)nf + (size_t)i];
                float y0 = w->hmap[(size_t)jbst * (size_t)nf + (size_t)i];
                float yp = w->hmap[(size_t)(jbst + 1) * (size_t)nf + (size_t)i];
                float dn = ym - 2.0f * y0 + yp;

                if (dn < -1e-10f) {
                    float fr = 0.5f * (ym - yp) / dn;

                    if (fr >  0.5f) fr =  0.5f;
                    if (fr < -0.5f) fr = -0.5f;
                    vel += fr * p->dc;
                }
            }
            if (vel < p->vel_lo) vel = p->vel_lo;
        } else {
            float wsum = 0.0f, r, acc = 0.0f;

            for (j = jlo; j <= jhi; j++) {
                float h = w->hmap[(size_t)j * (size_t)nf + (size_t)i];

                if (h > flr) wsum += h;
            }
            if (wsum < 1e-10f) continue;
            r = urand(&seed) * wsum;
            for (j = jlo; j <= jhi; j++) {
                float h = w->hmap[(size_t)j * (size_t)nf + (size_t)i];

                if (h > flr) acc += h;
                if (acc >= r) { jbst = j; break; }
            }
            if (jbst < 0) continue;
            {
                float u  = urand(&seed);
                float lo = p->cmin + ((float)jbst - 0.5f) * p->dc;
                float hi = p->cmin + ((float)jbst + 0.5f) * p->dc;

                /* uniform inside the part of the cell at or above reflo= */
                if (lo < p->vel_lo) vel = p->vel_lo + u * (hi - p->vel_lo);
                else                vel = p->cmin + ((float)jbst + u - 0.5f) * p->dc;
            }
        }
        if (npick > 0 && vel > c_last + p->slptol) continue;
        if (vel >= p->vmna && vel <= p->vmxa) {
            tobs[i] = vel;
            c_last  = vel;
            npick++;
        }
    }

    /* the quality: ridge dominance on the map without the prior. every
     * crossing seeds every branch, so a pair whose data do not single
     * out one ridge shows a comb of equal ridges c^2 / (2 f r) apart;
     * q = 1 - h2/h1, h1 the peak within 0.4 of that of the pick and h2
     * the largest value outside it */
    if (qual != NULL) {
        for (i = 0; i < nf; i++) {
            float c = tobs[i], dcb, h1 = 0.0f, h2 = 0.0f, q;
            int   jp, nl;

            if (c <= 0.0f) continue;
            dcb = c * c / (2.0f * tfrq[i] * dist_m + 1e-30f);
            jp  = sat_int(floorf((c - p->cmin) / p->dc + 0.5f));
            nl  = sat_int(ceilf(0.4f * dcb / p->dc));
            if (nl < 1) nl = 1;
            for (j = 0; j < nc; j++) {
                float h = w->hraw[(size_t)j * (size_t)nf + (size_t)i];

                if (abs(j - jp) <= nl) { if (h > h1) h1 = h; }
                else                   { if (h > h2) h2 = h; }
            }
            q = (h1 > 1e-10f) ? 1.0f - h2 / h1 : 0.0f;
            if (q < 0.0f) q = 0.0f;
            if (q > 1.0f) q = 1.0f;
            qual[i] = q;
        }
    }
    return npick;
}

static void work_free(hm_work *w)
{
    if (w == NULL) return;
    free(w->dots); free(w->wgt); free(w->sigf); free(w->sigc);
    free(w->hmap); free(w->hraw); free(w->bcnt); free(w->bstart); free(w->ord);
    free(w);
}

static hm_work *work_alloc(int nz, int nbrn, int nf, int nc, int wantq)
{
    hm_work *w   = calloc(1, sizeof *w);
    size_t   nd  = (size_t)nz * (size_t)nbrn;
    size_t   ngr = (size_t)nf * (size_t)nc;

    if (w == NULL) return NULL;
    w->dots   = malloc(nd * sizeof *w->dots);
    w->wgt    = malloc(nd * sizeof *w->wgt);
    w->sigf   = malloc(nd * sizeof *w->sigf);
    w->sigc   = malloc(nd * sizeof *w->sigc);
    w->ord    = malloc(nd * sizeof *w->ord);
    w->hmap   = malloc(ngr * sizeof *w->hmap);
    w->hraw   = wantq ? malloc(ngr * sizeof *w->hraw) : NULL;
    w->bcnt   = malloc((size_t)nbrn * sizeof *w->bcnt);
    w->bstart = malloc(((size_t)nbrn + 1) * sizeof *w->bstart);
    if (w->dots == NULL || w->wgt == NULL || w->sigf == NULL || w->sigc == NULL ||
        w->ord == NULL || w->hmap == NULL || (wantq && w->hraw == NULL) || w->bcnt == NULL ||
        w->bstart == NULL) {
        work_free(w);
        return NULL;
    }
    return w;
}

/* n floats, a short read refused */
static int read_floats_all(gb_file *f, float *buf, size_t n, gb_error *e)
{
    ssize_t got = gb_read_floats(f, buf, n, e);

    if (got < 0) return -1;
    if ((size_t)got < n) return gb_error_set(e, GB_E_IO, "an input ended early");
    return 0;
}

static int read_complex_all(gb_file *f, gb_complex *buf, size_t n, gb_error *e)
{
    ssize_t got = gb_read_complex(f, buf, n, e);

    if (got < 0) return -1;
    if ((size_t)got < n) return gb_error_set(e, GB_E_IO, "an input ended early");
    return 0;
}

static int is_float_fmt(const gb_file *f)
{
    gb_format t = gb_format_get(f);

    return t == GB_NATIVE_FLOAT || t == GB_XDR_FLOAT || t == GB_ASCII_FLOAT;
}

/* an output on two axes, opened and described; path null is the
 * primary output */
static gb_file *open_out(const gb_args *a, const char *path, gb_axis a1, gb_axis a2,
                         gb_error *e)
{
    gb_file *f = (path == NULL) ? gbcli_open_output(a, 1, e) : gb_open_write(path, e);

    if (f == NULL) return NULL;
    if (gbcli_stamp(f, gb_tool_find(PROG), a, 1, e) != 0 ||
        gb_axis_set(f, 1, a1, e) != 0 || gb_axis_set(f, 2, a2, e) != 0) {
        gb_discard(f);
        gb_close(f, NULL);
        return NULL;
    }
    return f;
}

/* a parameter that must be finite */
static int need_finite(const char *key, double v)
{
    if (isfinite(v)) return 0;
    fprintf(stderr, PROG ": %s= is not finite\n", key);
    return 1;
}

int gb_tool_pickheatmap(int argc, char **argv)
{
    gb_args      a;
    gb_error     e;
    gb_file     *in = NULL, *pf = NULL, *cf = NULL, *sf = NULL, *out = NULL;
    gb_file     *side_f[NSIDE];
    const char  *opath[NSIDE], *pickname;
    gb_complex  *dots = NULL, *curv = NULL;
    float       *ptab = NULL, *xy = NULL, *rraw = NULL, *tfrq = NULL, *ref_v = NULL;
    float       *tobs = NULL, *qual = NULL, *dist = NULL, *col = NULL, *tmp = NULL, *pout = NULL;
    float       *kz = NULL;
    const char  *spacing, *kname = NULL;
    hm_work    **wk = NULL;
    hm_par       p;
    gb_axis      af, ap;
    double       fmin, fmax, cmin, cmax, t0;
    int          nf, nc, nz, nbrn, npar, noff = 0, pn1, niter, ireal, seed, usecurves;
    int          nthr = 1, mode, it, ip, i, q, nrec = 0;
    long long    nbad = 0, nvalid = 0, nbadref = 0, noutside = 0;
    int          rc = 0;

    for (q = 0; q < NSIDE; q++) { opath[q] = NULL; side_f[q] = NULL; }
    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find(PROG), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail(PROG, &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find(PROG));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf(PROG " %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find(PROG), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    /* ---- parameters, every one checked before an output opens ---- */
    if (!gbcli_has(&a, "pairs")) { rc = fail_msg("pairs= must be given"); goto done; }
    if (gbcli_has(&a, "curves") && gbcli_has(&a, "ref")) {
        rc = fail_msg("give curves= or ref=, not both");
        goto done;
    }
    if (!gbcli_has(&a, "curves") && !gbcli_has(&a, "ref")) {
        rc = fail_msg("give curves= (the program's hvsr=n) or ref= (hvsr=y)");
        goto done;
    }
    if (!gbcli_has(&a, "fmin") || !gbcli_has(&a, "fmax")) {
        rc = fail_msg("fmin= and fmax= must be given");
        goto done;
    }
    usecurves = gbcli_has(&a, "curves");
    fmin      = gbcli_float(&a, "fmin", 0.0);
    fmax      = gbcli_float(&a, "fmax", 0.0);
    nf        = gbcli_int  (&a, "nf", 40);
    cmin      = gbcli_float(&a, "cmin", 200.0);
    cmax      = gbcli_float(&a, "cmax", 5000.0);
    nc        = gbcli_int  (&a, "nc", 400);
    niter     = gbcli_int  (&a, "niter", 1);
    ireal     = gbcli_int  (&a, "ireal", 0);
    seed      = gbcli_int  (&a, "seed", 42);
    pickname  = gbcli_str  (&a, "pick", "max");
    spacing   = gbcli_str  (&a, "spacing", "program");
    p.fwid    = (float)gbcli_float(&a, "fwidth", 3.0);
    p.fhgt    = (float)gbcli_float(&a, "cheight", 1.2);
    p.vmna    = (float)gbcli_float(&a, "vmin", 100.0);
    p.vmxa    = (float)gbcli_float(&a, "vmax", 5000.0);
    p.pri_up  = (float)gbcli_float(&a, "priorup", usecurves ? 0.15 : 2.0);
    p.pri_dn  = (float)gbcli_float(&a, "priordn", usecurves ? 0.5 : 1.0);
    p.hw_up   = (float)gbcli_float(&a, "hwup", usecurves ? 300.0 : 800.0);
    p.hw_dn   = (float)gbcli_float(&a, "hwdn", usecurves ? 2000.0 : 300.0);
    p.slptol  = (float)gbcli_float(&a, "slopetol", usecurves ? 25.0 : 0.0);
    p.ref_wt  = (float)gbcli_float(&a, "refwt", 0.8);
    p.vel_lo  = (float)gbcli_float(&a, "reflo", 100.0);
    {
        static const char *const fk[] = {
            "fmin", "fmax", "cmin", "cmax", "fwidth", "cheight", "vmin", "vmax", "priorup",
            "priordn", "hwup", "hwdn", "slopetol", "refwt", "reflo", "refhi", "p95wt"
        };

        for (q = 0; q < (int)(sizeof fk / sizeof fk[0]); q++) {
            if (need_finite(fk[q], gbcli_float(&a, fk[q], 0.0))) { rc = 1; goto done; }
        }
    }
    if (strcmp(pickname, "max") == 0)       p.draw = 0;
    else if (strcmp(pickname, "draw") == 0) p.draw = 1;
    else {
        fprintf(stderr, PROG ": pick=%s is not max or draw\n", pickname);
        rc = 1;
        goto done;
    }
    if (!(fmin > 0.0) || !(fmax > fmin) || nf < 2) {
        rc = fail_msg("need 0 < fmin < fmax and nf >= 2");
        goto done;
    }
    if (!(cmin > 0.0) || !(cmax > cmin) || nc < 2) {
        rc = fail_msg("need 0 < cmin < cmax and nc >= 2");
        goto done;
    }
    if ((size_t)nf * (size_t)nc > ((size_t)1 << 28)) {
        rc = fail_msg("nf= times nc= is too large a map");
        goto done;
    }
    if (!(p.vmna > 0.0f) || !(p.vmxa > p.vmna)) {
        rc = fail_msg("need 0 < vmin < vmax");
        goto done;
    }
    if (!(p.fwid > 0.0f) || !(p.fhgt > 0.0f)) {
        rc = fail_msg("fwidth= and cheight= must be positive");
        goto done;
    }
    if (p.pri_up < 0.0f || p.pri_dn < 0.0f || p.hw_up < 0.0f || p.hw_dn < 0.0f ||
        p.slptol < 0.0f) {
        rc = fail_msg("priorup=, priordn=, hwup=, hwdn= and slopetol= must not be negative");
        goto done;
    }
    if (niter < 1) { rc = fail_msg("niter= must be at least 1"); goto done; }
    if (strcmp(spacing, "program") != 0 && strcmp(spacing, "zeros") != 0) {
        fprintf(stderr, PROG ": spacing=%s is not program or zeros\n", spacing);
        rc = 1;
        goto done;
    }
    p.kz = NULL;
    for (q = 0; q < NSIDE; q++) {
        if (gbcli_output_named(&a, okey[q], &opath[q], &e) != 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
    }
    p.nf   = nf;
    p.nc   = nc;
    p.cmin = (float)cmin;
    p.tdf  = (float)(((float)fmax - (float)fmin) / (float)(nf - 1));
    p.dc   = ((float)cmax - (float)cmin) / (float)(nc - 1);

    /* ---- the dots: crossings, branches, pairs ---- */
    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_format_get(in) != GB_NATIVE_COMPLEX) {
        rc = fail_msg("the dots are complex: frequency the real part, velocity the imaginary");
        goto done;
    }
    nz   = gb_axis_get(in, 1).n;
    nbrn = gb_ndim(in) >= 2 ? gb_axis_get(in, 2).n : 1;
    if (nz < 1 || nbrn < 1 || gb_size(in) % ((int64_t)nz * nbrn) != 0 ||
        gb_size(in) / ((int64_t)nz * nbrn) > INT_MAX) {
        rc = fail_msg("the dots need crossings on axis 1, branches on axis 2, pairs beyond");
        goto done;
    }
    npar = (int)(gb_size(in) / ((int64_t)nz * nbrn));
    if (npar < 1) { rc = fail_msg("the dots hold no pair"); goto done; }
    if (strcmp(spacing, "zeros") == 0) {
        int kern;

        if (gbcli_has(&a, "kernel")) kname = gbcli_str(&a, "kernel", "j0");
        else if (gb_get_string(in, "kernel", &kname) != 0 || kname == NULL) kname = "j0";
        if      (strcmp(kname, "j0")  == 0) kern = 0;
        else if (strcmp(kname, "dj1") == 0) kern = 1;
        else if (strcmp(kname, "j1")  == 0) kern = 2;
        else {
            fprintf(stderr, PROG ": kernel=%s is not j0, dj1 or j1\n", kname);
            rc = 1;
            goto done;
        }
        if (nbrn > 4096) { rc = fail_msg("more branches than spacing=zeros finds zeros for"); goto done; }
        kz = malloc((size_t)nbrn * sizeof *kz);
        if (kz == NULL) { rc = fail_msg("out of memory"); goto done; }
        kernel_zeros(kern, nbrn, kz);
        p.kz = kz;
    }

    /* ---- the pair table ---- */
    pf = gb_open_read(gbcli_str(&a, "pairs", NULL), &e);
    if (pf == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    pn1 = gb_axis_get(pf, 1).n;
    if (!is_float_fmt(pf) || (pn1 != 6 && pn1 != 3) || gb_size(pf) != (int64_t)pn1 * npar) {
        fprintf(stderr, PROG ": pairs= must be float, n1 = 6 or 3, and n2 = %d pairs as the "
                "dots have\n", npar);
        rc = 1;
        goto done;
    }
    ptab = malloc((size_t)pn1 * (size_t)npar * sizeof *ptab);
    dist = malloc((size_t)npar * sizeof *dist);
    if (ptab == NULL || dist == NULL) { rc = fail_msg("out of memory"); goto done; }
    if (read_floats_all(pf, ptab, (size_t)pn1 * (size_t)npar, &e) != 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    {
        int nzero = 0;

        for (ip = 0; ip < npar; ip++) {
            const float *t = ptab + (size_t)ip * (size_t)pn1;
            double       d;

            if (pn1 == 3) {
                if (!isfinite(t[2])) { nzero = -1; break; }
                dist[ip] = t[2] * 1000.0f;            /* the program's km to m, in binary32 */
            } else {
                if (!isfinite(t[2]) || !isfinite(t[3]) || !isfinite(t[4]) || !isfinite(t[5])) {
                    nzero = -1;
                    break;
                }
                d        = hypot((double)t[4] - (double)t[2], (double)t[5] - (double)t[3]);
                dist[ip] = (float)d;
            }
            if (!(dist[ip] > 0.0f)) nzero++;
        }
        if (nzero < 0) { rc = fail_msg("pairs= holds a value that is not finite"); goto done; }
        if (nzero > 0)
            fprintf(stderr, PROG ": %d pair(s) at zero separation are left without picks\n",
                    nzero);
    }
    if (opath[O_PAIR] != NULL && pn1 == 3) {
        if (!gbcli_has(&a, "recs")) {
            rc = fail_msg("pairout= from a three-row pairs= needs recs=");
            goto done;
        }
        sf = gb_open_read(gbcli_str(&a, "recs", NULL), &e);
        if (sf == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
        nrec = (int)(gb_size(sf) / 2);
        if (!is_float_fmt(sf) || gb_axis_get(sf, 1).n != 2 || nrec < 1 ||
            gb_size(sf) != 2 * (int64_t)nrec) {
            rc = fail_msg("recs= must be float, n1 = 2 (x, y in metres), n2 = stations");
            goto done;
        }
        xy = malloc(2 * (size_t)nrec * sizeof *xy);
        if (xy == NULL) { rc = fail_msg("out of memory"); goto done; }
        if (read_floats_all(sf, xy, 2 * (size_t)nrec, &e) != 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
    }

    /* ---- the reference's input ---- */
    tfrq  = malloc((size_t)nf * sizeof *tfrq);
    ref_v = malloc((size_t)nf * sizeof *ref_v);
    tmp   = malloc((size_t)nf * sizeof *tmp);
    tobs  = malloc((size_t)nf * (size_t)npar * sizeof *tobs);
    col   = malloc((size_t)npar * sizeof *col);
    if (opath[O_Q] != NULL) qual = malloc((size_t)nf * (size_t)npar * sizeof *qual);
    if (tfrq == NULL || ref_v == NULL || tmp == NULL || tobs == NULL || col == NULL ||
        (opath[O_Q] != NULL && qual == NULL)) {
        rc = fail_msg("out of memory");
        goto done;
    }
    for (i = 0; i < nf; i++) tfrq[i] = (float)fmin + (float)i * p.tdf;
    if (usecurves) {
        cf = gb_open_read(gbcli_str(&a, "curves", NULL), &e);
        if (cf == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
        noff = gb_ndim(cf) >= 2 ? gb_axis_get(cf, 2).n : 1;
        if (gb_format_get(cf) != GB_NATIVE_COMPLEX || gb_axis_get(cf, 1).n != nbrn ||
            noff < 1 || gb_size(cf) != (int64_t)nbrn * noff * npar) {
            fprintf(stderr, PROG ": curves= must be complex, n1 = %d branches as the dots "
                    "have, n2 = offsets, n3 = %d pairs\n", nbrn, npar);
            rc = 1;
            goto done;
        }
    } else {
        const char *rname = gbcli_str(&a, "ref", NULL), *ulab, *plab;
        int64_t     nrow;

        cf = gb_open_read(rname, &e);
        if (cf == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
        ulab = gb_axis_get(cf, 1).unit;
        plab = gb_ndim(cf) >= 2 ? gb_axis_get(cf, 2).label : NULL;
        if (!is_float_fmt(cf) || gb_axis_get(cf, 1).n < 1) {
            rc = fail_msg("ref= must be float, frequency on axis 1");
            goto done;
        }
        /* layouts other tools write, refused rather than read as rows
         * (spec D18) */
        nrow = gb_size(cf) / gb_axis_get(cf, 1).n;
        if (nrow >= 2 && plab != NULL && strcmp(plab, "Pair") == 0) {
            fprintf(stderr, PROG ": ref=%s holds %lld curves on a Pair axis, as pickdisp, "
                    "ftan and pickheatmap write their picks, not one reference; window one "
                    "pair out (window n2=1 f2=...) or give a curve\n", rname, (long long)nrow);
            rc = 1;
            goto done;
        }
        if (gb_axis_get(cf, 1).n == 2 && (ulab == NULL || strcmp(ulab, "Hz") != 0)) {
            fprintf(stderr, PROG ": ref=%s has n1 = 2 and axis 1 not in Hz, the (frequency, "
                    "velocity) points pickdisp and ftan take as ref=; give the velocities "
                    "along a frequency axis, unit1=Hz\n", rname);
            rc = 1;
            goto done;
        }
        if (nrow == 2) {
            fprintf(stderr, PROG ": ref=%s has two rows, which is neither one curve nor an "
                    "HVSR envelope; give one curve (n2 = 1), or the envelope of three or "
                    "more rows\n", rname);
            rc = 1;
            goto done;
        }
    }

    /* ---- the outputs open before the work, so a bad name costs nothing ---- */
    af.n = nf;   af.o = fmin; af.d = (double)p.tdf; af.label = "Frequency"; af.unit = "Hz";
    ap.n = npar; ap.o = 0.0;  ap.d = 1.0;           ap.label = "Pair";      ap.unit = NULL;
    out = open_out(&a, NULL, af, ap, &e);
    if (out == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    for (q = 0; q < NSIDE; q++) {
        gb_axis a1 = af, a2 = ap;

        if (opath[q] == NULL) continue;
        if (q == O_PAIR) {
            a1.n = 6; a1.o = 0.0; a1.d = 1.0; a1.label = NULL; a1.unit = NULL;
        } else if (q == O_REF) {
            a2.n = 1; a2.label = NULL;
        }
        side_f[q] = open_out(&a, opath[q], a1, a2, &e);
        if (side_f[q] == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    }

    /* ---- the dots, whole ---- */
    if ((uint64_t)gb_size(in) > SIZE_MAX / sizeof *dots) {
        rc = fail_msg("the dots do not fit in memory");
        goto done;
    }
    dots = malloc((size_t)gb_size(in) * sizeof *dots);
    if (dots == NULL) { rc = fail_msg("out of memory: the dots are held whole"); goto done; }
    if (read_complex_all(in, dots, (size_t)gb_size(in), &e) != 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }

#ifdef _OPENMP
    nthr = omp_get_max_threads();
#endif
    wk = calloc((size_t)nthr, sizeof *wk);
    if (wk == NULL) { rc = fail_msg("out of memory"); goto done; }
    for (q = 0; q < nthr; q++) {
        wk[q] = work_alloc(nz, nbrn, nf, nc, qual != NULL);
        if (wk[q] == NULL) { rc = fail_msg("out of memory"); goto done; }
    }
    mode = a.verbose ? 1 : (isatty(2) ? 2 : 0);
    if (a.verbose)
        fprintf(stderr, PROG ": %d pairs, %d branches of %d crossings, %d frequencies from %g "
                "to %g Hz, %d velocities from %g to %g m/s, pick=%s, spacing=%s%s%s, %d "
                "thread(s)\n", npar, nbrn, nz, nf, fmin, fmax, nc, cmin, cmax, pickname, spacing,
                kz ? " of " : "", kz ? kname : "", nthr);

    /* ---- the reference ---- */
    if (usecurves) {
        size_t csz = (size_t)nbrn * (size_t)noff;
        float *sc4 = NULL;
        int    nseed = 0, done = 0, nknown = 0;

        curv = malloc(csz * (size_t)npar * sizeof *curv);
        sc4  = malloc(4 * (size_t)nbrn * (size_t)nthr * sizeof *sc4);
        if (curv == NULL || sc4 == NULL) {
            free(sc4);
            rc = fail_msg("out of memory");
            goto done;
        }
        if (read_complex_all(cf, curv, csz * (size_t)npar, &e) != 0) {
            free(sc4);
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
        t0 = now_s();
#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 64) reduction(+:nseed)
#endif
        for (ip = 0; ip < npar; ip++) {
            int    th = 0, dn;
            float *s;

#ifdef _OPENMP
            th = omp_get_thread_num();
#endif
            s = sc4 + 4 * (size_t)nbrn * (size_t)th;
            if (seed_curve(curv + csz * (size_t)ip, nbrn, noff, (float)fmin, (float)fmax, tfrq,
                           nf, tobs + (size_t)ip * (size_t)nf, s, s + nbrn, s + 2 * nbrn,
                           s + 3 * nbrn) > 0)
                nseed++;
#ifdef _OPENMP
#pragma omp atomic capture
#endif
            dn = ++done;
            if (dn % 2000 == 0 || dn == npar) {
#ifdef _OPENMP
#pragma omp critical(hm_progress)
#endif
                progress(mode, "seed", dn, npar, t0);
            }
        }
        free(sc4);
        for (i = 0; i < nf; i++) {
            ref_v[i] = column_stat(tobs, npar, nf, i, 0, col);
            if (ref_v[i] > 0.0f) nknown++;
        }
        fill_ref_gaps(ref_v, nf, 1500.0f);
        smooth_ref(ref_v, tmp, nf);
        clamp_ref(ref_v, nf, p.vel_lo, (float)gbcli_float(&a, "refhi", 5000.0));
        if (a.verbose)
            fprintf(stderr, PROG ": %d of %d pairs seeded; the reference runs %.0f to %.0f "
                    "m/s\n", nseed, npar, (double)ref_v[0], (double)ref_v[nf - 1]);
        if (nknown == 0)
            fprintf(stderr, PROG ": no frequency has three seeded pairs, so the reference is "
                    "1500 m/s, clamped\n");
    } else {
        int    nref = gb_axis_get(cf, 1).n, nref2 = (int)(gb_size(cf) / nref);
        double ro = gb_axis_get(cf, 1).o, rd = gb_axis_get(cf, 1).d;
        float *ref_f = NULL, *ref_c = NULL, rmx = 0.0f, rscl, p95wt;

        p95wt = (float)gbcli_float(&a, "p95wt", 0.92);
        rraw  = malloc((size_t)gb_size(cf) * sizeof *rraw);
        ref_f = malloc((size_t)nref * sizeof *ref_f);
        ref_c = malloc((size_t)nref * sizeof *ref_c);
        if (rraw == NULL || ref_f == NULL || ref_c == NULL) {
            free(ref_f); free(ref_c);
            rc = fail_msg("out of memory");
            goto done;
        }
        if (read_floats_all(cf, rraw, (size_t)gb_size(cf), &e) != 0) {
            free(ref_f); free(ref_c);
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
        for (i = 0; i < nref; i++) ref_f[i] = (float)ro + (float)i * (float)rd;
        if (nref2 >= 4) {
            const float *p50 = rraw + 2 * (size_t)nref, *p95 = rraw + 3 * (size_t)nref;

            for (i = 0; i < nref; i++) {
                float fi = (float)ro + (float)i * (float)rd;
                float wt = 1.0f - (fi - (float)fmin) / ((float)fmax - (float)fmin + 1e-10f);

                if (wt < 0.0f) wt = 0.0f;
                if (wt > 1.0f) wt = 1.0f;
                wt *= p95wt;
                ref_c[i] = (1.0f - wt) * p50[i] + wt * p95[i];
            }
        } else if (nref2 >= 3) {
            memcpy(ref_c, rraw + 2 * (size_t)nref, (size_t)nref * sizeof *ref_c);
        } else {
            memcpy(ref_c, rraw, (size_t)nref * sizeof *ref_c);
        }
        for (i = 0; i < nref; i++) {
            if (!isfinite(ref_c[i])) nbadref++;
            if (ref_c[i] > rmx) rmx = ref_c[i];
        }
        if (nbadref > 0 || nref < 1 || (nref > 1 && !(rd > 0.0)) || !isfinite(ro)) {
            free(ref_f); free(ref_c);
            rc = fail_msg("ref= must be finite, its frequencies increasing");
            goto done;
        }
        /* a bin of zero is outside the curve, as pickpanel writes it, and
         * is left out as ftan, eikonal and pickdisp leave it (issue #680) */
        {
            int nk = 0;

            for (i = 0; i < nref; i++) {
                if (ref_c[i] == 0.0f) continue;
                ref_f[nk] = ref_f[i];
                ref_c[nk] = ref_c[i];
                nk++;
            }
            if (nk == 0) {
                free(ref_f); free(ref_c);
                rc = fail_msg("ref= is zero at every frequency: no curve to follow");
                goto done;
            }
            if (nk < nref)
                fprintf(stderr, PROG ": ref=%s: %d of its %d frequency bins are zero, outside "
                        "the curve, and left out\n", gbcli_str(&a, "ref", NULL), nref - nk, nref);
            nref = nk;
        }
        rscl = (rmx < 50.0f) ? 1000.0f : 1.0f;
        if (rscl > 1.0f)
            fprintf(stderr, PROG ": ref= peaks below 50, so it is read as km/s\n");
        for (i = 0; i < nf; i++) ref_v[i] = rscl * lerp1d(ref_f, ref_c, nref, tfrq[i]);
        free(ref_f);
        free(ref_c);
        if (a.verbose)
            fprintf(stderr, PROG ": the reference runs %.0f to %.0f m/s\n", (double)ref_v[0],
                    (double)ref_v[nf - 1]);
    }

    /* ---- the passes ---- */
    for (it = 0; it < niter; it++) {
        int done = 0;

        nvalid = 0;
        t0     = now_s();
#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 64) reduction(+:nvalid, nbad)
#endif
        for (ip = 0; ip < npar; ip++) {
            int          th = 0, dn;
            unsigned int ps;

#ifdef _OPENMP
            th = omp_get_thread_num();
#endif
            /* the stream is a function of (pair, pass, realization, seed) only */
            ps = mix32((unsigned int)ip ^ mix32((unsigned int)it ^
                       mix32((unsigned int)ireal ^ mix32((unsigned int)seed))));
            if (ps == 0u) ps = 0x9e3779b9u;
            if (dist[ip] > 0.0f) {
                if (heatmap_pick(dots + (size_t)ip * (size_t)nz * (size_t)nbrn, nz, nbrn,
                                 dist[ip], &p, tfrq, ps, ref_v, tobs + (size_t)ip * (size_t)nf,
                                 qual ? qual + (size_t)ip * (size_t)nf : NULL, wk[th],
                                 &nbad) > 0)
                    nvalid++;
            } else {
                for (i = 0; i < nf; i++) tobs[(size_t)ip * (size_t)nf + (size_t)i] = 0.0f;
                if (qual)
                    for (i = 0; i < nf; i++) qual[(size_t)ip * (size_t)nf + (size_t)i] = 0.0f;
            }
#ifdef _OPENMP
#pragma omp atomic capture
#endif
            dn = ++done;
            if (dn % 2000 == 0 || dn == npar) {
#ifdef _OPENMP
#pragma omp critical(hm_progress)
#endif
                progress(mode, "picks", dn, npar, t0);
            }
        }
        if (it < niter - 1) {
            for (i = 0; i < nf; i++) {
                float v = column_stat(tobs, npar, nf, i, 1, col);

                if (v > 0.0f) ref_v[i] = v;
            }
            smooth_ref(ref_v, tmp, nf);
            clamp_ref(ref_v, nf, p.vel_lo, (float)gbcli_float(&a, "refhi", 5000.0));
            nbad = 0;
        }
    }
    if (nbad > 0)
        fprintf(stderr, PROG ": %lld dot(s) that are not finite were dropped\n", nbad);
    fprintf(stderr, PROG ": %lld of %d pairs picked\n", nvalid, npar);

    /* ---- the outputs ---- */
    if (gb_write_floats(out, tobs, (size_t)nf * (size_t)npar, &e) < 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    if (side_f[O_Q] != NULL &&
        gb_write_floats(side_f[O_Q], qual, (size_t)nf * (size_t)npar, &e) < 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    if (side_f[O_REF] != NULL && gb_write_floats(side_f[O_REF], ref_v, (size_t)nf, &e) < 0) {
        rc = gbcli_fail(PROG, &e);
        goto done;
    }
    if (side_f[O_PAIR] != NULL) {
        pout = calloc(6 * (size_t)npar, sizeof *pout);
        if (pout == NULL) { rc = fail_msg("out of memory"); goto done; }
        for (ip = 0; ip < npar; ip++) {
            const float *t = ptab + (size_t)ip * (size_t)pn1;
            float       *o = pout + 6 * (size_t)ip;

            if (pn1 == 6) {
                memcpy(o, t, 6 * sizeof *o);
            } else {
                int i2 = sat_int(t[0]), i3 = sat_int(t[1]);

                o[0] = (float)i3;
                o[1] = (float)i2;
                if (i2 >= 0 && i2 < nrec && i3 >= 0 && i3 < nrec) {
                    o[2] = xy[2 * (size_t)i3];
                    o[3] = xy[2 * (size_t)i3 + 1];
                    o[4] = xy[2 * (size_t)i2];
                    o[5] = xy[2 * (size_t)i2 + 1];
                } else {
                    noutside++;
                }
            }
        }
        if (noutside > 0)
            fprintf(stderr, PROG ": %lld pair(s) name a station outside recs=; their "
                    "coordinates are zero\n", noutside);
        if (gb_write_floats(side_f[O_PAIR], pout, 6 * (size_t)npar, &e) < 0) {
            rc = gbcli_fail(PROG, &e);
            goto done;
        }
    }

done:
    if (wk != NULL) for (q = 0; q < nthr; q++) work_free(wk[q]);
    free(wk);
    free(dots); free(curv); free(ptab); free(xy); free(rraw); free(tfrq); free(ref_v);
    free(tobs); free(qual); free(dist); free(col); free(tmp); free(pout); free(kz);
    gb_close(in, &e);
    gb_close(pf, &e);
    gb_close(cf, &e);
    gb_close(sf, &e);
    if (rc != 0) {
        gb_discard(out);
        for (q = 0; q < NSIDE; q++) gb_discard(side_f[q]);
    }
    for (q = 0; q < NSIDE; q++)
        if (gb_close(side_f[q], &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    gbcli_free(&a);
    return rc;
}
