/* the timeshift tool: Shift each trace in time by its own amount, read from a table.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
#include <float.h>
#include <limits.h>
#include <math.h>
#include <stdint.h>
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

#if defined(__clang__)
#pragma STDC FP_CONTRACT OFF
#endif

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

#define PROG "timeshift"
#define TAIL 32                 /* samples kept on each side of a trace for the interpolator's tails */
#define WHOLE 1e-9              /* a shift this close to a whole number of samples moves samples, */
                                /* and for a float table four float ulps of the shift more */

/* the smallest n' >= n whose factors are 2, 3, 5, 7 and 11; -1 past an int */
static int good_size(int n)
{
    for (;;) {
        int m = n;
        int p;
        static const int primes[] = { 2, 3, 5, 7, 11 };

        for (p = 0; p < 5; p++)
            while (m % primes[p] == 0) m /= primes[p];
        if (m == 1)       return n;
        if (n == INT_MAX) return -1;
        n++;
    }
}

static int refuse(const char *msg)
{
    fprintf(stderr, PROG ": %s\n", msg);
    return 1;
}

/* a number for a message, never an exponent */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* the trace x of n samples, zero beyond its ends, at the sample t */
static double at(const double *x, int64_t n, int64_t t)
{
    return (t >= 0 && t < n) ? x[t] : 0.0;
}

/* y[i] = x at i - k, for k samples whole (m) or not (m + f), linear
 * between the samples of the trace and zero beyond its ends */
static void shift_linear(const double *x, double *y, int n, int64_t m, double f)
{
    int i;

    for (i = 0; i < n; i++) {
        int64_t t = (int64_t)i - m;
        double  a, b;

        /* x at t - f: between t - 1 and t for f > 0, t and t + 1 for f < 0 */
        if (f > 0.0) {
            a = at(x, n, t - 1);
            b = at(x, n, t);
            y[i] = f * a;
            y[i] = y[i] + (1.0 - f) * b;
        } else {
            a = at(x, n, t);
            b = at(x, n, t + 1);
            y[i] = (1.0 + f) * a;
            y[i] = y[i] - f * b;
        }
    }
}

/* y[i] = x at i - m - f, |f| <= 1/2, by the phase ramp exp(-i w f) on
 * the trace padded with zeros to nf, then the whole samples m moved.
 * buf holds nf doubles. */
static int shift_fft(rfft_plan plan, double *buf, int nf, const double *x, double *y,
                     int n, int64_t m, double f)
{
    int k, i;

    memcpy(buf, x, (size_t)n * sizeof *buf);
    for (k = n; k < nf; k++) buf[k] = 0.0;
    if (rfft_forward(plan, buf, 1.0) != 0) return -1;
    for (k = 1; 2 * k < nf; k++) {
        double w  = 2.0 * M_PI * (double)k * f / (double)nf;
        double c  = cos(w), s = sin(w);
        double re = buf[2 * k - 1], im = buf[2 * k];

        buf[2 * k - 1] = re * c + im * s;
        buf[2 * k]     = im * c - re * s;
    }
    if (nf % 2 == 0) buf[nf - 1] *= cos(M_PI * f);
    if (rfft_backward(plan, buf, 1.0 / (double)nf) != 0) return -1;
    for (i = 0; i < n; i++) {
        int64_t t = (int64_t)i - m;

        if (t >= 0 && t < (int64_t)n + TAIL) y[i] = buf[t];
        else if (t < 0 && t >= -TAIL)        y[i] = buf[t + nf];
        else                                 y[i] = 0.0;
    }
    return 0;
}

