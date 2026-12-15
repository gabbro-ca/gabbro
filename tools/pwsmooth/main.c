/* the pwsmooth tool: Triangle smoothing along the local dip.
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
#include <limits.h>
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
    fprintf(stderr, "pwsmooth: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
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
    fprintf(stderr, "pwsmooth: %s=%s is not finite\n", key, num(b, v));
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

/* refuse a slope that steps past the whole trace, |p| > n1-1: no
 * read of the neighbour stays on it, and the weights grow as its
 * square until the output overflows (issue #478). */
static int need_readable(const char *key, double v, int n1)
{
    char b[GB_NUM_MAX];

    if (fabs(v) <= (double)(n1 - 1)) return 0;
    fprintf(stderr, "pwsmooth: %s=%s steps past the whole trace; |%s| must "
            "be at most n1-1 = %d samples per trace\n", key, num(b, v),
            key, n1 - 1);
    return 1;
}

/* the same bound on every sample of a dip= field, and a slope that
 * is not finite: the first offender is named by sample and trace. */
static int need_readable_field(const float *f, const double *d,
                               int64_t total, int n1)
{
    char    b[GB_NUM_MAX];
    int64_t k;

    for (k = 0; k < total; k++) {
        double v = d != NULL ? d[k] : (double)f[k];

        if (fabs(v) <= (double)(n1 - 1)) continue;
        if (isfinite(v))
            fprintf(stderr, "pwsmooth: dip= holds %s at sample %lld of trace "
                    "%lld, past the whole trace; |p| must be at most "
                    "n1-1 = %d samples per trace\n", num(b, v),
                    (long long)(k % n1), (long long)(k / n1), n1 - 1);
        else
            fprintf(stderr, "pwsmooth: dip= holds %s at sample %lld of trace "
                    "%lld; a slope must be finite\n", num(b, v),
                    (long long)(k % n1), (long long)(k / n1));
        return 1;
    }
    return 0;
}

/* whether two files have the same axes, n, d and o alike on every
 * one: an axis past a file's last is read as n=1 d=1 o=0, so a
 * trailing axis of one sample written out matches its absence. */
static int same_axes(const gb_file *a, const gb_file *b)
{
    int na = gb_ndim(a);
    int nb = gb_ndim(b);
    int i;

    for (i = 1; i <= (na > nb ? na : nb); i++) {
        gb_axis x = gb_axis_get(a, i);
        gb_axis y = gb_axis_get(b, i);

        if (i > na) { x.n = 1; x.d = 1.0; x.o = 0.0; }
        if (i > nb) { y.n = 1; y.d = 1.0; y.o = 0.0; }
        if (x.n != y.n || x.d != y.d || x.o != y.o) return 0;
    }
    return 1;
}

/* sample k of a buffer held as float (f) or as double (d), the other
 * NULL: a float widens exactly. */
static double val(const float *f, const double *d, int64_t k)
{
    return d != NULL ? d[k] : (double)f[k];
}

/* whether the three samples about the walked position q of the trace
 * at sample at (float xf or double xd, the other NULL) hold one that is
 * not finite: an output whose walk reads one is written nan, so a bad
 * sample stays where it is (issue #474, the review), where the move
 * itself reads it as 0. */
static int reads_bad(const float *xf, const double *xd, int64_t at, int n1,
                     double q)
{
    int c = sat_int(floor(q + 0.5));
    int k;

    for (k = c - 1; k <= c + 1; k++)
        if (k >= 0 && k < n1 && !isfinite(val(xf, xd, at + k))) return 1;
    return 0;
}

/* the slope at grid sample k of a field held as float (sf) or double
 * (sd), or pconst when there is no field. */
static double slope_of(const float *sf, const double *sd, double pconst,
                       int64_t k)
{
    return sf == NULL && sd == NULL ? pconst : val(sf, sd, k);
}

/* whether the walked position q lies on the trace, between its first
 * and last samples: a read past either end would extrapolate the
 * stencil, so it is dropped and the weights renormalize, as at the
 * panel's sides (issue #476). nan is off it. */
static int on_trace(double q, int n1)
{
    return q >= 0.0 && q <= (double)(n1 - 1);
}

