/* the resamp tool: Resample axis 1 onto a new grid by linear interpolation.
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
    fprintf(stderr, "resamp: %s=%s is not finite\n", key, num(b, v));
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

int gb_tool_resamp(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *res  = NULL;
    double   *ddat = NULL;      /* a double input's samples */
    double   *dres = NULL;      /* and its output */
    size_t    es;
    gb_axis   ax1, oax;
    double    dnew, onew, tend, eps;
    int64_t   total, ntr, tr;
    int       nin, nnew, i, dbl;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("resamp"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("resamp", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("resamp"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("resamp %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("resamp"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (!gbcli_has(&a, "d1")) {
        fprintf(stderr, "resamp: no d1= names the output sampling\n");
        rc = 1;
        goto done;
    }
    dnew = gbcli_float(&a, "d1", 0.0);
    if (need_finite("d1", dnew)) {
        rc = 1;
        goto done;
    }
    if (!(dnew > 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "resamp: d1=%s is not a positive interval\n",
                num(b1, dnew));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("resamp", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type("resamp", in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    es  = dbl ? sizeof(double) : sizeof(float);

    ax1 = gb_axis_get(in, 1);
    nin = ax1.n;
    if (gb_ndim(in) < 1 || nin < 2) {
        fprintf(stderr, "resamp: axis 1 needs at least two samples to "
                "interpolate between\n");
        rc = 1;
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        fprintf(stderr, "resamp: axis 1 has no positive sampling "
                "interval (d1); put d1= first\n");
        rc = 1;
        goto done;
    }
    if (need_finite("d1", ax1.d) || need_finite("o1", ax1.o)) {
        rc = 1;
        goto done;
    }

    /* the input's last coordinate, with a hair of tolerance so a grid
     * that lands exactly on the end is inside, not past it. */
    tend = ax1.o + (double)(nin - 1) * ax1.d;
    eps  = 1e-9 * ax1.d;

    onew = gbcli_float(&a, "o1", ax1.o);
    if (need_finite("o1", onew)) {
        rc = 1;
        goto done;
    }
    if (!(onew >= ax1.o - eps && onew <= tend + eps)) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX], b3[GB_NUM_MAX];

        fprintf(stderr, "resamp: o1=%s lies outside the input's axis, "
                "%s to %s\n", num(b1, onew), num(b2, ax1.o), num(b3, tend));
        rc = 1;
        goto done;
    }
    if (gbcli_has(&a, "n1")) {
        nnew = gbcli_int(&a, "n1", 0);
        if (nnew < 1) {
            fprintf(stderr, "resamp: n1=%d must be positive\n", nnew);
            rc = 1;
            goto done;
        }
        if (!(onew + (double)(nnew - 1) * dnew <= tend + eps)) {
            char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

            fprintf(stderr, "resamp: n1=%d at d1=%s reaches past the "
                    "input, whose axis ends at %s: resamp interpolates, "
                    "it never extrapolates\n", nnew, num(b1, dnew),
                    num(b2, tend));
            rc = 1;
            goto done;
        }
    } else {
        double nd = floor((tend - onew) / dnew + 1e-9) + 1.0;

        if (nd > (double)INT_MAX) {
            char b1[GB_NUM_MAX];

            fprintf(stderr, "resamp: more samples than an int can count: "
                    "d1=%s across the input's span\n", num(b1, dnew));
            rc = 1;
            goto done;
        }
        nnew = sat_int(nd);
        if (nnew < 1) nnew = 1;
    }

    /* interpolation is not a filter: sampling coarser than the input
     * aliases whatever lies above the new nyquist, so say so and name
     * the remedy (the first review of 2026-09-25, 3.12) */
    if (dnew > ax1.d) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX], b3[GB_NUM_MAX];

        num(b3, gb_snap(0.5 / dnew));
        fprintf(stderr, "resamp: d1=%s is coarser than the input's d1=%s "
                "and no anti-alias filter is applied: energy above the "
                "new Nyquist, %s, aliases; run bandpass fhi= at or below "
                "%s first\n", num(b1, dnew), num(b2, ax1.d), b3, b3);
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / es) {
        fprintf(stderr, "resamp: the input holds nothing to resample\n");
        rc = 1;
        goto done;
    }
    ntr  = total / nin;
    if ((uint64_t)nnew > SIZE_MAX / es / (uint64_t)ntr) {
        fprintf(stderr, "resamp: an output of n1=%d samples over %lld "
                "traces is too large to allocate\n", nnew, (long long)ntr);
        rc = 1;
        goto done;
    }
    if (dbl) {
        ddat = malloc((size_t)total * sizeof *ddat);
        dres = malloc((size_t)ntr * (size_t)nnew * sizeof *dres);
    } else {
        data = malloc((size_t)total * sizeof *data);
        res  = malloc((size_t)ntr * (size_t)nnew * sizeof *res);
    }
    if (dbl ? ddat == NULL || dres == NULL : data == NULL || res == NULL) {
        fprintf(stderr, "resamp: out of memory\n");
        rc = 1;
        goto done;
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("resamp", &e); goto done; }
    if (got < (ssize_t)total) {
        fprintf(stderr, "resamp: the input ended early\n");
        rc = 1;
        goto done;
    }

    for (tr = 0; tr < ntr; tr++) {
        const int64_t at = tr * nin;
        const int64_t to = tr * nnew;

        for (i = 0; i < nnew; i++) {
            double p = (onew + (double)i * dnew - ax1.o) / ax1.d;
            int    k;
            double f;

            if (p < 0.0)                 p = 0.0;
            if (p > (double)(nin - 1))   p = (double)(nin - 1);
            k = (int)p;
            if (k > nin - 2) k = nin - 2;
            f = p - (double)k;
            if (dbl)
                dres[to + i] = (1.0 - f) * ddat[at + k]
                             + f         * ddat[at + k + 1];
            else
                res[to + i] = (float)((1.0 - f) * (double)data[at + k]
                                    + f         * (double)data[at + k + 1]);
        }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("resamp", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("resamp"), &a, 1, &e) != 0) {
        rc = gbcli_fail("resamp", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("resamp", &e);
        goto done;
    }
    oax   = ax1;
    oax.n = nnew;
    oax.d = dnew;
    oax.o = onew;
    if (gb_axis_set(out, 1, oax, &e) != 0) {
        rc = gbcli_fail("resamp", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, dres, (size_t)ntr * (size_t)nnew, &e)
             : gb_write_floats(out, res, (size_t)ntr * (size_t)nnew, &e)) < 0) {
        rc = gbcli_fail("resamp", &e);
        goto done;
    }

done:
    free(data);
    free(res);
    free(ddat);
    free(dres);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("resamp", &e);
    gbcli_free(&a);
    return rc;
}
