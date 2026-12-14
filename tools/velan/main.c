/* the velan tool: Semblance velocity analysis of a CMP gather.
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

static int fail_msg(const char *msg)
{
    fprintf(stderr, "velan: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* refuse a value the tool would index with when it is nan or inf:
 * every range test is false for nan, and (int) of either is
 * undefined. */
static int need_finite(const char *key, double v)
{
    char b[GB_NUM_MAX];

    if (isfinite(v)) return 0;
    fprintf(stderr, "velan: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

/* sample k of a buffer held as float (fv) or as double (dv, the other
 * NULL), read as a double. */
static double get(const float *fv, const double *dv, int64_t k)
{
    return dv != NULL ? dv[k] : (double)fv[k];
}

/* and written: a float buffer takes the value narrowed by a cast, the
 * narrowing the tool has always written. */
static void put(float *fv, double *dv, int64_t k, double x)
{
    if (dv != NULL) dv[k] = x;
    else            fv[k] = (float)x;
}

/* running sums of stk^2 (hx, tx) and of nrg (hy, ty) inside blocks of
 * w samples: h* forward from each block's start, t* back from its end,
 * the axis end closing the last block. */
static void block_sums(const double *stk, const double *nrg, int n1,
                       int64_t w, double *hx, double *hy, double *tx,
                       double *ty)
{
    int64_t b, e, i;

    for (b = 0; b < n1; b = e) {
        e     = b + w < n1 ? b + w : n1;
        hx[b] = stk[b] * stk[b];
        hy[b] = nrg[b];
        for (i = b + 1; i < e; i++) {
            hx[i] = hx[i - 1] + stk[i] * stk[i];
            hy[i] = hy[i - 1] + nrg[i];
        }
        tx[e - 1] = stk[e - 1] * stk[e - 1];
        ty[e - 1] = nrg[e - 1];
        for (i = e - 2; i >= b; i--) {
            tx[i] = tx[i + 1] + stk[i] * stk[i];
            ty[i] = ty[i + 1] + nrg[i];
        }
    }
}

/* the sum over [lo, hi], at most w samples, from those samples' terms
 * alone: the tail of one block and the head of the next, or inside
 * one block a head from its start or a tail to the axis end. */
static double win_sum(const double *h, const double *t, int64_t lo,
                      int64_t hi, int64_t w)
{
    if (lo / w != hi / w) return t[lo] + h[hi];
    return lo % w == 0 ? h[hi] : t[lo];
}

int gb_tool_velan(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *res  = NULL;
    double   *ddat = NULL;      /* a double gather's samples */
    double   *dres = NULL;      /* its panel */
    double   *stk  = NULL;
    double   *nrg  = NULL;
    double   *pfx  = NULL;
    double   *pfy  = NULL;
    double   *tlx  = NULL;      /* a double gather's block tails */
    double   *tly  = NULL;
    double   *xoff = NULL;      /* the offsets of x=, when given */
    const char *xpath, *xu;
    char      xunit[64];
    gb_axis   ax1, ax2, vax;
    char      unit_buf[128];
    double    v0, dv;
    int       nv, rect, n1, n2, i, j, k, dbl;
    int64_t   total, nrest, rest, w;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("velan"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("velan", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("velan"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("velan %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("velan"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (!gbcli_has(&a, "v0") || !gbcli_has(&a, "dv") ||
        !gbcli_has(&a, "nv")) {
        rc = fail_msg("v0=, dv=, and nv= lay out the velocity axis; "
                      "all three are needed");
        goto done;
    }
    v0   = gbcli_float(&a, "v0", 0.0);
    dv   = gbcli_float(&a, "dv", 0.0);
    nv   = gbcli_int(&a, "nv", 0);
    rect = gbcli_int(&a, "rect", 5);
    xpath = gbcli_str(&a, "x", NULL);
    if (need_finite("v0", v0) || need_finite("dv", dv)) {
        rc = 1;
        goto done;
    }
    if (!(v0 > 0.0) || !(dv > 0.0) || nv < 1) {
        rc = fail_msg("v0= and dv= must be positive and nv= at least 1");
        goto done;
    }
    if (rect < 1) {
        fprintf(stderr, "velan: rect=%d must be positive\n", rect);
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("velan", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("velan", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    if (gb_ndim(in) < 2) {
        rc = fail_msg("the input has no axis 2 to carry offsets");
        goto done;
    }

    ax1 = gb_axis_get(in, 1);
    ax2 = gb_axis_get(in, 2);
    n1  = ax1.n;
    n2  = ax2.n;
    if (n1 < 2) {
        rc = fail_msg("axis 1 needs at least two samples to "
                      "interpolate between");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1); "
                      "put d1= first");
        goto done;
    }
    if (need_finite("d1", ax1.d) || need_finite("o1", ax1.o) ||
        (xpath == NULL &&
         (need_finite("d2", ax2.d) || need_finite("o2", ax2.o)))) {
        rc = 1;
        goto done;
    }
    if (!(ax1.o >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "velan: the time axis starts at o1=%s; moveout "
                "wants zero-offset time, at or after zero\n", num(b1, ax1.o));
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof *ddat : sizeof *data)) {
        rc = fail_msg("the input holds nothing to scan");
        goto done;
    }
    nrest = total / ((int64_t)n1 * n2);
    /* x= gives one offset per trace in place of o2 and d2 (issue
     * #285), and its unit1 names the velocity unit in place of unit2;
     * without it the offsets are o2 + j d2, as they were */
    xu = ax2.unit;
    if (xpath != NULL) {
        xoff = malloc((size_t)n2 * sizeof *xoff);
        if (xoff == NULL) {
            rc = fail_msg("out of memory");
            goto done;
        }
        if (gbcli_read_offsets("velan", xpath, n2, xoff, xunit,
                               sizeof xunit) != 0) {
            rc = 1;
            goto done;
        }
        xu = xunit;
    }
    if (dbl) {
        ddat = malloc((size_t)total * sizeof *ddat);
        dres = malloc((size_t)nrest * (size_t)n1 * (size_t)nv * sizeof *dres);
        tlx  = malloc((size_t)n1 * sizeof *tlx);
        tly  = malloc((size_t)n1 * sizeof *tly);
    } else {
        data = malloc((size_t)total * sizeof *data);
        res  = malloc((size_t)nrest * (size_t)n1 * (size_t)nv * sizeof *res);
    }
    stk   = malloc((size_t)n1 * sizeof *stk);
    nrg   = malloc((size_t)n1 * sizeof *nrg);
    pfx   = malloc(((size_t)n1 + 1) * sizeof *pfx);
    pfy   = malloc(((size_t)n1 + 1) * sizeof *pfy);
    if ((dbl ? ddat == NULL || dres == NULL || tlx == NULL || tly == NULL
             : data == NULL || res == NULL) ||
        stk == NULL || nrg == NULL || pfx == NULL || pfy == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("velan", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }
    if (xpath == NULL) gbcli_warn_trace_axis(in, "velan");

    w = 2 * (int64_t)rect - 1;
    for (rest = 0; rest < nrest; rest++) {
        for (k = 0; k < nv; k++) {
            double v = v0 + (double)k * dv;

            /* moveout-correct at this trial velocity, accumulating
             * the stack and the energy per time sample. */
            for (i = 0; i < n1; i++) {
                stk[i] = 0.0;
                nrg[i] = 0.0;
            }
            for (j = 0; j < n2; j++) {
                const int64_t at = (rest * n2 + j) * n1;
                double        x  = xoff != NULL ? xoff[j]
                                                : ax2.o + (double)j * ax2.d;

                for (i = 0; i < n1; i++) {
                    double t0 = ax1.o + (double)i * ax1.d;
                    double xv = x / v;
                    double t  = sqrt(t0 * t0 + xv * xv);
                    double p  = (t - ax1.o) / ax1.d;
                    double f, s;
                    int    m;

                    if (p > (double)(n1 - 1)) continue;
                    if (p < 0.0) p = 0.0;
                    m = (int)p;
                    if (m > n1 - 2) m = n1 - 2;
                    f = p - (double)m;
                    s = (1.0 - f) * get(data, ddat, at + m)
                      + f         * get(data, ddat, at + m + 1);
                    stk[i] += s;
                    nrg[i] += s * s;
                }
            }

            /* windowed semblance, the window clipped at the ends of
             * the axis. A float gather's window sums are differences
             * of prefix sums, as they always were. A double gather's
             * add the window's own terms only, through running sums
             * inside blocks of the window's length, so a quiet window
             * after a loud one keeps double accuracy. */
            if (dbl) {
                block_sums(stk, nrg, n1, w, pfx, pfy, tlx, tly);
            } else {
                pfx[0] = pfy[0] = 0.0;
                for (i = 0; i < n1; i++) {
                    pfx[i + 1] = pfx[i] + stk[i] * stk[i];
                    pfy[i + 1] = pfy[i] + nrg[i];
                }
            }
            for (i = 0; i < n1; i++) {
                int64_t lo  = (int64_t)i - rect + 1;
                int64_t hi  = (int64_t)i + rect - 1;
                double  ssq, nrg_w;

                if (lo < 0)      lo = 0;
                if (hi > n1 - 1) hi = n1 - 1;
                if (dbl) {
                    ssq   = win_sum(pfx, tlx, lo, hi, w);
                    nrg_w = (double)n2 * win_sum(pfy, tly, lo, hi, w);
                } else {
                    ssq   = pfx[hi + 1] - pfx[lo];
                    nrg_w = (double)n2 * (pfy[hi + 1] - pfy[lo]);
                }
                put(res, dres, (rest * nv + k) * n1 + i,
                    nrg_w > 0.0 ? ssq / nrg_w : 0.0);
            }
        }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("velan", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("velan"), &a, 1, &e) != 0) {
        rc = gbcli_fail("velan", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("velan", &e);
        goto done;
    }
    vax.n     = nv;
    vax.d     = dv;
    vax.o     = v0;
    vax.label = "Velocity";
    if (xu && xu[0] && ax1.unit && ax1.unit[0]) {
        snprintf(unit_buf, sizeof unit_buf, "%s/%s", xu, ax1.unit);
        vax.unit = unit_buf;
    } else {
        vax.unit = NULL;
    }
    if (gb_axis_set(out, 2, vax, &e) != 0) {
        rc = gbcli_fail("velan", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, dres,
                              (size_t)nrest * (size_t)n1 * (size_t)nv, &e)
             : gb_write_floats(out, res,
                               (size_t)nrest * (size_t)n1 * (size_t)nv,
                               &e)) < 0) {
        rc = gbcli_fail("velan", &e);
        goto done;
    }

done:
    free(data);
    free(res);
    free(ddat);
    free(dres);
    free(stk);
    free(nrg);
    free(pfx);
    free(pfy);
    free(tlx);
    free(tly);
    free(xoff);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("velan", &e);
    gbcli_free(&a);
    return rc;
}