/* the slope of trace j at fractional position q, linearly
 * interpolated in time and clamped to the axis; the field is float
 * (sf) or double (sd), and neither is pconst. */
static double slope_at(const float *sf, const double *sd, double pconst,
                       int n1, int64_t at, double q)
{
    int    k;
    double f;

    if (sf == NULL && sd == NULL) return pconst;
    if (!(q >= 0.0))          q = 0.0;
    if (q > (double)(n1 - 1)) q = (double)(n1 - 1);
    k = sat_int(q);
    if (k > n1 - 2) k = n1 - 2;
    f = q - (double)k;
    return (1.0 - f) * val(sf, sd, at + k)
         + f         * val(sf, sd, at + k + 1);
}

/* the move of pw_move for one slope s at every sample, as a constant
 * p= gives: the rows of the tridiagonal system and their elimination
 * depend on the slope alone, so they are computed once (pw_plan) and
 * each trace then pays only its right-hand side and the two sweeps
 * (pw_apply). the operations are pw_move's, in its order, so the
 * moved trace is the same to the bit (issue #489). cf takes 3 n1 + 5:
 * the lower row, the eliminated upper row and the pivots of the
 * forward sweep, then the whole and the fractional part of s and the
 * weights b_k of its fraction. */
static void pw_plan(double s, int n1, double *cf)
{
    double *lo  = cf;
    double *up  = cf + n1;
    double *piv = cf + 2 * n1;
    double  nf  = floor(s + 0.5);
    double  f   = s - nf;
    double  b[3];
    int     i;

    pw_coef(f, b, NULL);
    for (i = 0; i < n1; i++) {
        int edge = i == 0 || i == n1 - 1;

        lo[i]  = edge ? 0.0 : b[0];
        piv[i] = edge ? 1.0 : b[1];
        up[i]  = edge ? 0.0 : b[2];
    }
    up[0] /= piv[0];
    for (i = 1; i < n1; i++) {
        double p = piv[i] - lo[i] * up[i - 1];

        up[i] /= p;
        piv[i] = p;
    }
    cf[3 * n1]     = nf;
    cf[3 * n1 + 1] = f;
    cf[3 * n1 + 2] = b[0];
    cf[3 * n1 + 3] = b[1];
    cf[3 * n1 + 4] = b[2];
}

/* pw_tap of a double trace x, in its arithmetic: gcc reads the float
 * branch of pw_tap(NULL, x, ...) inlined as an access through NULL */
static double tap_d(const double *x, int n1, int64_t m)
{
    double u, a, b, c;

    if (m >= 0 && m < n1) return x[m];
    if (m < 0) {
        u = (double)m;
        a = x[0];
        b = x[1];
        c = x[2];
    } else {
        u = (double)((int64_t)n1 - 1 - m);
        a = x[n1 - 1];
        b = x[n1 - 2];
        c = x[n1 - 3];
    }
    return 0.5 * (u - 1.0) * (u - 2.0) * a - u * (u - 2.0) * b
         + 0.5 * u * (u - 1.0) * c;
}

/* pw_apply on nx (1 to PW_BATCH) traces at once, x[k] moved into
 * y[k], each with pw_move's operations in its order: the sweeps of a
 * trace are a chain of dependent divisions, and the chains of several
 * traces run side by side. rh is work of nx n1. */
#define PW_BATCH 4