int gb_tool_timeshift(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in = NULL, *sf = NULL, *out = NULL;
    const char *sname, *mode;
    gb_axis     ax1;
    rfft_plan   plan = NULL;
    double     *s = NULL, *x = NULL, *y = NULL, *buf = NULL;
    float      *fx = NULL;
    double      scale, k, f, ulp, *tol = NULL;
    int64_t     total, ntr, ns, j, m, gone = 0;
    int         n1, nf = 0, dbl, lin, i, frac = 0;
    ssize_t     got;
    char        b1[GB_NUM_MAX], b2[GB_NUM_MAX], msg[512];
    int         rc = 0;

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

    sname = gbcli_str(&a, "shifts", NULL);
    if (sname == NULL || sname[0] == '\0') { rc = refuse("no shifts= names the table of shifts, one for each trace"); goto done; }
    scale = gbcli_float(&a, "scale", 1.0);
    if (!isfinite(scale)) { rc = refuse("scale= is not finite"); goto done; }
    mode = gbcli_str(&a, "interp", "fft");
    lin  = strcmp(mode, "linear") == 0;

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type(PROG, in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    ax1 = gb_axis_get(in, 1);
    n1  = ax1.n;
    if (gb_ndim(in) < 1 || n1 < 1) { rc = refuse("the input holds no samples on axis 1"); goto done; }
    if (!(ax1.d > 0.0) || !isfinite(ax1.d)) {
        rc = refuse("axis 1 has no positive sampling interval (d1); put d1= first");
        goto done;
    }
    total = gb_size(in);
    if (total <= 0) { rc = refuse("the input holds nothing to shift"); goto done; }
    ntr = total / n1;

    sf = gb_open_read(sname, &e);
    if (sf == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_real_kind(sf) == GB_REAL_NONE) {
        gb_refuse_type(PROG, sf, NULL, "shifts= takes " GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    ns = gb_size(sf);
    if (ns != ntr) {
        snprintf(msg, sizeof msg, "shifts= holds %lld values and the input %lld traces: one shift for each trace",
                 (long long)ns, (long long)ntr);
        rc = refuse(msg);
        goto done;
    }
    if ((uint64_t)ntr > SIZE_MAX / sizeof *s) { rc = refuse("too many traces to hold their shifts"); goto done; }
    s   = malloc((size_t)ntr * sizeof *s);
    tol = malloc((size_t)ntr * sizeof *tol);
    if (s == NULL || tol == NULL) { rc = refuse("out of memory"); goto done; }
    if (gb_real_kind(sf) == GB_REAL_DOUBLE) {
        got = gb_read_reals(sf, s, (size_t)ntr, &e);
    } else {
        float *fs = malloc((size_t)ntr * sizeof *fs);

        if (fs == NULL) { rc = refuse("out of memory"); goto done; }
        got = gb_read_floats(sf, fs, (size_t)ntr, &e);
        for (j = 0; got == (ssize_t)ntr && j < ntr; j++) s[j] = (double)fs[j];
        free(fs);
    }
    if (got < 0) { rc = gbcli_fail(PROG, &e); goto done; }
    if (got < (ssize_t)ntr) { rc = refuse("shifts= ended early"); goto done; }

    /* each shift in samples, and how near a whole number of samples
     * it must be to move samples: a float table holds 0.008 as
     * 0.00800000038, which is 2.0000001 samples of 0.004. the tool
     * refuses before anything is written. */
    ulp = gb_real_kind(sf) == GB_REAL_DOUBLE ? 0.0 : 4.0 * (double)FLT_EPSILON;
    for (j = 0; j < ntr; j++) {
        s[j] = s[j] * scale;
        if (!isfinite(s[j])) {
            snprintf(msg, sizeof msg, "the shift of trace %lld is not finite: shifts= needs a time for every trace",
                     (long long)j);
            rc = refuse(msg);
            goto done;
        }
        s[j] = s[j] / ax1.d;
        if (fabs(s[j]) > 9.0e15) {
            snprintf(msg, sizeof msg, "the shift of trace %lld, %s, is past any trace's length",
                     (long long)j, num(b1, s[j] * ax1.d));
            rc = refuse(msg);
            goto done;
        }
        tol[j] = WHOLE + ulp * fabs(s[j]);
        if (fabs(s[j] - rint(s[j])) > tol[j]) frac = 1;
    }

    x = malloc((size_t)n1 * sizeof *x);
    y = malloc((size_t)n1 * sizeof *y);
    if (!dbl) fx = malloc((size_t)n1 * sizeof *fx);
    if (x == NULL || y == NULL || (!dbl && fx == NULL)) { rc = refuse("out of memory"); goto done; }
    if (frac && !lin) {
        if (n1 > INT_MAX - 2 * TAIL || (nf = good_size(n1 + 2 * TAIL)) < 0) {
            rc = refuse("axis 1 is too long to transform");
            goto done;
        }
        plan = make_rfft_plan((size_t)nf);
        buf  = malloc((size_t)nf * sizeof *buf);
        if (plan == NULL || buf == NULL) { rc = refuse("out of memory"); goto done; }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find(PROG), &a, 1, &e) != 0) { rc = gbcli_fail(PROG, &e); goto done; }
    if (gb_copy_meta(in, out, &e) != 0) { rc = gbcli_fail(PROG, &e); goto done; }

    for (j = 0; j < ntr; j++) {
        got = dbl ? gb_read_reals(in, x, (size_t)n1, &e) : gb_read_floats(in, fx, (size_t)n1, &e);
        if (got < 0) { rc = gbcli_fail(PROG, &e); goto done; }
        if (got < (ssize_t)n1) { rc = refuse("the input ended early"); goto done; }
        if (!dbl)
            for (i = 0; i < n1; i++) x[i] = (double)fx[i];
        k = s[j];
        m = (int64_t)rint(k);
        f = k - (double)m;
        if (fabs(f) <= tol[j]) {
            for (i = 0; i < n1; i++) y[i] = at(x, n1, (int64_t)i - m);
            if (m >= (int64_t)n1 || m <= -(int64_t)n1) gone++;
        } else {
            if (lin) shift_linear(x, y, n1, m, f);
            else if (shift_fft(plan, buf, nf, x, y, n1, m, f) != 0) {
                rc = refuse("the transform failed");
                goto done;
            }
            if (m > (int64_t)n1 + TAIL || m < -((int64_t)n1 + TAIL)) gone++;
        }
        if (dbl) {
            if (gb_write_reals(out, y, (size_t)n1, &e) < 0) { rc = gbcli_fail(PROG, &e); goto done; }
        } else {
            for (i = 0; i < n1; i++) fx[i] = (float)y[i];
            if (gb_write_floats(out, fx, (size_t)n1, &e) < 0) { rc = gbcli_fail(PROG, &e); goto done; }
        }
    }
    if (gone > 0)
        fprintf(stderr, PROG ": note: %lld of %lld traces are shifted past their ends by more than %s, and are "
                "zero\n", (long long)gone, (long long)ntr, num(b2, (double)n1 * ax1.d));

done:
    free(s);
    free(tol);
    free(x);
    free(y);
    free(fx);
    free(buf);
    if (plan != NULL) destroy_rfft_plan(plan);
    gb_close(sf, &e);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail(PROG, &e);
    gbcli_free(&a);
    return rc;
}
