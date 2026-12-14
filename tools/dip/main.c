/* the dip tool: Estimate the local slope field by plane-wave destruction.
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
#include "tools.h"
#include "../pwd/plane.h"

static int fail_msg(const char *msg)
{
    fprintf(stderr, "dip: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *numstr(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* refuse a value the tool computes with when it is nan or inf: it
 * would write a nan output with exit 0, or index with it. */
static int need_finite(const char *key, double v)
{
    char b[GB_NUM_MAX];

    if (isfinite(v)) return 0;
    fprintf(stderr, "dip: %s=%s is not finite\n", key, numstr(b, v));
    return 1;
}

/* sample k of a buffer held as float (f) or as double (d), the other
 * NULL: a float widens exactly. */
static double val(const float *f, const double *d, int64_t k)
{
    return d != NULL ? d[k] : (double)f[k];
}

/* v into sample k: a float buffer takes it narrowed, as the float
 * path has always stored its slopes between passes. */
static void put(float *f, double *d, int64_t k, double v)
{
    if (d != NULL) d[k] = v;
    else           f[k] = (float)v;
}

/* one line of clipped box sums, each from sums within blocks of the
 * box's width 2r-1: the suffix of the block holding the box's first
 * sample plus the prefix of the next block, or one of the two where
 * the box is clipped at the line's end. every sum adds the samples of
 * its own box and no others, so a large sample elsewhere cancels
 * nothing of a small box, as a prefix-sum difference did (issue
 * #475). pre and suf hold n each. */
static void box_line(double *v, int64_t base, int64_t stride, int n,
                     int r, double *pre, double *suf)
{
    int64_t w = 2 * (int64_t)r - 1;
    int64_t b, k;

    for (b = 0; b < n; b += w) {
        int64_t e = b + w < n ? b + w : n;
        double  s = 0.0;

        for (k = b; k < e; k++) {
            s += v[base + k * stride];
            pre[k] = s;
        }
        s = 0.0;
        for (k = e - 1; k >= b; k--) {
            s += v[base + k * stride];
            suf[k] = s;
        }
    }
    for (k = 0; k < n; k++) {
        int64_t lo = k - r + 1 > 0 ? k - r + 1 : 0;
        int64_t hi = k + r - 1 < n - 1 ? k + r - 1 : n - 1;

        if (lo / w != hi / w) v[base + k * stride] = suf[lo] + pre[hi];
        else if (lo % w == 0) v[base + k * stride] = pre[hi];
        else                  v[base + k * stride] = suf[lo];
    }
}

/* box-smooth an n1 x w panel in place over rect1 x rect2. */
static void box2(double *v, int n1, int w, int r1, int r2, double *pre,
                 double *suf)
{
    int64_t line;

    if (r1 > 1)
        for (line = 0; line < w; line++)
            box_line(v, line * n1, 1, n1, r1, pre, suf);
    if (r2 > 1)
        for (line = 0; line < n1; line++)
            box_line(v, line, n1, w, r2, pre, suf);
}

/* one line of clipped triangle sums, weights r-|k| over lags
 * -(r-1)..r-1, the samples off the line dropped: the r boxes of r
 * samples ending at i..i+r-1, summed, by two prefix sums. */
static void tri_line(double *v, int64_t base, int64_t stride, int n,
                     int r, double *pfx, double *cum)
{
    int64_t i, m;

    pfx[0] = 0.0;
    for (i = 0; i < n; i++)
        pfx[i + 1] = pfx[i] + v[base + i * stride];
    cum[0] = 0.0;
    for (m = 0; m < (int64_t)n + r - 1; m++) {
        int64_t hi = m < n - 1 ? m : n - 1;
        int64_t lo = m - r + 1 > 0 ? m - r + 1 : 0;

        cum[m + 1] = cum[m] + (pfx[hi + 1] - pfx[lo]);
    }
    for (i = 0; i < n; i++)
        v[base + i * stride] = cum[i + r] - cum[i];
}

/* triangle-smooth an n1 x w panel in place over rect1 x rect2. */
static void tri2(double *v, int n1, int w, int r1, int r2, double *pfx,
                 double *cum)
{
    int64_t line;

    if (r1 > 1)
        for (line = 0; line < w; line++)
            tri_line(v, line * n1, 1, n1, r1, pfx, cum);
    if (r2 > 1)
        for (line = 0; line < n1; line++)
            tri_line(v, line, n1, w, r2, pfx, cum);
}

/* the weight tri_line gives a constant at i of a line of n: r^2 less
 * the lags off either end. */
static double tri_wsum(int64_t i, int64_t n, int r)
{
    int64_t a = (int64_t)r - 1 - i;
    int64_t b = i + r - n;
    double  s = (double)r * (double)r;

    if (a > 0) s -= 0.5 * (double)a * (double)(a + 1);
    if (b > 0) s -= 0.5 * (double)b * (double)(b + 1);
    return s;
}

