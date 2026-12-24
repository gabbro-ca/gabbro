/* the slant tool: Slant stack to the tau-p domain, and its adjoint back.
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

#define KEY_N     "slant_n2"
#define KEY_O     "slant_o2"
#define KEY_D     "slant_d2"
#define KEY_LABEL "slant_label2"
#define KEY_UNIT  "slant_unit2"
#define KEY_X     "slant_x"

/* no multiply and add may fuse: a slope p0 + k dp or a weight that
 * rounds one way on arm64 and another on x86-64 moves the panel by a
 * bit wherever a sum lies on a float midpoint, so the two builds
 * would print different panels; clang on arm64 fuses them by
 * default, and gcc does not without an fma target. */
#if defined(__clang__)
#pragma STDC FP_CONTRACT OFF
#endif

static int fail_msg(const char *msg)
{
    fprintf(stderr, "slant: %s\n", msg);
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
    fprintf(stderr, "slant: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

/* whether the line from time sample i, shifted by sh samples,
 * crosses the trace at q = i + sh less than one sample outside the
 * data: -1 < q < n1. the trace is zero beyond either end, so such a
 * crossing still shares with the end sample, by a weight that falls
 * to zero as the line leaves: the panel is continuous in the slope,
 * with no knife edge at the last sample. */
static int near_trace(int i, double sh, int n1)
{
    double q = (double)i + sh;

    return q > -1.0 && q < (double)n1;
}

/* the samples i, from *lo up to *hi, that near_trace takes for a
 * line of shift sh: one run, since q grows with i, found from a
 * guess that the test itself moves to the run's edges. the stack and
 * its adjoint both ask here. */
static void reach(double sh, int n1, int *lo, int *hi)
{
    double a = -1.0 - sh;
    double b = (double)n1 - sh;
    int    i0, i1;

    i0 = !(a > 0.0) ? 0 : a < (double)n1 ? (int)a : n1;
    i1 = !(b > 0.0) ? 0 : b < (double)n1 ? (int)b : n1;
    while (i0 > 0  &&  near_trace(i0 - 1, sh, n1)) i0--;
    while (i0 < n1 && !near_trace(i0, sh, n1))     i0++;
    if (i1 < i0) i1 = i0;
    while (i1 < n1 &&  near_trace(i1, sh, n1))     i1++;
    while (i1 > i0 && !near_trace(i1 - 1, sh, n1)) i1--;
    *lo = i0;
    *hi = i1;
}

/* where the line crosses, q in samples: the sample m at or before
 * it, from -1 to n1 - 1, and the fraction f past m. */
static void crossing(double q, int *m, double *f)
{
    *m = q < 0.0 ? -1 : (int)q;
    *f = q - (double)*m;
}

/* the kernels index samples -1 and n1 of a trace, the zeros beyond
 * its ends: nt traces of n1 samples of es bytes, read end to end, are
 * spread to a stride of n1 + 2 with a zero at each end, the last trace
 * first so that none is overwritten before it moves. */
static void pad_traces(void *buf, size_t es, size_t nt, size_t n1)
{
    char  *b = buf;
    size_t t = nt;

    while (t-- > 0) {
        char *tr = b + t * (n1 + 2) * es;

        memmove(tr + es, b + t * n1 * es, n1 * es);
        memset(tr, 0, es);
        memset(tr + (n1 + 1) * es, 0, es);
    }
}

/* the adjoint's way back: nt traces of stride n1 + 2 closed up to
 * n1 samples end to end, the first trace first, the ends dropped. */
static void unpad_traces(void *buf, size_t es, size_t nt, size_t n1)
{
    char  *b = buf;
    size_t t;

    for (t = 0; t < nt; t++)
        memmove(b + t * n1 * es, b + (t * (n1 + 2) + 1) * es, n1 * es);
}

/* sample k of a trace held as float (f) or as double (d), the other
 * NULL: a float widens exactly. */
static double val(const float *f, const double *d, int64_t k)
{
    return d != NULL ? d[k] : (double)f[k];
}

/* v added into sample k: a float trace takes it narrowed, as the
 * float path has always summed its lines. */
static void add(float *f, double *d, int64_t k, double v)
{
    if (d != NULL) d[k] += v;
    else           f[k] += (float)v;
}

int gb_tool_slant(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *res  = NULL;
    double   *ddat = NULL;      /* a double input's samples */
    double   *dres = NULL;      /* and its output */
    double   *xoff = NULL;      /* the offsets of x=, when given */
    const char *xpath, *xu;
    char      xunit[64];
    gb_axis   ax1, ax2, oax;
    const char *s;
    char      unit_buf[128];
    double    p0, dp, x0, dx, dval;
    int       np, nx, inverse, n1, n2, nout, i, j, k, ival, lo, hi, dbl;
    int64_t   total, nrest, rest;
    size_t    ntr, dlen, rlen, es;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("slant"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("slant", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("slant"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("slant %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("slant"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    inverse = gbcli_bool(&a, "inv", 0);
    xpath   = gbcli_str(&a, "x", NULL);
    if (!inverse &&
        (!gbcli_has(&a, "p0") || !gbcli_has(&a, "dp") ||
         !gbcli_has(&a, "np"))) {
        rc = fail_msg("p0=, dp=, and np= lay out the slope axis; "
                      "all three are needed");
        goto done;
    }
    if (inverse &&
        (gbcli_has(&a, "p0") || gbcli_has(&a, "dp") ||
         gbcli_has(&a, "np"))) {
        rc = fail_msg("the slope axis rides in on the input; p0=, "
                      "dp=, and np= are the forward's");
        goto done;
    }
    if (!inverse &&
        (gbcli_has(&a, "x0") || gbcli_has(&a, "dx") ||
         gbcli_has(&a, "nx"))) {
        rc = fail_msg("x0=, dx=, and nx= are the adjoint's; the "
                      "forward reads the offsets from the input");
        goto done;
    }
    p0 = gbcli_float(&a, "p0", 0.0);
    dp = gbcli_float(&a, "dp", 0.0);
    np = gbcli_int(&a, "np", 0);
    if (!inverse && (need_finite("p0", p0) || need_finite("dp", dp))) {
        rc = 1;
        goto done;
    }
    if (!inverse && (!(dp > 0.0) || np < 1)) {
        rc = fail_msg("dp= must be positive and np= at least 1");
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("slant", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("slant", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    /* a double input is held and its lines summed in double; a float
     * one sums them into float, as it always has */
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    es  = dbl ? sizeof(double) : sizeof(float);
    if (gb_ndim(in) < 2) {
        rc = fail_msg("the input has no axis 2 to stack over");
        goto done;
    }

    ax1 = gb_axis_get(in, 1);
    ax2 = gb_axis_get(in, 2);
    n1  = ax1.n;
    n2  = ax2.n;
    if (n1 < 2) {
        rc = fail_msg("axis 1 needs at least two samples to share "
                      "a line between");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1); "
                      "put d1= first");
        goto done;
    }
    if (need_finite("d1", ax1.d) ||
        ((inverse || xpath == NULL) &&
         (need_finite("d2", ax2.d) || need_finite("o2", ax2.o)))) {
        rc = 1;
        goto done;
    }

    if (inverse) {
        /* the offset axis to restore: recorded keys win, parameters
         * fill in for a foreign panel, contradictions are refused. */
        if (gb_get_int(in, KEY_N, &ival)) {
            if (gbcli_has(&a, "nx") && gbcli_int(&a, "nx", 0) != ival) {
                rc = fail_msg("nx= contradicts the slant_n2 the "
                              "forward recorded");
                goto done;
            }
            nx = ival;
        } else if (gbcli_has(&a, "nx")) {
            nx = gbcli_int(&a, "nx", 0);
        } else {
            rc = fail_msg("inv=y on a panel with no slant_ keys needs "
                          "x0=, dx=, and nx= to say the offsets");
            goto done;
        }
        if (gb_get_float(in, KEY_O, &dval)) {
            if (gbcli_has(&a, "x0") &&
                gbcli_float(&a, "x0", 0.0) != dval) {
                rc = fail_msg("x0= contradicts the slant_o2 the "
                              "forward recorded");
                goto done;
            }
            x0 = dval;
        } else if (gbcli_has(&a, "x0")) {
            x0 = gbcli_float(&a, "x0", 0.0);
        } else {
            rc = fail_msg("inv=y needs x0= when the header does not "
                          "record it");
            goto done;
        }
        if (gb_get_float(in, KEY_D, &dval)) {
            if (gbcli_has(&a, "dx") &&
                gbcli_float(&a, "dx", 0.0) != dval) {
                rc = fail_msg("dx= contradicts the slant_d2 the "
                              "forward recorded");
                goto done;
            }
            dx = dval;
        } else if (gbcli_has(&a, "dx")) {
            dx = gbcli_float(&a, "dx", 0.0);
        } else {
            rc = fail_msg("inv=y needs dx= when the header does not "
                          "record it");
            goto done;
        }
        if (need_finite("x0", x0) || need_finite("dx", dx)) {
            rc = 1;
            goto done;
        }
        /* with x= the offsets are x='s, and dx goes only into the
         * output header: a gather read from SU or SEG-Y often has
         * d2=0, and its own panel was refused (issue #607). */
        if (nx < 1) {
            rc = fail_msg("the offset axis to restore is empty");
            goto done;
        }
        if (dx == 0.0 && xpath == NULL) {
            rc = fail_msg("the offset axis to restore has dx=0; give "
                          "x= for its offsets");
            goto done;
        }
        nout = nx;
    } else {
        nout = np;
        x0 = 0.0;
        dx = 0.0;
        nx = 0;
    }
    /* x= gives one offset per trace in place of o2 and d2, the
     * forward's input traces or the adjoint's output traces, x0 + j
     * dx (issue #285); the forward's unit1 of x= names the slope unit
     * in place of unit2. without it all is as it was. */
    xu = ax2.unit;
    if (xpath != NULL) {
        int nt = inverse ? nx : n2;

        xoff = malloc((size_t)nt * sizeof *xoff);
        if (xoff == NULL) {
            rc = fail_msg("out of memory");
            goto done;
        }
        if (gbcli_read_offsets("slant", xpath, nt, xoff, xunit,
                               sizeof xunit) != 0) {
            rc = 1;
            goto done;
        }
        xu = xunit;
    } else if (inverse && gb_get_string(in, KEY_X, &s)) {
        fprintf(stderr, "slant: the forward took its offsets from "
                "x=%s, and without x= the adjoint spreads to x0 + j dx "
                "of the axis it restores\n", s);
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / es) {
        rc = fail_msg("the input holds nothing to stack");
        goto done;
    }
    /* the traces the kernels index, the forward's input or the
     * adjoint's output, are held with a zero at each end. */
    nrest = total / ((int64_t)n1 * n2);
    ntr   = (size_t)nrest * (size_t)(inverse ? nout : n2);
    dlen  = (size_t)total + (inverse ? 0 : 2 * ntr);
    rlen  = (size_t)nrest * (size_t)n1 * (size_t)nout
          + (inverse ? 2 * ntr : 0);
    if (dbl) {
        ddat = dlen <= SIZE_MAX / sizeof *ddat
             ? malloc(dlen * sizeof *ddat) : NULL;
        dres = calloc(rlen, sizeof *dres);
    } else {
        data = dlen <= SIZE_MAX / sizeof *data
             ? malloc(dlen * sizeof *data) : NULL;
        res  = calloc(rlen, sizeof *res);
    }
    if (dbl ? ddat == NULL || dres == NULL : data == NULL || res == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("slant", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }
    /* the forward reads offsets from axis 2; the adjoint's axis 2
     * holds slopes, and its offsets come from keys or parameters. */
    if (!inverse && xpath == NULL) gbcli_warn_trace_axis(in, "slant");
    if (!inverse)
        pad_traces(dbl ? (void *)ddat : (void *)data, es, ntr, (size_t)n1);

    for (rest = 0; rest < nrest; rest++) {
        if (!inverse) {
            /* stack: m(tau, p) sums d(tau + p x, x) with linear
             * weights on the two time samples around the line. */
            for (k = 0; k < np; k++) {
                const int64_t at  = (rest * np + k) * n1;
                float        *dst = dbl ? NULL : res + at;
                double       *dsd = dbl ? dres + at : NULL;
                double        p   = p0 + (double)k * dp;

                for (j = 0; j < n2; j++) {
                    const int64_t from = (rest * n2 + j) * (n1 + 2) + 1;
                    const float  *src  = dbl ? NULL : data + from;
                    const double *srd  = dbl ? ddat + from : NULL;
                    double        x    = xoff != NULL ? xoff[j]
                                       : ax2.o + (double)j * ax2.d;
                    double        sh   = p * x / ax1.d;

                    reach(sh, n1, &lo, &hi);
                    for (i = lo; i < hi; i++) {
                        int    m;
                        double f;

                        crossing((double)i + sh, &m, &f);
                        add(dst, dsd, i, (1.0 - f) * val(src, srd, m)
                                       + f         * val(src, srd, m + 1));
                    }
                }
            }
        } else {
            /* the adjoint: each panel value spreads back along its
             * line with the same weights the stack read with. */
            for (k = 0; k < n2; k++) {
                const int64_t from = (rest * n2 + k) * n1;
                const float  *src  = dbl ? NULL : data + from;
                const double *srd  = dbl ? ddat + from : NULL;
                double        p    = ax2.o + (double)k * ax2.d;

                for (j = 0; j < nx; j++) {
                    const int64_t at  = (rest * nx + j) * (n1 + 2) + 1;
                    float        *dst = dbl ? NULL : res + at;
                    double       *dsd = dbl ? dres + at : NULL;
                    double        x   = xoff != NULL ? xoff[j]
                                                     : x0 + (double)j * dx;
                    double        sh  = p * x / ax1.d;

                    reach(sh, n1, &lo, &hi);
                    for (i = lo; i < hi; i++) {
                        int    m;
                        double f;

                        crossing((double)i + sh, &m, &f);
                        add(dst, dsd, m,     (1.0 - f) * val(src, srd, i));
                        add(dst, dsd, m + 1, f         * val(src, srd, i));
                    }
                }
            }
        }
    }
    if (inverse)
        unpad_traces(dbl ? (void *)dres : (void *)res, es, ntr, (size_t)n1);

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("slant", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("slant"), &a, 1, &e) != 0) {
        rc = gbcli_fail("slant", &e);
        goto done;
    }
    if (!inverse) {
        if (gb_copy_meta(in, out, &e) != 0) {
            rc = gbcli_fail("slant", &e);
            goto done;
        }
        oax.n     = np;
        oax.d     = dp;
        oax.o     = p0;
        oax.label = "Slope";
        if (ax1.unit && ax1.unit[0] && xu && xu[0]) {
            snprintf(unit_buf, sizeof unit_buf, "%s/%s",
                     ax1.unit, xu);
            oax.unit = unit_buf;
        } else {
            oax.unit = NULL;
        }
        if (gb_axis_set(out, 2, oax, &e) != 0 ||
            gb_put_int(out, KEY_N, n2, &e) != 0 ||
            gb_put_float(out, KEY_O, ax2.o, &e) != 0 ||
            gb_put_float(out, KEY_D, ax2.d, &e) != 0 ||
            (ax2.label &&
             gb_put_string(out, KEY_LABEL, ax2.label, &e) != 0) ||
            (ax2.unit &&
             gb_put_string(out, KEY_UNIT, ax2.unit, &e) != 0) ||
            (xpath != NULL &&
             gb_put_string(out, KEY_X, xpath, &e) != 0)) {
            rc = gbcli_fail("slant", &e);
            goto done;
        }
    } else {
        /* the copy leaves the format to the output, float unless a
         * double panel makes it double */
        if (gb_copy_meta_skip(in, out, "slant_", &e) != 0 ||
            (dbl && gb_format_set(out, GB_NATIVE_DOUBLE, &e) != 0)) {
            rc = gbcli_fail("slant", &e);
            goto done;
        }
        oax.n     = nx;
        oax.d     = dx;
        oax.o     = x0;
        oax.label = gb_get_string(in, KEY_LABEL, &s) ? s : "Offset";
        oax.unit  = gb_get_string(in, KEY_UNIT,  &s) ? s : NULL;
        if (gb_axis_set(out, 2, oax, &e) != 0) {
            rc = gbcli_fail("slant", &e);
            goto done;
        }
    }
    if ((dbl ? gb_write_reals(out, dres,
                              (size_t)nrest * (size_t)n1 * (size_t)nout, &e)
             : gb_write_floats(out, res,
                               (size_t)nrest * (size_t)n1 * (size_t)nout,
                               &e)) < 0) {
        rc = gbcli_fail("slant", &e);
        goto done;
    }

done:
    free(data);
    free(res);
    free(ddat);
    free(dres);
    free(xoff);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("slant", &e);
    gbcli_free(&a);
    return rc;
}
