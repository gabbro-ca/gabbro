/* the histogram tool: Count every value of the input into bins.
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
    fprintf(stderr, "histogram: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

int gb_tool_histogram(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    double   *ddat = NULL;      /* a double input's values */
    int32_t  *cnt  = NULL;
    gb_axis   oax;
    char      b1[GB_NUM_MAX], b2[GB_NUM_MAX];
    double    lo, hi, width, q;
    int64_t   total, i, dropped, nnan;
    int       nbin, k, dbl;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("histogram"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("histogram", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("histogram"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("histogram %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("histogram"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    nbin = gbcli_int(&a, "n1", 101);
    if (nbin < 1) {
        fprintf(stderr, "histogram: n1=%d bins is not a histogram\n", nbin);
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("histogram", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type("histogram", in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof(double) : sizeof(float))) {
        fprintf(stderr, "histogram: the input holds nothing to count\n");
        rc = 1;
        goto done;
    }
    /* a float input is held as float, a double one as double */
    if (dbl) ddat = malloc((size_t)total * sizeof *ddat);
    else     data = malloc((size_t)total * sizeof *data);
    cnt  = calloc((size_t)nbin, sizeof *cnt);
    if ((data == NULL && ddat == NULL) || cnt == NULL) {
        fprintf(stderr, "histogram: out of memory\n");
        rc = 1;
        goto done;
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("histogram", &e); goto done; }
    if (got < (ssize_t)total) {
        fprintf(stderr, "histogram: the input ended early\n");
        rc = 1;
        goto done;
    }

    /* the extremes over the values that are not nan: a nan is neither
     * below nor above anything, so it is counted here and left out of
     * the range and of the count below. */
    nnan = 0;
    lo   = HUGE_VAL;
    hi   = -HUGE_VAL;
    for (i = 0; i < total; i++) {
        double v = dbl ? ddat[i] : data[i];

        if (isnan(v)) { nnan++; continue; }
        if (v < lo) lo = v;
        if (v > hi) hi = v;
    }
    if (nnan == total) {
        fprintf(stderr, "histogram: every value is nan; nothing to count\n");
        rc = 1;
        goto done;
    }
    if (gbcli_has(&a, "min")) {
        lo = gbcli_float(&a, "min", 0.0);
        if (need_finite("min", lo)) { rc = 1; goto done; }
    }
    if (gbcli_has(&a, "max")) {
        hi = gbcli_float(&a, "max", 0.0);
        if (need_finite("max", hi)) { rc = 1; goto done; }
    }
    if (!(lo < hi)) {
        if (gbcli_has(&a, "min") || gbcli_has(&a, "max"))
            fprintf(stderr, "histogram: min=%s is not below max=%s\n",
                    num(b1, lo), num(b2, hi));
        else
            fprintf(stderr, "histogram: the data is constant at %s; "
                    "give min= and max= to bin it\n", num(b1, lo));
        rc = 1;
        goto done;
    }
    width = (hi - lo) / (double)nbin;
    if (!isfinite(width)) {
        fprintf(stderr, "histogram: the range %s to %s is too wide to "
                "bin; give min= and max=\n", num(b1, lo), num(b2, hi));
        rc = 1;
        goto done;
    }
    /* a range of a few denormals over many bins gives a width of 0,
     * and every value then a bin of inf or nan */
    if (!(width > 0.0)) {
        fprintf(stderr, "histogram: the range %s to %s is too narrow for "
                "n1=%d bins: their width is 0 in a double; give min= and "
                "max= further apart, or fewer bins\n", num(b1, lo),
                num(b2, hi), nbin);
        rc = 1;
        goto done;
    }

    dropped = 0;
    for (i = 0; i < total; i++) {
        double v = dbl ? ddat[i] : data[i];

        if (isnan(v)) continue;
        if (!(v >= lo && v <= hi)) {
            dropped++;
            continue;
        }
        /* the top bin is closed; the bin is cut there while a double */
        q = (v - lo) / width;
        k = q < (double)nbin ? (int)q : nbin - 1;
        if (cnt[k] == INT32_MAX) {
            fprintf(stderr, "histogram: bin %d holds more than %ld values, "
                    "more than its int32 count holds; give more bins or "
                    "less data\n", k + 1, (long)INT32_MAX);
            rc = 1;
            goto done;
        }
        cnt[k]++;
    }
    if (dropped > 0)
        fprintf(stderr, "histogram: %lld values outside [%s, %s] "
                "dropped\n", (long long)dropped, num(b1, lo), num(b2, hi));
    if (nnan > 0)
        fprintf(stderr, "histogram: %lld nan values dropped\n",
                (long long)nnan);

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("histogram", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("histogram"), &a, 1, &e) != 0) {
        rc = gbcli_fail("histogram", &e);
        goto done;
    }
    /* a double input's axis is written as binned: fifteen figures
     * would move the centres of a narrow double range by whole bins */
    oax.n     = nbin;
    oax.d     = dbl ? width            : gb_snap(width);
    oax.o     = dbl ? lo + width / 2.0 : gb_snap(lo + width / 2.0);
    oax.label = "Value";
    oax.unit  = NULL;
    if (gb_format_set(out, GB_NATIVE_INT, &e) != 0 ||
        gb_axis_set(out, 1, oax, &e) != 0) {
        rc = gbcli_fail("histogram", &e);
        goto done;
    }
    if (gb_write_ints(out, cnt, (size_t)nbin, &e) < 0) {
        rc = gbcli_fail("histogram", &e);
        goto done;
    }

done:
    free(data);
    free(ddat);
    free(cnt);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("histogram", &e);
    gbcli_free(&a);
    return rc;
}