static void pw_apply(const double *cf, const double *const *x,
                     double *const *y, int nx, int n1, double *rh)
{
    const double *lo  = cf;
    const double *up  = cf + n1;
    const double *piv = cf + 2 * n1;
    double        nf  = cf[3 * n1];
    double        f   = cf[3 * n1 + 1];
    double        b[3], pr[PW_BATCH];
    int           i, k;

    b[0] = cf[3 * n1 + 2];
    b[1] = cf[3 * n1 + 3];
    b[2] = cf[3 * n1 + 4];
    for (k = 0; k < nx; k++) {
        double *r = rh + (size_t)k * (size_t)n1;

        for (i = 0; i < n1; i++) {
            int64_t c  = (int64_t)i - (int64_t)nf;
            double  xm = tap_d(x[k], n1, c - 1);
            double  x0 = tap_d(x[k], n1, c);
            double  xp = tap_d(x[k], n1, c + 1);

            if (i == 0 || i == n1 - 1) {
                r[i] = 0.5 * f * (f + 1.0) * xm + (1.0 - f) * (1.0 + f) * x0
                     + 0.5 * f * (f - 1.0) * xp;
                continue;
            }
            r[i] = b[0] * xp + b[1] * x0 + b[2] * xm;
        }
        r[0] /= piv[0];
    }
    /* the last value of each chain is carried in pr, not read back */
    for (k = 0; k < nx; k++) pr[k] = rh[(size_t)k * (size_t)n1];
    for (i = 1; i < n1; i++)
        for (k = 0; k < PW_BATCH; k++) {
            double *r = rh + (size_t)k * (size_t)n1;

            if (k >= nx) break;
            pr[k] = r[i] = (r[i] - lo[i] * pr[k]) / piv[i];
        }
    for (k = 0; k < nx; k++) pr[k] = y[k][n1 - 1] = pr[k];
    for (i = n1 - 2; i >= 0; i--)
        for (k = 0; k < PW_BATCH; k++) {
            if (k >= nx) break;
            pr[k] = y[k][i] = rh[(size_t)k * (size_t)n1 + (size_t)i]
                            - up[i] * pr[k];
        }
}