int gb_tool_dip(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *sfld = NULL;
    double   *ddat = NULL;      /* a double input's samples */
    double   *dsfl = NULL;      /* and its slope field, kept double */
    double   *num  = NULL;
    double   *den  = NULL;
    double   *nfb  = NULL;      /* the residuals off the trace's ends, */
    double   *dfb  = NULL;      /* for a box that holds no other      */
    double   *pfx  = NULL;
    double   *cum  = NULL;
    gb_axis   ax1, ax2;
    double    p0, pmax;
    int       rect1, rect2, niter, n1, n2, w, i, j, it, dbl, fb;
    int64_t   total, nrest, rest;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("dip"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("dip", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("dip"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("dip %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("dip"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    rect1 = gbcli_int(&a, "rect1", 5);
    rect2 = gbcli_int(&a, "rect2", 1);
    niter = gbcli_int(&a, "niter", 5);
    p0    = gbcli_float(&a, "p0", 0.0);
    pmax  = gbcli_float(&a, "pmax", 2.0);
    if (rect1 < 1 || rect2 < 1) {
        rc = fail_msg("rect1= and rect2= must be positive");
        goto done;
    }
    if (niter < 1) {
        rc = fail_msg("niter= must be at least 1");
        goto done;
    }
    if (need_finite("p0", p0) || need_finite("pmax", pmax)) {
        rc = 1;
        goto done;
    }
    if (!(pmax > 0.0)) {
        rc = fail_msg("pmax= must be positive");
        goto done;
    }
    if (!(fabs(p0) <= pmax)) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "dip: p0=%s starts outside |p| <= pmax=%s\n",
                numstr(b1, p0), numstr(b2, pmax));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("dip", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("dip", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    if (gb_ndim(in) < 2) {
        rc = fail_msg("the input has no axis 2 to estimate across");
        goto done;
    }

    ax1 = gb_axis_get(in, 1);
    ax2 = gb_axis_get(in, 2);
    n1  = ax1.n;
    n2  = ax2.n;
    if (n1 < 3) {
        rc = fail_msg("axis 1 needs at least three samples for the "
                      "three-point shift");
        goto done;
    }
    if (n2 < 2) {
        rc = fail_msg("axis 2 needs at least two traces to predict "
                      "between");
        goto done;
    }
    /* a slope past n1-1 samples per trace steps past the whole trace
     * and reads nothing of it (issue #478): p0= there is refused, and
     * the estimate is never clipped beyond it, whatever pmax= says. */
    if (!(fabs(p0) <= (double)(n1 - 1))) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "dip: p0=%s steps past the whole trace; |p0| must "
                "be at most n1-1 = %d samples per trace\n",
                numstr(b1, p0), n1 - 1);
        rc = 1;
        goto done;
    }
    if (pmax > (double)(n1 - 1)) pmax = (double)(n1 - 1);
    if ((int64_t)2 * rect1 - 1 > n1 || (int64_t)2 * rect2 - 1 > n2) {
        fprintf(stderr, "dip: rect1=%d rect2=%d puts a %lld by %lld box "
                "on a panel of %d by %d\n", rect1, rect2,
                (long long)2 * rect1 - 1, (long long)2 * rect2 - 1, n1, n2);
        rc = 1;
        goto done;
    }
    w = n2 - 1;

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(double)) {
        rc = fail_msg("the input holds nothing to estimate from");
        goto done;
    }
    nrest = total / ((int64_t)n1 * n2);
    if (dbl) {
        ddat = malloc((size_t)total * sizeof *ddat);
        dsfl = malloc((size_t)total * sizeof *dsfl);
    } else {
        data = malloc((size_t)total * sizeof *data);
        sfld = malloc((size_t)total * sizeof *sfld);
    }
    num   = malloc((size_t)n1 * (size_t)w * sizeof *num);
    den   = malloc((size_t)n1 * (size_t)w * sizeof *den);
    /* a box of rect1 >= floor(pmax + 1/2) + 2 always holds a residual
     * whose taps are on the trace; a smaller one at a trace's end may
     * hold none, and steps on the ones off it instead */
    fb    = (double)rect1 < floor(pmax + 0.5) + 2.0;
    if (fb) {
        nfb = malloc((size_t)n1 * (size_t)w * sizeof *nfb);
        dfb = malloc((size_t)n1 * (size_t)w * sizeof *dfb);
        if (nfb == NULL || dfb == NULL) {
            rc = fail_msg("out of memory");
            goto done;
        }
    }
    pfx   = malloc(((size_t)(n1 > n2 ? n1 : n2) + 1) * sizeof *pfx);
    cum   = malloc(((size_t)(n1 > n2 ? n1 : n2) + 1) * 2 * sizeof *cum);
    if ((dbl ? ddat == NULL || dsfl == NULL : data == NULL || sfld == NULL) ||
        num == NULL || den == NULL || pfx == NULL || cum == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("dip", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }
    {
        int64_t k, bad = 0, first = -1;

        for (k = 0; k < total; k++)
            if (!isfinite(val(data, ddat, k)) && bad++ == 0) first = k;
        if (bad == 1)
            fprintf(stderr, "dip: 1 input sample is not finite, at sample "
                    "%lld of trace %lld; the residuals that read it are "
                    "left out of the update\n", (long long)(first % n1),
                    (long long)(first / n1));
        else if (bad > 1)
            fprintf(stderr, "dip: %lld input samples are not finite, the "
                    "first at sample %lld of trace %lld; the residuals "
                    "that read them are left out of the update\n",
                    (long long)bad, (long long)(first % n1),
                    (long long)(first / n1));
    }

    for (rest = 0; rest < nrest; rest++) {
        /* the panel and its slopes, float or double as the input */
        const float  *pf = dbl ? NULL : data + rest * n1 * n2;
        const double *pd = dbl ? ddat + rest * n1 * n2 : NULL;
        float        *sf = dbl ? NULL : sfld + rest * n1 * n2;
        double       *sd = dbl ? dsfl + rest * n1 * n2 : NULL;

        for (j = 0; j < n2; j++)
            for (i = 0; i < n1; i++)
                put(sf, sd, j * n1 + i, p0);

        for (it = 0; it < niter; it++) {
            /* the residual and its slope derivative per sample, by the
             * destructor of ../pwd/plane.h (issue #474): the update is
             * the smoothed gauss-newton step. */
            for (j = 0; j < w; j++) {
                int64_t left  = (int64_t)j * n1;
                int64_t right = left + n1;

                for (i = 0; i < n1; i++) {
                    int64_t k  = (int64_t)j * n1 + i;
                    double  sv = val(sf, sd, k);
                    double  g;
                    double  r  = pw_resid(pf, pd, left, right, n1, i, sv,
                                          &g);
                    double  nm = -r * g;
                    double  dn = g * g;
                    int     ok = isfinite(nm) && isfinite(dn);
                    int     on = pw_taps_on(n1, i, sv);

                    /* a residual that reads a sample that is not
                     * finite is left out of the boxes that hold it
                     * (issue #475): they step on their other samples,
                     * and no other box sees it. so is one whose taps
                     * fall off the trace, whose noise grows with the
                     * slope on the end quadratics and drew the
                     * estimate at the first and last samples (issue
                     * #474, the review), unless its box holds no
                     * other: then the box steps on those. */
                    num[k] = ok && on ? nm : 0.0;
                    den[k] = ok && on ? dn : 0.0;
                    if (fb) {
                        nfb[k] = ok && !on ? nm : 0.0;
                        dfb[k] = ok && !on ? dn : 0.0;
                    }
                }
            }
            box2(num, n1, w, rect1, rect2, pfx, cum);
            box2(den, n1, w, rect1, rect2, pfx, cum);
            if (fb) {
                box2(nfb, n1, w, rect1, rect2, pfx, cum);
                box2(dfb, n1, w, rect1, rect2, pfx, cum);
            }
            for (j = 0; j < w; j++) {
                for (i = 0; i < n1; i++) {
                    double d  = den[j * n1 + i];
                    double nm = num[j * n1 + i];
                    double ds, s;

                    if (fb && !(d > 0.0)) {
                        d  = dfb[j * n1 + i];
                        nm = nfb[j * n1 + i];
                    }
                    ds = d > 0.0 && isfinite(d) && isfinite(nm) ? nm / d
                                                                : 0.0;

                    if (ds >  1.0) ds =  1.0;
                    if (ds < -1.0) ds = -1.0;
                    s = val(sf, sd, j * n1 + i) + ds;
                    if (s >  pmax) s =  pmax;
                    if (s < -pmax) s = -pmax;
                    num[j * n1 + i] = s;
                }
            }
            /* the slope field itself, averaged over a triangle of the
             * same half-widths: no wavelength of its error is answered
             * with the opposite sign, so the passes converge. */
            tri2(num, n1, w, rect1, rect2, pfx, cum);
            for (j = 0; j < w; j++)
                for (i = 0; i < n1; i++)
                    put(sf, sd, j * n1 + i, num[j * n1 + i] /
                        (tri_wsum(i, n1, rect1) * tri_wsum(j, w, rect2)));
        }
        /* the last trace has no residual of its own. */
        for (i = 0; i < n1; i++)
            put(sf, sd, (n2 - 1) * n1 + i, val(sf, sd, (n2 - 2) * n1 + i));
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("dip", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("dip"), &a, 1, &e) != 0) {
        rc = gbcli_fail("dip", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("dip", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, dsfl, (size_t)total, &e)
             : gb_write_floats(out, sfld, (size_t)total, &e)) < 0) {
        rc = gbcli_fail("dip", &e);
        goto done;
    }

done:
    free(data);
    free(sfld);
    free(ddat);
    free(dsfl);
    free(num);
    free(den);
    free(nfb);
    free(dfb);
    free(pfx);
    free(cum);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("dip", &e);
    gbcli_free(&a);
    return rc;
}
