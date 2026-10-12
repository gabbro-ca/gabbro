/* the detrend tool: Remove a slow trend from each trace: a spline through smoothed knots, or a Gaussian running mean, in passes.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, September 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 * Algorithm:  the natural cubic spline after de Boor (1978), A Practical
 *             Guide to Splines, Springer; the multi-pass residual scheme
 *             after Shragge (2026), MdetrendSpline, a maintainer's
 *             program.
 */
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _OPENMP
#include <omp.h>
#endif

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbutil.h"
#include "pocketfft/pocketfft.h"
#include "tools.h"

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

enum { TYPE_SPLINE, TYPE_GAUSS };

static int fail_msg(const char *msg)
{
    fprintf(stderr, "detrend: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* refuse a value the tool computes an index from when it is nan or
 * inf: every range test is false for nan, and the index would
 * saturate to an end the user did not ask for. */
static int need_finite(const char *key, double v)
{
    char b[GB_NUM_MAX];

    if (isfinite(v)) return 0;
    fprintf(stderr, "detrend: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

/* (int) of a double past int's range is undefined, and arm64 and
 * x86-64 give different bytes for it; saturate instead, so both
 * give the same. nan lands at INT_MIN. */
static int sat_int(double v)
{
    if (v >= 2147483647.0)    return INT_MAX;
    if (!(v > -2147483648.0)) return INT_MIN;
    return (int)v;
}

/* v extended by h samples at each end into ext (n + 2h), each end
 * along the least-squares line through the h + 1 samples nearest it,
 * the whole trace when shorter. a gaussian window of reach h then
 * finds samples on both sides of every point of the trace, so a line
 * comes out exactly: a window clipped at an end is one-sided, and its
 * mean leaves slope x sigma x sqrt(2/pi) (the first review of
 * 2026-09-25, 3.9). a mirrored end keeps that bias, and one reflected
 * through the end sample pins the trend to that sample's noise; the
 * line averages the noise over the window's reach. */
static void extend_ends(const double *v, int n, int h, double *ext)
{
    int    m = h + 1 < n ? h + 1 : n;
    int    e, i;

    memcpy(ext + h, v, (size_t)n * sizeof *v);
    if (h == 0) return;
    for (e = 0; e < 2; e++) {
        const int i0 = e == 0 ? 0 : n - m;
        double    xb = 0.0, yb = 0.0, sxy = 0.0, sxx = 0.0, b, a0;

        for (i = i0; i < i0 + m; i++) { xb += i; yb += v[i]; }
        xb /= m;
        yb /= m;
        for (i = i0; i < i0 + m; i++) {
            sxy += (i - xb) * (v[i] - yb);
            sxx += (i - xb) * (i - xb);
        }
        b  = sxx > 0.0 ? sxy / sxx : 0.0;
        a0 = yb - b * xb;
        for (i = 1; i <= h; i++) {
            if (e == 0) ext[h - i]         = a0 + b * (double)(-i);
            else        ext[h + n - 1 + i] = a0 + b * (double)(n - 1 + i);
        }
    }
}

/* the gaussian-weighted mean of v around sample c with standard
 * deviation sig samples, truncated at three, normalized over the
 * samples present */
static double gauss_mean_at(const double *v, int n, double c, double sig)
{
    int    lo, hi, i;
    double ws = 0.0, vs = 0.0;

    if (sig <= 0.0) {
        i = sat_int(floor(c + 0.5));
        if (i < 0) i = 0;
        if (i > n - 1) i = n - 1;
        return v[i];
    }
    lo = sat_int(floor(c - 3.0 * sig));
    hi = sat_int(ceil (c + 3.0 * sig));
    if (lo < 0) lo = 0;
    if (hi > n - 1) hi = n - 1;
    for (i = lo; i <= hi; i++) {
        double u = (i - c) / sig;
        double w = exp(-0.5 * u * u);

        ws += w;
        vs += w * v[i];
    }
    return ws > 0.0 ? vs / ws : 0.0;
}

/* the natural cubic spline through (x[k], y[k]), k < nk, evaluated at
 * every sample t = 0..n-1 into out; m and rhs are scratch of nk */
static void natural_spline(const double *x, const double *y, int nk,
                           int n, double *out, double *m, double *rhs,
                           double *sub, double *dg)
{
    int i, k;

    m[0] = m[nk - 1] = 0.0;
    if (nk > 2) {
        /* the tridiagonal system in the second derivatives */
        for (k = 1; k < nk - 1; k++) {
            double h0 = x[k] - x[k - 1], h1 = x[k + 1] - x[k];

            dg[k]  = 2.0 * (h0 + h1);
            sub[k] = h1;
            rhs[k] = 6.0 * ((y[k + 1] - y[k]) / h1 - (y[k] - y[k - 1]) / h0);
        }
        for (k = 2; k < nk - 1; k++) {
            double h0 = x[k] - x[k - 1];
            double f  = h0 / dg[k - 1];

            dg[k]  -= f * sub[k - 1];
            rhs[k] -= f * rhs[k - 1];
        }
        m[nk - 2] = rhs[nk - 2] / dg[nk - 2];
        for (k = nk - 3; k >= 1; k--)
            m[k] = (rhs[k] - sub[k] * m[k + 1]) / dg[k];
    }
    k = 0;
    for (i = 0; i < n; i++) {
        double t = (double)i, h, a, b;

        while (k < nk - 2 && t > x[k + 1]) k++;
        h = x[k + 1] - x[k];
        a = x[k + 1] - t;
        b = t - x[k];
        out[i] = m[k] * a * a * a / (6.0 * h) + m[k + 1] * b * b * b / (6.0 * h)
               + (y[k] / h - m[k] * h / 6.0) * a
               + (y[k + 1] / h - m[k + 1] * h / 6.0) * b;
    }
}

/* the gaussian running mean by fft convolution, normalized over the
 * samples present (the kernel convolved with ones); nfft >= 2n */
static int gauss_running(const double *v, int n, double sig, double *out,
                         double *bufa, double *bufb, double *bufk,
                         rfft_plan plan, int nfft)
{
    int    i, half = sat_int(ceil(3.0 * sig)), k;
    double s;

    if (half > n - 1) half = n - 1;
    for (i = 0; i < nfft; i++) { bufa[i] = 0.0; bufb[i] = 0.0; bufk[i] = 0.0; }
    for (i = 0; i < n; i++) { bufa[i] = v[i]; bufb[i] = 1.0; }
    for (k = -half; k <= half; k++) {
        double u = k / sig;

        bufk[(k + nfft) % nfft] = exp(-0.5 * u * u);
    }
    if (rfft_forward(plan, bufa, 1.0) != 0 || rfft_forward(plan, bufb, 1.0) != 0 ||
        rfft_forward(plan, bufk, 1.0) != 0) return -1;
    /* multiply in the halfcomplex packing: bin 0, then (re, im) pairs,
     * the nyquist bin alone at the end when nfft is even */
    bufa[0] *= bufk[0];
    bufb[0] *= bufk[0];
    for (k = 1; k < nfft / 2 + (nfft % 2); k++) {
        double kr = bufk[2 * k - 1], ki = bufk[2 * k];
        double ar = bufa[2 * k - 1], ai = bufa[2 * k];
        double br = bufb[2 * k - 1], bi = bufb[2 * k];

        bufa[2 * k - 1] = ar * kr - ai * ki;
        bufa[2 * k]     = ar * ki + ai * kr;
        bufb[2 * k - 1] = br * kr - bi * ki;
        bufb[2 * k]     = br * ki + bi * kr;
    }
    if (nfft % 2 == 0) {
        bufa[nfft - 1] *= bufk[nfft - 1];
        bufb[nfft - 1] *= bufk[nfft - 1];
    }
    s = 1.0 / (double)nfft;
    if (rfft_backward(plan, bufa, s) != 0 || rfft_backward(plan, bufb, s) != 0) return -1;
    for (i = 0; i < n; i++) out[i] = bufb[i] > 0.0 ? bufa[i] / bufb[i] : 0.0;
    return 0;
}

/* the gaussian weights of every knot, tabulated once: they depend on
 * the knot and the width, never on the trace, and the exponential
 * was the cost of the spline path. the sums run in the order
 * gauss_mean_at runs them, so the mean is the same to the bit. */
struct ktab {
    int     *lo;        /* the first sample of knot k's window */
    int     *cnt;       /* the samples in it */
    int64_t *off;       /* where its weights start */
    double  *ws;        /* its weight sum */
    double  *w;         /* the weights of every knot, end to end */
};

#define KTAB_MAX ((int64_t)1 << 25)     /* [doubles] the largest table */

static void ktab_free(struct ktab *t)
{
    if (t == NULL) return;
    free(t->lo);
    free(t->cnt);
    free(t->off);
    free(t->ws);
    free(t->w);
    free(t);
}

/* the window of knot c: the samples within three widths, clipped */
static void knot_window(double c, double sig, int n, int *lo, int *hi)
{
    *lo = sat_int(floor(c - 3.0 * sig));
    *hi = sat_int(ceil (c + 3.0 * sig));
    if (*lo < 0) *lo = 0;
    if (*hi > n - 1) *hi = n - 1;
}

/* the table for knots x[k] of width sig over n samples: NULL when it
 * would be too large, the caller then summing on the fly, or when
 * memory ran out, which *oom tells apart. the knots at whole samples
 * (a knot spacing that is a multiple of d1, the usual case) share
 * one row, since their weight is a function of the offset i - c
 * alone and i - c is exact; any other knot gets a row of its own. */
static struct ktab *ktab_make(const double *x, int nk, int n, double sig,
                              int *oom)
{
    struct ktab *t;
    int64_t      tot = 0, shared, jmin = 0, jmax = -1, m;
    int          k, i, lo, hi;

    *oom = 0;
    for (k = 0; k < nk; k++) {
        knot_window(x[k], sig, n, &lo, &hi);
        if (x[k] == floor(x[k])) {
            int64_t jl = lo - (int64_t)x[k], jh = hi - (int64_t)x[k];

            if (jmax < jmin || jl < jmin) jmin = jl;
            if (jmax < jmin || jh > jmax) jmax = jh;
        } else {
            tot += hi - lo + 1;
        }
    }
    shared = jmax >= jmin ? jmax - jmin + 1 : 0;
    tot   += shared;
    if (tot > KTAB_MAX) return NULL;
    t = calloc(1, sizeof *t);
    if (t == NULL) { *oom = 1; return NULL; }
    t->lo  = malloc((size_t)nk * sizeof *t->lo);
    t->cnt = malloc((size_t)nk * sizeof *t->cnt);
    t->off = malloc((size_t)nk * sizeof *t->off);
    t->ws  = malloc((size_t)nk * sizeof *t->ws);
    t->w   = malloc((size_t)tot * sizeof *t->w);
    if (t->lo == NULL || t->cnt == NULL || t->off == NULL ||
        t->ws == NULL || t->w == NULL) {
        ktab_free(t);
        *oom = 1;
        return NULL;
    }
    for (m = 0; m < shared; m++) {
        double u = (double)(jmin + m) / sig;

        t->w[m] = exp(-0.5 * u * u);
    }
    tot = shared;
    for (k = 0; k < nk; k++) {
        double c  = x[k];
        double ws = 0.0;

        knot_window(c, sig, n, &lo, &hi);
        t->lo[k]  = lo;
        t->cnt[k] = hi - lo + 1;
        if (c == floor(c)) {
            t->off[k] = (lo - (int64_t)c) - jmin;
        } else {
            t->off[k] = tot;
            for (i = lo; i <= hi; i++) {
                double u = (i - c) / sig;

                t->w[tot++] = exp(-0.5 * u * u);
            }
        }
        for (m = 0; m < t->cnt[k]; m++) ws += t->w[t->off[k] + m];
        t->ws[k] = ws;
    }
    return t;
}

/* the bytes a table holds */
static int64_t ktab_bytes(const struct ktab *t, int nk)
{
    int64_t n = 0;
    int     k;

    if (t == NULL) return 0;
    for (k = 0; k < nk; k++)
        if (t->off[k] + t->cnt[k] > n) n = t->off[k] + t->cnt[k];
    return n * (int64_t)sizeof *t->w +
           nk * (int64_t)(sizeof *t->lo + sizeof *t->cnt +
                          sizeof *t->off + sizeof *t->ws);
}

/* gauss_mean_at for knot k, from the table */
static double gauss_mean_tab(const double *v, const struct ktab *t, int k)
{
    const double *w  = t->w + t->off[k];
    const double *vv = v + t->lo[k];
    double        vs = 0.0;
    int           i;

    for (i = 0; i < t->cnt[k]; i++) vs += w[i] * vv[i];
    return t->ws[k] > 0.0 ? vs / t->ws[k] : 0.0;
}

/* what every thread needs of its own */
struct scratch {
    double   *work, *trend, *total, *ext;
    double   *ky, *km, *krhs, *ksub, *kdg;
    double   *bufa, *bufb, *bufk;
    rfft_plan plan;
};

/* what every trace shares, read only */
struct setup {
    int                type, nin, nk, nfft, ntap, npass, subtract;
    int                h, next;       /* [samples] the end extension, and n + 2h */
    double             conv, sig;
    const double      *kx, *kxe;      /* [samples] the knots, and on the extension */
    const struct ktab *tab;
};

/* one trace: the trend estimated and removed npass times, the
 * residual (or the trend) into res, the trend into tres when asked.
 * res may be the trace itself. */
static int detrend_trace(const float *trace, float *res, float *tres,
                         const struct setup *s, struct scratch *sc)
{
    double *work = sc->work, *trend = sc->trend, *total = sc->total;
    double  drms = 0.0;
    int     i, k, p;

    for (i = 0; i < s->nin; i++) {
        work[i]  = trace[i];
        total[i] = 0.0;
        drms    += work[i] * work[i];
    }
    drms = sqrt(drms / s->nin);
    for (p = 0; p < s->npass; p++) {
        double trms = 0.0;

        /* the copy the trend is estimated from, tapered */
        memcpy(trend, work, (size_t)s->nin * sizeof *trend);
        for (i = 0; i < s->ntap; i++) {
            double w = 0.5 * (1.0 - cos(M_PI * (i + 0.5) / s->ntap));

            trend[i]              *= w;
            trend[s->nin - 1 - i] *= w;
        }
        extend_ends(trend, s->nin, s->h, sc->ext);
        if (s->type == TYPE_SPLINE) {
            for (k = 0; k < s->nk; k++)
                sc->ky[k] = s->tab != NULL
                          ? gauss_mean_tab(sc->ext, s->tab, k)
                          : gauss_mean_at(sc->ext, s->next, s->kxe[k], s->sig);
            natural_spline(s->kx, sc->ky, s->nk, s->nin, trend, sc->km,
                           sc->krhs, sc->ksub, sc->kdg);
        } else {
            if (gauss_running(sc->ext, s->next, s->sig, sc->ext, sc->bufa,
                              sc->bufb, sc->bufk, sc->plan, s->nfft) != 0)
                return -1;
            memcpy(trend, sc->ext + s->h, (size_t)s->nin * sizeof *trend);
        }
        for (i = 0; i < s->nin; i++) {
            work[i]  -= trend[i];
            total[i] += trend[i];
            trms     += trend[i] * trend[i];
        }
        trms = sqrt(trms / s->nin);
        if (s->conv > 0.0 && drms > 0.0 && trms / drms < s->conv) break;
    }
    for (i = 0; i < s->nin; i++)
        res[i] = (float)(s->subtract ? work[i] : total[i]);
    if (tres != NULL)
        for (i = 0; i < s->nin; i++) tres[i] = (float)total[i];
    return 0;
}

int gb_tool_detrend(int argc, char **argv)
{
    gb_args         a;
    gb_error        e;
    gb_file        *in = NULL, *out = NULL, *tf = NULL;
    float          *data = NULL, *tout = NULL;
    double         *kx = NULL, *kxe = NULL;
    struct ktab    *tab = NULL;
    struct scratch *scr = NULL;
    struct setup    s;
    const char     *tpath, *ts;
    gb_axis         ax1;
    double          knot, smooth, conv, taper, dt, sig;
    int             type, npass, subtract, nin, nk, nfft = 0, ntap, h, next;
    int             nthr = 1, nblk, tpt, t;
    int64_t         ntr, tr, budget, fixed, per_thread, per_trace, avail;
    int             k, rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("detrend"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("detrend", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("detrend"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("detrend %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("detrend"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    ts = gbcli_str(&a, "type", "spline");
    if (strcmp(ts, "spline") == 0)     type = TYPE_SPLINE;
    else if (strcmp(ts, "gauss") == 0) type = TYPE_GAUSS;
    else {
        fprintf(stderr, "detrend: type=%s is not spline or gauss\n", ts);
        rc = 1;
        goto done;
    }
    budget = gbcli_mem_budget(&a, "detrend");
    if (budget < 0) { gbcli_free(&a); return 1; }
    npass    = gbcli_int  (&a, "npass", 1);
    conv     = gbcli_float(&a, "conv", 1e-4);
    taper    = gbcli_float(&a, "taper", 0.0);
    subtract = gbcli_bool (&a, "subtract", 1);
    if (gbcli_output_named(&a, "trendout", &tpath, &e) != 0) {
        rc = gbcli_fail("detrend", &e);
        goto done;
    }
    if (need_finite("conv", conv) || need_finite("taper", taper)) {
        rc = 1;
        goto done;
    }
    if (type == TYPE_SPLINE) {
        if (!gbcli_has(&a, "knot")) {
            rc = fail_msg("type=spline needs knot=, the knot spacing");
            goto done;
        }
        knot   = gbcli_float(&a, "knot", 0.0);
        smooth = gbcli_has(&a, "smooth") ? gbcli_float(&a, "smooth", 0.0) : 0.5 * knot;
        if (need_finite("knot", knot) || need_finite("smooth", smooth)) {
            rc = 1;
            goto done;
        }
        if (!(knot > 0.0) || !(smooth >= 0.0)) {
            rc = fail_msg("need knot= positive and smooth= not negative");
            goto done;
        }
    } else {
        knot = 0.0;
        if (gbcli_has(&a, "smooth") &&
            need_finite("smooth", gbcli_float(&a, "smooth", 0.0))) {
            rc = 1;
            goto done;
        }
        if (!gbcli_has(&a, "smooth") || !(gbcli_float(&a, "smooth", 0.0) > 0.0)) {
            rc = fail_msg("type=gauss needs smooth= positive, the running mean's width");
            goto done;
        }
        smooth = gbcli_float(&a, "smooth", 0.0);
    }
    if (npass < 1 || !(conv >= 0.0) || !(taper >= 0.0)) {
        rc = fail_msg("need npass at least 1, conv and taper not negative");
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("detrend", &e); goto done; }
    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        rc = fail_msg("float data only; run dd first");
        goto done;
    }
    ax1 = gb_axis_get(in, 1);
    nin = ax1.n;
    dt  = ax1.d;
    if (gb_ndim(in) < 1 || nin < 2 || !(dt > 0.0)) {
        rc = fail_msg("axis 1 needs at least two samples and a positive d1");
        goto done;
    }
    ntr  = gb_size(in) / nin;
    ntap = sat_int(floor(taper / dt));
    if ((int64_t)2 * ntap > nin) {
        rc = fail_msg("taper= covers more than the trace");
        goto done;
    }
    if (type == TYPE_SPLINE) {
        double span = (double)(nin - 1) * dt;
        double nkd  = floor(span / knot + 1e-9) + 1.0;

        if (span - (nkd - 1.0) * knot > 1e-9 * knot) nkd += 1.0;      /* the end knot */
        if (nkd > (double)(INT_MAX - 1)) {
            rc = fail_msg("knot= puts more knots on the trace than an int "
                          "can count");
            goto done;
        }
        nk = (int)nkd;
        if (nk < 2 || span < knot) {
            char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

            fprintf(stderr, "detrend: a trace of %s is shorter than two knots at "
                    "knot=%s\n", num(b1, span), num(b2, knot));
            rc = 1;
            goto done;
        }
    } else {
        nk = 0;
    }

    /* a block of traces in memory at a time, a few per thread,
     * detrended in parallel with a scratch set, and for gauss a
     * plan, per thread. a trace may be a station's year, so the
     * thread count and the block are what mem= allows: each thread
     * holds three double copies of a trace and one of the trace
     * extended by the window's reach at each end, and never fewer
     * than one thread and one trace, which is what ran before. */
    sig = smooth / dt;
    if (sig > 0.0 && !(ceil(3.0 * sig) <= (double)(INT_MAX / 8 - nin))) {
        rc = fail_msg("smooth= reaches further than an int counts samples");
        goto done;
    }
    h    = sig > 0.0 ? sat_int(ceil(3.0 * sig)) : 0;
    next = nin + 2 * h;
    if (type == TYPE_SPLINE) {
        int oom;

        kx  = malloc((size_t)nk * sizeof *kx);
        kxe = malloc((size_t)nk * sizeof *kxe);
        if (kx == NULL || kxe == NULL) { rc = fail_msg("out of memory"); goto done; }
        for (k = 0; k < nk - 1; k++) kx[k] = k * knot / dt;
        kx[nk - 1] = (double)(nin - 1);
        if (kx[nk - 1] < kx[nk - 2] + 0.5) kx[nk - 2] = 0.5 * (kx[nk - 3 >= 0 ? nk - 3 : 0] + kx[nk - 1]);
        for (k = 0; k < nk; k++) kxe[k] = kx[k] + (double)h;
        if (sig > 0.0) {
            tab = ktab_make(kxe, nk, next, sig, &oom);
            if (oom) { rc = fail_msg("out of memory"); goto done; }
        }
    } else {
        nfft = 1;
        while (nfft < 2 * next) nfft *= 2;
    }
    fixed      = ktab_bytes(tab, nk) + 2 * nk * (int64_t)sizeof *kx;
    per_thread = (3 * (int64_t)nin + (int64_t)next) * (int64_t)sizeof(double)
               + (type == TYPE_SPLINE
                  ? 5 * (int64_t)nk * (int64_t)sizeof(double)
                  : 4 * (int64_t)nfft * (int64_t)sizeof(double));
    per_trace  = (tpath != NULL ? 2 : 1) * (int64_t)nin * (int64_t)sizeof *data;
    avail      = budget - fixed;
#ifdef _OPENMP
    nthr = omp_get_max_threads();
#endif
    if (nthr > ntr) nthr = (int)ntr;
    if (nthr > avail / (per_thread + per_trace))
        nthr = (int)(avail / (per_thread + per_trace));
    if (nthr < 1) nthr = 1;
    tpt = 4;
    if (tpt > (avail - nthr * per_thread) / (nthr * per_trace))
        tpt = (int)((avail - nthr * per_thread) / (nthr * per_trace));
    if (tpt < 1) tpt = 1;
    nblk = nthr * tpt;
    if (nblk > ntr) nblk = (int)ntr;
    data = malloc((size_t)nblk * (size_t)nin * sizeof *data);
    scr  = calloc((size_t)nthr, sizeof *scr);
    if (data == NULL || scr == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    if (tpath != NULL) {
        tout = malloc((size_t)nblk * (size_t)nin * sizeof *tout);
        if (tout == NULL) { rc = fail_msg("out of memory"); goto done; }
    }
    for (t = 0; t < nthr; t++) {
        struct scratch *sc = scr + t;

        sc->work  = malloc((size_t)nin * sizeof *sc->work);
        sc->trend = malloc((size_t)nin * sizeof *sc->trend);
        sc->total = malloc((size_t)nin * sizeof *sc->total);
        sc->ext   = malloc((size_t)next * sizeof *sc->ext);
        if (sc->work == NULL || sc->trend == NULL || sc->total == NULL ||
            sc->ext == NULL) {
            rc = fail_msg("out of memory");
            goto done;
        }
        if (type == TYPE_SPLINE) {
            sc->ky   = malloc((size_t)nk * sizeof *sc->ky);
            sc->km   = malloc((size_t)nk * sizeof *sc->km);
            sc->krhs = malloc((size_t)nk * sizeof *sc->krhs);
            sc->ksub = malloc((size_t)nk * sizeof *sc->ksub);
            sc->kdg  = malloc((size_t)nk * sizeof *sc->kdg);
            if (sc->ky == NULL || sc->km == NULL || sc->krhs == NULL ||
                sc->ksub == NULL || sc->kdg == NULL) {
                rc = fail_msg("out of memory");
                goto done;
            }
        } else {
            sc->bufa = malloc((size_t)nfft * sizeof *sc->bufa);
            sc->bufb = malloc((size_t)nfft * sizeof *sc->bufb);
            sc->bufk = malloc((size_t)nfft * sizeof *sc->bufk);
            sc->plan = make_rfft_plan((size_t)nfft);
            if (sc->bufa == NULL || sc->bufb == NULL || sc->bufk == NULL ||
                sc->plan == NULL) {
                rc = fail_msg("out of memory");
                goto done;
            }
        }
    }
    s.type     = type;
    s.nin      = nin;
    s.nk       = nk;
    s.nfft     = nfft;
    s.ntap     = ntap;
    s.npass    = npass;
    s.subtract = subtract;
    s.conv     = conv;
    s.sig      = sig;
    s.h        = h;
    s.next     = next;
    s.kx       = kx;
    s.kxe      = kxe;
    s.tab      = tab;

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("detrend", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("detrend"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("detrend", &e);
        goto done;
    }
    if (tpath != NULL) {
        tf = gb_open_write(tpath, &e);
        if (tf == NULL) { rc = gbcli_fail("detrend", &e); goto done; }
        if (gbcli_stamp(tf, gb_tool_find("detrend"), &a, 1, &e) != 0 ||
            gb_copy_meta(in, tf, &e) != 0) {
            rc = gbcli_fail("detrend", &e);
            goto done;
        }
    }

    for (tr = 0; tr < ntr; tr += nblk) {
        const int nb  = ntr - tr < nblk ? (int)(ntr - tr) : nblk;
        int       bad = 0;
        int       b;

        if (gb_read_floats(in, data, (size_t)nb * (size_t)nin, &e) <
            (ssize_t)nb * nin) {
            rc = gb_error_ok(&e) ? fail_msg("the input ended early") : gbcli_fail("detrend", &e);
            goto done;
        }
#ifdef _OPENMP
#pragma omp parallel for schedule(static) num_threads(nthr)
#endif
        for (b = 0; b < nb; b++) {
            float *row = data + (size_t)b * (size_t)nin;
            int    th  = 0;

#ifdef _OPENMP
            th = omp_get_thread_num();
#endif
            if (detrend_trace(row, row,
                              tout ? tout + (size_t)b * (size_t)nin : NULL,
                              &s, scr + th) != 0)
                bad = 1;
        }
        if (bad) {
            rc = fail_msg("the transform failed (out of memory)");
            goto done;
        }
        if (gb_write_floats(out, data, (size_t)nb * (size_t)nin, &e) < 0) {
            rc = gbcli_fail("detrend", &e);
            goto done;
        }
        if (tf != NULL &&
            gb_write_floats(tf, tout, (size_t)nb * (size_t)nin, &e) < 0) {
            rc = gbcli_fail("detrend", &e);
            goto done;
        }
    }

done:
    free(data);
    free(tout);
    free(kx);
    free(kxe);
    ktab_free(tab);
    if (scr != NULL) {
        for (t = 0; t < nthr; t++) {
            struct scratch *sc = scr + t;

            free(sc->work);
            free(sc->trend);
            free(sc->total);
            free(sc->ext);
            free(sc->ky);
            free(sc->km);
            free(sc->krhs);
            free(sc->ksub);
            free(sc->kdg);
            free(sc->bufa);
            free(sc->bufb);
            free(sc->bufk);
            if (sc->plan) destroy_rfft_plan(sc->plan);
        }
        free(scr);
    }
    gb_close(in, &e);
    if (rc != 0) { gb_discard(out); gb_discard(tf); }
    gb_close(tf, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("detrend", &e);
    gbcli_free(&a);
    return rc;
}