int gb_tool_pwsmooth(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *df   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *dip  = NULL;
    float    *res  = NULL;
    double   *ddat = NULL;      /* the double path: a double input or */
    double   *ddip = NULL;      /* dip file promotes all three        */
    double   *dres = NULL;
    double   *q    = NULL;      /* per panel: the walked positions, */
    double   *acc  = NULL;      /* the weighted sums and weights,   */
    double   *wsum = NULL;
    double   *mv   = NULL;      /* and the traces moved so far      */
    double   *wk   = NULL;      /* per trace: slopes and the solve  */
    double   *cf   = NULL;      /* a constant p='s two moves, planned */
    double   *tb   = NULL;      /* and a batch of its moved traces    */
    gb_axis   ax1, ax2;
    double    pconst;
    int       have_p, have_dip, rect, n1, n2, i, m, side, dbl, nb;
    int64_t   total, nrest, rest, np, k, nbad = 0, first = -1;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("pwsmooth"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("pwsmooth", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("pwsmooth"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("pwsmooth %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("pwsmooth"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    have_p   = gbcli_has(&a, "p");
    have_dip = gbcli_has(&a, "dip");
    if (have_p && have_dip) {
        rc = fail_msg("p= and dip= say the slope twice; use one");
        goto done;
    }
    if (!have_p && !have_dip) {
        rc = fail_msg("no p= or dip= names the slope");
        goto done;
    }
    pconst = gbcli_float(&a, "p", 0.0);
    rect   = gbcli_int(&a, "rect", 3);
    if (have_p && need_finite("p", pconst)) {
        rc = 1;
        goto done;
    }
    if (rect < 2) {
        fprintf(stderr, "pwsmooth: rect=%d reaches no neighbour and "
                "changes nothing\n", rect);
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("pwsmooth", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("pwsmooth", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    if (gb_ndim(in) < 2) {
        rc = fail_msg("the input has no axis 2 to smooth across");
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
        rc = fail_msg("axis 2 needs at least two traces to smooth "
                      "between");
        goto done;
    }
    if (have_p && need_readable("p", pconst, n1)) {
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(double)) {
        rc = fail_msg("the input holds nothing to smooth");
        goto done;
    }
    nrest = total / ((int64_t)n1 * n2);

    /* a double dip file promotes a float input: the sums are double
     * either way, and the output keeps the dip's precision */
    if (have_dip) {
        df = gb_open_read(gbcli_str(&a, "dip", NULL), &e);
        if (df == NULL) { rc = gbcli_fail("pwsmooth", &e); goto done; }
        if (gb_real_kind(df) == GB_REAL_NONE) {
            rc = gb_refuse_type("pwsmooth", df, NULL,
                                "the dip file must be float or double");
            goto done;
        }
        if (gb_real_kind(df) == GB_REAL_DOUBLE) dbl = 1;
    }
    if (dbl) {
        ddat = malloc((size_t)total * sizeof *ddat);
        dres = malloc((size_t)total * sizeof *dres);
    } else {
        data = malloc((size_t)total * sizeof *data);
        res  = malloc((size_t)total * sizeof *res);
    }
    np    = (int64_t)n1 * n2;
    q     = malloc((size_t)np * sizeof *q);
    acc   = malloc((size_t)np * sizeof *acc);
    wsum  = malloc((size_t)np * sizeof *wsum);
    mv    = malloc((size_t)np * sizeof *mv);
    wk    = malloc((size_t)n1 * 5 * sizeof *wk);
    if (have_p) {
        cf = malloc(((size_t)n1 * 3 + 5) * 2 * sizeof *cf);
        tb = malloc((size_t)n1 * 2 * PW_BATCH * sizeof *tb);
    }
    if ((dbl ? ddat == NULL || dres == NULL : data == NULL || res == NULL) ||
        q == NULL || acc == NULL || wsum == NULL || mv == NULL ||
        wk == NULL || (have_p && (cf == NULL || tb == NULL))) {
        rc = fail_msg("out of memory");
        goto done;
    }
    /* a constant p= moves every trace by one slope a side, -p walking
     * right and p left: its rows are planned once for the run */
    if (have_p) {
        pw_plan(-pconst, n1, cf);
        pw_plan(pconst, n1, cf + (size_t)n1 * 3 + 5);
    }

    if (have_dip) {
        if (gb_size(df) != total || !same_axes(in, df)) {
            rc = fail_msg("dip= must have the input's exact shape "
                          "and axes");
            goto done;
        }
        if (dbl) ddip = malloc((size_t)total * sizeof *ddip);
        else     dip  = malloc((size_t)total * sizeof *dip);
        if (dip == NULL && ddip == NULL) {
            rc = fail_msg("out of memory");
            goto done;
        }
        got = dbl ? gb_read_reals(df, ddip, (size_t)total, &e)
                  : gb_read_floats(df, dip, (size_t)total, &e);
        if (got < (ssize_t)total) {
            rc = got < 0 ? gbcli_fail("pwsmooth", &e)
                         : fail_msg("the dip file ended early");
            goto done;
        }
        if (need_readable_field(dip, ddip, total, n1)) {
            rc = 1;
            goto done;
        }
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("pwsmooth", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }
    for (k = 0; k < total; k++)
        if (!isfinite(val(data, ddat, k)) && nbad++ == 0) first = k;
    if (nbad == 1)
        fprintf(stderr, "pwsmooth: 1 input sample is not finite, at sample "
                "%lld of trace %lld; the moves read it as 0, and it and "
                "every output whose walk reads it are written nan\n",
                (long long)(first % n1), (long long)(first / n1));
    else if (nbad > 1)
        fprintf(stderr, "pwsmooth: %lld input samples are not finite, the "
                "first at sample %lld of trace %lld; the moves read them "
                "as 0, and they and every output whose walk reads one are "
                "written nan\n", (long long)nbad, (long long)(first % n1),
                (long long)(first / n1));

    for (rest = 0; rest < nrest; rest++) {
        /* the panel, its slopes and the output are each float or
         * double, the other NULL; the slopes NULL both for p= */
        int64_t       pan = rest * n1 * n2;
        const float  *pf  = data != NULL ? data + pan : NULL;
        const double *pd  = ddat != NULL ? ddat + pan : NULL;
        const float  *sf  = dip  != NULL ? dip  + pan : NULL;
        const double *sd  = ddip != NULL ? ddip + pan : NULL;

        double        w0  = (double)rect / ((double)rect * (double)rect);
        double       *sig = wk;

        for (k = 0; k < np; k++) {
            acc[k]  = w0 * val(pf, pd, k);
            wsum[k] = w0;
        }

        /* side 0 walks right, side 1 left. after step m, mv holds at
         * trace j the trace j+m (j-m) moved to j by the explicit shift
         * of ../pwd/plane.h, one trace a step, each with the slope of
         * the pair it crosses (issue #474), and q the position the walk
         * from each sample of j has reached: a step right adds the
         * slope of the trace it leaves, a step left subtracts that of
         * the trace it lands on, the pairing pwd destroys, and a read
         * the walk takes past the first or last sample is dropped
         * (issue #476). in place: trace j takes its next step from
         * trace j+1 (j-1) before that one takes its own. */
        for (side = 0; side < 2; side++) {
            for (k = 0; k < np; k++) {
                double v = val(pf, pd, k);

                mv[k] = isfinite(v) ? v : 0.0;
                q[k]  = (double)(k % n1);
            }
            for (m = 1; m < rect && m < n2; m++) {
                double wm = (double)(rect - m)
                          / ((double)rect * (double)rect);
                int    t;

                /* a constant p= moves PW_BATCH traces at once into tb,
                 * each from a trace the batch has not yet written, and
                 * a dip= one at a time in place */
                for (t = 0; t < n2 - m; t += nb) {
                    const double *xs[PW_BATCH];
                    double       *ys[PW_BATCH];
                    int64_t       ats[PW_BATCH];
                    int           u;

                    nb = cf != NULL && n2 - m - t > PW_BATCH ? PW_BATCH
                       : cf != NULL ? n2 - m - t : 1;
                    for (u = 0; u < nb; u++) {
                        int     j    = side == 0 ? t + u : n2 - 1 - t - u;
                        int     from = side == 0 ? j + 1 : j - 1;
                        int     pair = side == 0 ? j : j - 1;
                        int64_t at   = (int64_t)j * n1;
                        int64_t walk = side == 0 ? (int64_t)(j + m - 1) * n1
                                                 : (int64_t)(j - m) * n1;

                        for (i = 0; i < n1; i++) {
                            double sp = slope_of(sf, sd, pconst,
                                                 (int64_t)pair * n1 + i);
                            double st = slope_at(sf, sd, pconst, n1, walk,
                                                 q[at + i]);

                            q[at + i] += side == 0 ? st : -st;
                            sig[i]     = side == 0 ? -sp : sp;
                        }
                        ats[u] = at;
                        xs[u]  = mv + (int64_t)from * n1;
                        ys[u]  = tb + (size_t)u * (size_t)n1;
                    }
                    if (cf != NULL) {
                        pw_apply(cf + (size_t)side * ((size_t)n1 * 3 + 5),
                                 xs, ys, nb, n1, tb + (size_t)PW_BATCH * (size_t)n1);
                        for (u = 0; u < nb; u++)
                            memcpy(mv + ats[u], ys[u], (size_t)n1 * sizeof *mv);
                    } else {
                        /* trace from is j + 1 (j - 1), next to at */
                        pw_move(mv + ats[0] + (side == 0 ? n1 : -n1), sig,
                                mv + ats[0], n1, wk + n1, wk + 2 * n1,
                                wk + 3 * n1, wk + 4 * n1);
                    }
                    for (u = 0; u < nb; u++) {
                        int     j  = side == 0 ? t + u : n2 - 1 - t - u;
                        int64_t at = ats[u];

                        for (i = 0; i < n1; i++) {
                            if (!on_trace(q[at + i], n1)) continue;
                            if (nbad > 0 &&
                                reads_bad(pf, pd, (int64_t)(side == 0 ? j + m
                                                            : j - m) * n1,
                                          n1, q[at + i]))
                                acc[at + i] = NAN;
                            acc[at + i]  += wm * mv[at + i];
                            wsum[at + i] += wm;
                        }
                    }
                }
            }
        }

        for (k = 0; k < np; k++) {
            if (dres != NULL) dres[pan + k] = acc[k] / wsum[k];
            else              res[pan + k]  = (float)(acc[k] / wsum[k]);
        }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("pwsmooth", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("pwsmooth"), &a, 1, &e) != 0) {
        rc = gbcli_fail("pwsmooth", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("pwsmooth", &e);
        goto done;
    }
    if (dbl && gb_format_set(out, GB_NATIVE_DOUBLE, &e) != 0) {
        rc = gbcli_fail("pwsmooth", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, dres, (size_t)total, &e)
             : gb_write_floats(out, res, (size_t)total, &e)) < 0) {
        rc = gbcli_fail("pwsmooth", &e);
        goto done;
    }

done:
    free(data);
    free(dip);
    free(res);
    free(ddat);
    free(ddip);
    free(dres);
    free(q);
    free(acc);
    free(wsum);
    free(mv);
    free(wk);
    free(cf);
    free(tb);
    gb_close(in, &e);
    gb_close(df, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("pwsmooth", &e);
    gbcli_free(&a);
    return rc;
}
