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
#include "gbutil.h"
#include "tools.h"

#define KEY_N     "slant_n2"
#define KEY_O     "slant_o2"
#define KEY_D     "slant_d2"
#define KEY_LABEL "slant_label2"
#define KEY_UNIT  "slant_unit2"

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
 * its ends: nt traces of n1 samples, read end to end, are spread to
 * a stride of n1 + 2 with a zero at each end, the last trace first
 * so that none is overwritten before it moves. */
static void pad_traces(float *buf, size_t nt, size_t n1)
{
    size_t t = nt;

    while (t-- > 0) {
        float *tr = buf + t * (n1 + 2);

        memmove(tr + 1, buf + t * n1, n1 * sizeof *buf);
        tr[0]      = 0.0f;
        tr[n1 + 1] = 0.0f;
    }
}

/* the adjoint's way back: nt traces of stride n1 + 2 closed up to
 * n1 samples end to end, the first trace first, the ends dropped. */
static void unpad_traces(float *buf, size_t nt, size_t n1)
{
    size_t t;

    for (t = 0; t < nt; t++)
        memmove(buf + t * n1, buf + t * (n1 + 2) + 1, n1 * sizeof *buf);
}

int gb_tool_slant(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *res  = NULL;
    gb_axis   ax1, ax2, oax;
    const char *s;
    char      unit_buf[128];
    double    p0, dp, x0, dx, dval;
    int       np, nx, inverse, n1, n2, nout, i, j, k, ival, lo, hi;
    int64_t   total, nrest, rest;
    size_t    ntr, dlen, rlen;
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

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        rc = gb_refuse_type("slant", in, NULL, "float data only");
        goto done;
    }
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
    if (need_finite("d1", ax1.d) || need_finite("d2", ax2.d) ||
        need_finite("o2", ax2.o)) {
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
        if (nx < 1 || dx == 0.0) {
            rc = fail_msg("the offset axis to restore is empty");
            goto done;
        }
        nout = nx;
    } else {
        nout = np;
        x0 = 0.0;
        dx = 0.0;
        nx = 0;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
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
    data  = dlen <= SIZE_MAX / sizeof *data
          ? malloc(dlen * sizeof *data) : NULL;
    res   = calloc(rlen, sizeof *res);
    if (data == NULL || res == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("slant", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }
    /* the forward reads offsets from axis 2; the adjoint's axis 2
     * holds slopes, and its offsets come from keys or parameters. */
    if (!inverse) gbcli_warn_trace_axis(in, "slant");
    if (!inverse) pad_traces(data, ntr, (size_t)n1);

    for (rest = 0; rest < nrest; rest++) {
        if (!inverse) {
            /* stack: m(tau, p) sums d(tau + p x, x) with linear
             * weights on the two time samples around the line. */
            for (k = 0; k < np; k++) {
                float  *dst = res + (rest * np + k) * n1;
                double  p   = p0 + (double)k * dp;

                for (j = 0; j < n2; j++) {
                    const float *src = data + (rest * n2 + j) * (n1 + 2) + 1;
                    double       x   = ax2.o + (double)j * ax2.d;
                    double       sh  = p * x / ax1.d;

                    reach(sh, n1, &lo, &hi);
                    for (i = lo; i < hi; i++) {
                        int    m;
                        double f;

                        crossing((double)i + sh, &m, &f);
                        dst[i] += (float)((1.0 - f) * (double)src[m]
                                        + f         * (double)src[m + 1]);
                    }
                }
            }
        } else {
            /* the adjoint: each panel value spreads back along its
             * line with the same weights the stack read with. */
            for (k = 0; k < n2; k++) {
                const float *src = data + (rest * n2 + k) * n1;
                double       p   = ax2.o + (double)k * ax2.d;

                for (j = 0; j < nx; j++) {
                    float  *dst = res + (rest * nx + j) * (n1 + 2) + 1;
                    double  x   = x0 + (double)j * dx;
                    double  sh  = p * x / ax1.d;

                    reach(sh, n1, &lo, &hi);
                    for (i = lo; i < hi; i++) {
                        int    m;
                        double f;

                        crossing((double)i + sh, &m, &f);
                        dst[m]     += (float)((1.0 - f) * (double)src[i]);
                        dst[m + 1] += (float)(f         * (double)src[i]);
                    }
                }
            }
        }
    }
    if (inverse) unpad_traces(res, ntr, (size_t)n1);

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
        if (ax1.unit && ax1.unit[0] && ax2.unit && ax2.unit[0]) {
            snprintf(unit_buf, sizeof unit_buf, "%s/%s",
                     ax1.unit, ax2.unit);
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
             gb_put_string(out, KEY_UNIT, ax2.unit, &e) != 0)) {
            rc = gbcli_fail("slant", &e);
            goto done;
        }
    } else {
        if (gb_copy_meta_skip(in, out, "slant_", &e) != 0) {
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
    if (gb_write_floats(out, res,
                        (size_t)nrest * (size_t)n1 * (size_t)nout,
                        &e) < 0) {
        rc = gbcli_fail("slant", &e);
        goto done;
    }

done:
    free(data);
    free(res);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("slant", &e);
    gbcli_free(&a);
    return rc;
}
