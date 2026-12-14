/* the pwd tool: Plane-wave destruction: the residual a local plane wave cannot leave.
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
    fprintf(stderr, "pwd: %s\n", msg);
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
    fprintf(stderr, "pwd: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

/* refuse a slope that steps past the whole trace, |p| > n1-1: no
 * read of the neighbour stays on it, and the weights grow as its
 * square until the output overflows (issue #478). */
static int need_readable(const char *key, double v, int n1)
{
    char b[GB_NUM_MAX];

    if (fabs(v) <= (double)(n1 - 1)) return 0;
    fprintf(stderr, "pwd: %s=%s steps past the whole trace; |%s| must "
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
            fprintf(stderr, "pwd: dip= holds %s at sample %lld of trace "
                    "%lld, past the whole trace; |p| must be at most "
                    "n1-1 = %d samples per trace\n", num(b, v),
                    (long long)(k % n1), (long long)(k / n1), n1 - 1);
        else
            fprintf(stderr, "pwd: dip= holds %s at sample %lld of trace "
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

/* three-point lagrange weights for reading a trace at node offset u
 * from a stencil centred on c: value ~ w0 d[c-1] + w1 d[c] + w2 d[c+1].
 * exact through quadratics in t, edges included. */
static void lagrange3(double u, double w[3])
{
    w[0] = 0.5 * u * (u - 1.0);
    w[1] = (1.0 - u) * (1.0 + u);
    w[2] = 0.5 * u * (u + 1.0);
}

/* predict trace right (x+1) from trace left (x), at sample left of
 * the data, shifted along the slope field s (samples per trace), and
 * write right - prediction: pred[i] reads left at i - s, the stencil
 * clamped inside the axis. data, slopes and output are each float
 * (xf, sf, of) or double (xd, sd, od), the other NULL; no slope field
 * at all is sconst. a float output is narrowed once, at the store. */
static void destruct(const float *xf, const double *xd, const float *sf,
                     const double *sd, double sconst, float *of,
                     double *od, int64_t left, int n1)
{
    int64_t right = left + n1;
    int     i;

    for (i = 0; i < n1; i++) {
        double s = (sf != NULL || sd != NULL) ? val(sf, sd, left + i)
                                              : sconst;
        double w[3], r;
        int    c = i;

        if (c < 1)      c = 1;
        if (c > n1 - 2) c = n1 - 2;
        lagrange3((double)i - s - (double)c, w);
        r = val(xf, xd, right + i)
          - (w[0] * val(xf, xd, left + c - 1)
           + w[1] * val(xf, xd, left + c)
           + w[2] * val(xf, xd, left + c + 1));
        if (od != NULL) od[left + i] = r;
        else            of[left + i] = (float)r;
    }
}

int gb_tool_pwd(int argc, char **argv)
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
    gb_axis   ax1, ax2;
    double    pconst;
    int       have_p, have_dip, n1, n2, j, dbl;
    int64_t   total, nrest, rest;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("pwd"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("pwd", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("pwd"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("pwd %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("pwd"), a.help);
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
    if (have_p && need_finite("p", pconst)) {
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("pwd", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("pwd", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    if (gb_ndim(in) < 2) {
        rc = fail_msg("the input has no axis 2 to predict along");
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
    if (have_p && need_readable("p", pconst, n1)) {
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        rc = fail_msg("the input holds nothing to destruct");
        goto done;
    }
    nrest = total / ((int64_t)n1 * n2);

    /* a double dip file promotes a float input: the sums are double
     * either way, and the output keeps the dip's precision */
    if (have_dip) {
        df = gb_open_read(gbcli_str(&a, "dip", NULL), &e);
        if (df == NULL) { rc = gbcli_fail("pwd", &e); goto done; }
        if (gb_real_kind(df) == GB_REAL_NONE) {
            rc = gb_refuse_type("pwd", df, NULL,
                                "the dip file must be float or double");
            goto done;
        }
        if (gb_real_kind(df) == GB_REAL_DOUBLE) dbl = 1;
    }
    if (dbl && (uint64_t)total > SIZE_MAX / sizeof(double)) {
        rc = fail_msg("out of memory");
        goto done;
    }
    if (dbl) {
        ddat = malloc((size_t)total * sizeof *ddat);
        dres = calloc((size_t)total, sizeof *dres);
    } else {
        data = malloc((size_t)total * sizeof *data);
        res  = calloc((size_t)total, sizeof *res);
    }
    if (dbl ? ddat == NULL || dres == NULL : data == NULL || res == NULL) {
        rc = fail_msg("out of memory");
        goto done;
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
            rc = got < 0 ? gbcli_fail("pwd", &e)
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
    if (got < 0) { rc = gbcli_fail("pwd", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    for (rest = 0; rest < nrest; rest++) {
        for (j = 0; j < n2 - 1; j++) {
            int64_t at = (rest * n2 + j) * n1;

            destruct(data, ddat, dip, ddip, pconst, res, dres, at, n1);
        }
        /* the last trace stays zero: nothing to its right. */
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("pwd", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("pwd"), &a, 1, &e) != 0) {
        rc = gbcli_fail("pwd", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("pwd", &e);
        goto done;
    }
    if (dbl && gb_format_set(out, GB_NATIVE_DOUBLE, &e) != 0) {
        rc = gbcli_fail("pwd", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, dres, (size_t)total, &e)
             : gb_write_floats(out, res, (size_t)total, &e)) < 0) {
        rc = gbcli_fail("pwd", &e);
        goto done;
    }

done:
    free(data);
    free(dip);
    free(res);
    free(ddat);
    free(ddip);
    free(dres);
    gb_close(in, &e);
    gb_close(df, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("pwd", &e);
    gbcli_free(&a);
    return rc;
}
