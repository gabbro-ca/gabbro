/* the deburst tool: Bring each trace's envelope, or its spectral magnitude, down to a threshold.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, September 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 * Algorithm:  Girard (2019), UWA PhD thesis, ch. 3,
 *             doi:10.26182/5d1ad35f77f01;
 *             Girard and Shragge (2020), Geophysical Prospecting
 *             68(1):293-312, doi:10.1111/1365-2478.12794;
 *             after Claerbout (2014), Geophysical Image
 *             Estimation by Example, LULU Press.
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "pocketfft/pocketfft.h"
#include "tools.h"

#define CHUNK 65536     /* samples a block of traces fills, at least one trace */

enum { DOMAIN_TIME, DOMAIN_FREQ };
enum { CLIP_HARD, CLIP_SOFT };

static int fail_msg(const char *msg)
{
    fprintf(stderr, "deburst: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

static int cmp_double(const void *pa, const void *pb)
{
    double a = *(const double *)pa, b = *(const double *)pb;

    return a < b ? -1 : a > b ? 1 : 0;
}

/* the q-th percentile of n values, sorted here into scratch, linearly
 * interpolated between order statistics as quantile does. */
static double percentile(const double *v, int n, double q, double *scratch)
{
    double pos = q / 100.0 * (double)(n - 1);
    int    lo  = (int)floor(pos);
    double fr  = pos - (double)lo;

    memcpy(scratch, v, (size_t)n * sizeof *scratch);
    qsort(scratch, (size_t)n, sizeof *scratch, cmp_double);
    if (lo >= n - 1) return scratch[n - 1];
    return scratch[lo] + fr * (scratch[lo + 1] - scratch[lo]);
}

/* the gain that brings an amplitude a to the threshold R: hard is
 * min(1, R/a); soft is claerbout's 1/sqrt(1 + (a/R)^2). */
static double gain_of(double a, double R, int clip)
{
    if (clip == CLIP_SOFT) {
        double q = R > 0.0 ? a / R : (a > 0.0 ? HUGE_VAL : 0.0);

        return 1.0 / sqrt(1.0 + q * q);
    }
    if (a <= R) return 1.0;
    return R / a;
}

/* the running median of n values over the clipped box of half-width
 * plus one r, into out; scratch holds 2r-1 values. */
static void running_median(const double *v, int n, int r, double *out,
                           double *scratch)
{
    int i, k;

    for (i = 0; i < n; i++) {
        int64_t lo = (int64_t)i - r + 1;
        int64_t hi = (int64_t)i + r - 1;
        int     m;

        if (lo < 0)     lo = 0;
        if (hi > n - 1) hi = n - 1;
        m = (int)(hi - lo + 1);
        for (k = 0; k < m; k++) scratch[k] = v[lo + k];
        qsort(scratch, (size_t)m, sizeof *scratch, cmp_double);
        out[i] = m % 2 ? scratch[m / 2]
                       : 0.5 * (scratch[m / 2 - 1] + scratch[m / 2]);
    }
}

/* sample i of a trace held as float (f) or as double (d), the other
 * NULL: a float widens exactly. */
static double get(const float *f, const double *d, int i)
{
    return d != NULL ? d[i] : (double)f[i];
}

/* v stored as sample i: a float trace takes it narrowed, as the float
 * path has always stored it. */
static void put(float *f, double *d, int i, double v)
{
    if (d != NULL) d[i] = v;
    else           f[i] = (float)v;
}

/* the envelope of one trace, as the envelope tool computes it; the
 * trace is float (trace) or double (dtr), the other NULL */
static int envelope_of(cfft_plan plan, const float *trace,
                       const double *dtr, int n, double *cx, double *env)
{
    int i, k;

    for (i = 0; i < n; i++) {
        cx[2 * i]     = get(trace, dtr, i);
        cx[2 * i + 1] = 0.0;
    }
    if (cfft_forward(plan, cx, 1.0) != 0) return -1;
    for (k = 1; k < n; k++) {
        if (2 * k < n) {
            cx[2 * k]     *= 2.0;
            cx[2 * k + 1] *= 2.0;
        } else if (2 * k > n) {
            cx[2 * k]     = 0.0;
            cx[2 * k + 1] = 0.0;
        }
    }
    if (cfft_backward(plan, cx, 1.0 / (double)n) != 0) return -1;
    for (i = 0; i < n; i++)
        env[i] = sqrt(cx[2 * i] * cx[2 * i] + cx[2 * i + 1] * cx[2 * i + 1]);
    return 0;
}

/* domain=time: gain the trace by min(1, R/envelope); niter passes
 * repeat it on the last output, stopping early within tol of R. a
 * float trace is narrowed after each pass, a double one is not. */
static int deburst_time(cfft_plan plan, float *trace, double *dtr, int n,
                        int has_thr, double thr, double pct, int clip,
                        int niter, double tol, double *cx, double *env,
                        double *scratch)
{
    double R = thr;
    int    pass, i;

    for (pass = 0; pass < niter; pass++) {
        double emax = 0.0;

        if (envelope_of(plan, trace, dtr, n, cx, env) != 0) return -1;
        if (pass == 0 && !has_thr) R = percentile(env, n, pct, scratch);
        for (i = 0; i < n; i++) if (env[i] > emax) emax = env[i];
        if (clip == CLIP_HARD && emax <= R * (1.0 + tol)) break;
        for (i = 0; i < n; i++) {
            double g = gain_of(env[i], R, clip);

            if (g < 1.0) put(trace, dtr, i, get(trace, dtr, i) * g);
        }
        if (clip == CLIP_SOFT) break;
    }
    return 0;
}

/* domain=freq: gain each bin of the half spectrum by min(1, R/|X|)
 * and transform back; the phase rides along untouched. the trace is
 * float (trace) or double (dtr), the other NULL. */
static int deburst_freq(rfft_plan plan, float *trace, double *dtr, int n,
                        int has_thr, double thr, double pct, int clip,
                        int rect, double ratio, double *hc, double *mag,
                        double *thrs, double *scratch)
{
    int    nf = n / 2 + 1;
    double R  = thr;
    int    i, k;

    for (i = 0; i < n; i++) hc[i] = get(trace, dtr, i);
    if (rfft_forward(plan, hc, 1.0) != 0) return -1;

    /* halfcomplex: hc[0] is bin 0; bin k is (hc[2k-1], hc[2k]); an
     * even length puts the nyquist bin alone at hc[n-1]. */
    mag[0] = fabs(hc[0]);
    for (k = 1; k < nf; k++) {
        if (2 * k == n) mag[k] = fabs(hc[n - 1]);
        else mag[k] = sqrt(hc[2 * k - 1] * hc[2 * k - 1]
                         + hc[2 * k]     * hc[2 * k]);
    }
    /* one threshold for the trace, or one per bin from the running
     * median of its neighbours */
    if (rect > 0) {
        running_median(mag, nf, rect, thrs, scratch);
        for (k = 0; k < nf; k++) thrs[k] *= ratio;
    } else {
        if (!has_thr) R = percentile(mag, nf, pct, scratch);
        for (k = 0; k < nf; k++) thrs[k] = R;
    }

    for (k = 0; k < nf; k++) {
        double g = gain_of(mag[k], thrs[k], clip);

        if (g >= 1.0) continue;
        if (k == 0) {
            hc[0] *= g;
        } else if (2 * k == n) {
            hc[n - 1] *= g;
        } else {
            hc[2 * k - 1] *= g;
            hc[2 * k]     *= g;
        }
    }
    if (rfft_backward(plan, hc, 1.0 / (double)n) != 0) return -1;
    for (i = 0; i < n; i++) put(trace, dtr, i, hc[i]);
    return 0;
}

int gb_tool_deburst(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in      = NULL;
    gb_file    *out     = NULL;
    float      *data    = NULL;
    double     *ddat    = NULL;     /* a double input's traces */
    double     *cx      = NULL;
    double     *env     = NULL;
    double     *scratch = NULL;
    double     *thrs    = NULL;
    cfft_plan   cplan   = NULL;
    rfft_plan   rplan   = NULL;
    const char *dom, *clips, *back;
    double      pct, thr, tol, ratio;
    int         domain, has_thr, niter, nin, clip, rect, local, nblk, dbl;
    int64_t     total, ntr, tr;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("deburst"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("deburst", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("deburst"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("deburst %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("deburst"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    dom = gbcli_str(&a, "domain", NULL);
    if (dom == NULL || (strcmp(dom, "time") != 0 && strcmp(dom, "freq") != 0)) {
        fprintf(stderr, "deburst: domain= must be time or freq%s%s\n",
                dom ? ", not " : "", dom ? dom : "");
        rc = 1;
        goto done;
    }
    domain  = strcmp(dom, "time") == 0 ? DOMAIN_TIME : DOMAIN_FREQ;
    pct     = gbcli_float(&a, "pct",   70.0);
    has_thr = gbcli_has  (&a, "thresh");
    thr     = gbcli_float(&a, "thresh", 0.0);
    niter   = gbcli_int  (&a, "niter", 1);
    tol     = gbcli_float(&a, "tol",   1e-3);
    clips   = gbcli_str  (&a, "clip",  "hard");
    back    = gbcli_str  (&a, "back",  "global");
    rect    = gbcli_int  (&a, "rect",  0);
    ratio   = gbcli_float(&a, "ratio", 3.0);

    if (strcmp(clips, "hard") != 0 && strcmp(clips, "soft") != 0) {
        fprintf(stderr, "deburst: clip=%s is not hard or soft\n", clips);
        rc = 1;
        goto done;
    }
    clip = strcmp(clips, "soft") == 0 ? CLIP_SOFT : CLIP_HARD;
    if (strcmp(back, "global") != 0 && strcmp(back, "local") != 0) {
        fprintf(stderr, "deburst: back=%s is not global or local\n", back);
        rc = 1;
        goto done;
    }
    local = strcmp(back, "local") == 0;
    if (local && domain == DOMAIN_TIME) {
        rc = fail_msg("back=local is domain=freq only; the time domain "
                      "has one threshold per trace");
        goto done;
    }
    if (local && (!gbcli_has(&a, "rect") || rect < 1)) {
        rc = fail_msg("back=local needs rect=, the running median's "
                      "half-width plus one in bins, at least 1");
        goto done;
    }
    if (local && !(ratio > 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "deburst: ratio=%s must be positive\n",
                num(b1, ratio));
        rc = 1;
        goto done;
    }
    if (!local) rect = 0;

    if (!(pct > 0.0 && pct < 100.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "deburst: pct=%s must lie strictly between 0 and "
                "100\n", num(b1, pct));
        rc = 1;
        goto done;
    }
    if (has_thr && !(thr >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "deburst: thresh=%s must not be negative\n",
                num(b1, thr));
        rc = 1;
        goto done;
    }
    if (niter < 1) {
        fprintf(stderr, "deburst: niter=%d must be at least 1\n", niter);
        rc = 1;
        goto done;
    }
    if (!(tol >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "deburst: tol=%s must not be negative\n",
                num(b1, tol));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("deburst", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("deburst", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    /* a double input is held and gained in double; a float one is held
     * as float and narrowed after each pass, as it always was */
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    nin = gb_axis_get(in, 1).n;
    if (gb_ndim(in) < 1 || nin < 2) {
        rc = fail_msg("axis 1 needs at least two samples");
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof(double) : sizeof(float))) {
        rc = fail_msg("the input holds nothing to deburst");
        goto done;
    }
    /* a block of traces at a time, every trace on its own */
    ntr  = total / nin;
    nblk = CHUNK / nin;
    if (nblk > ntr) nblk = (int)ntr;
    if (nblk < 1)   nblk = 1;

    if (dbl) ddat = malloc((size_t)nblk * (size_t)nin * sizeof *ddat);
    else     data = malloc((size_t)nblk * (size_t)nin * sizeof *data);
    cx      = malloc((size_t)nin * 2 * sizeof *cx);
    env     = malloc((size_t)nin * sizeof *env);
    scratch = malloc((size_t)nin * sizeof *scratch);
    thrs    = malloc((size_t)nin * sizeof *thrs);
    if (domain == DOMAIN_TIME) cplan = make_cfft_plan((size_t)nin);
    else                       rplan = make_rfft_plan((size_t)nin);
    if ((data == NULL && ddat == NULL) || cx == NULL || env == NULL ||
        scratch == NULL || thrs == NULL || (cplan == NULL && rplan == NULL)) {
        rc = fail_msg("out of memory");
        goto done;
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("deburst", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("deburst"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("deburst", &e);
        goto done;
    }

    for (tr = 0; tr < ntr; tr += nblk) {
        const int nb = ntr - tr < nblk ? (int)(ntr - tr) : nblk;
        int       b;

        got = dbl ? gb_read_reals(in, ddat, (size_t)nb * (size_t)nin, &e)
                  : gb_read_floats(in, data, (size_t)nb * (size_t)nin, &e);
        if (got < 0) { rc = gbcli_fail("deburst", &e); goto done; }
        if (got < (ssize_t)nb * nin) {
            rc = fail_msg("the input ended early");
            goto done;
        }
        for (b = 0; b < nb; b++) {
            float  *trace = dbl ? NULL : data + (size_t)b * (size_t)nin;
            double *dtr   = dbl ? ddat + (size_t)b * (size_t)nin : NULL;
            int     st;

            if (domain == DOMAIN_TIME)
                st = deburst_time(cplan, trace, dtr, nin, has_thr, thr, pct,
                                  clip, niter, tol, cx, env, scratch);
            else
                st = deburst_freq(rplan, trace, dtr, nin, has_thr, thr, pct,
                                  clip, rect, ratio, cx, env, thrs, scratch);
            if (st != 0) {
                rc = fail_msg("the transform failed (out of memory)");
                goto done;
            }
        }
        if ((dbl ? gb_write_reals(out, ddat, (size_t)nb * (size_t)nin, &e)
                 : gb_write_floats(out, data, (size_t)nb * (size_t)nin,
                                   &e)) < 0) {
            rc = gbcli_fail("deburst", &e);
            goto done;
        }
    }

done:
    free(data);
    free(ddat);
    free(cx);
    free(env);
    free(scratch);
    free(thrs);
    if (cplan) destroy_cfft_plan(cplan);
    if (rplan) destroy_rfft_plan(rplan);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("deburst", &e);
    gbcli_free(&a);
    return rc;
}
