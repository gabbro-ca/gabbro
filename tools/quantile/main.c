/* the quantile tool: Percentiles of the whole input, one value per request.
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

#define MAX_PCT 128

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

static int cmp_float(const void *pa, const void *pb)
{
    float x = *(const float *)pa;
    float y = *(const float *)pb;

    return x < y ? -1 : x > y ? 1 : 0;
}

static int cmp_double(const void *pa, const void *pb)
{
    double x = *(const double *)pa;
    double y = *(const double *)pb;

    return x < y ? -1 : x > y ? 1 : 0;
}

/* a double percentile between the order statistics a <= b, in
 * numpy's form: exactly a tie's value where a == b, and never outside
 * [a, b]. where b - a overflows, the weighted sum, which cannot. no
 * multiply and add may fuse, so that it is numpy's to the bit; clang
 * on arm64 fuses them by default */
static double lerp_d(double a, double b, double f)
{
#if defined(__clang__)
#pragma STDC FP_CONTRACT OFF
#endif
    double d = b - a;

    if (!isfinite(d)) return (1.0 - f) * a + f * b;
    return f < 0.5 ? a + d * f : b - d * (1.0 - f);
}

int gb_tool_quantile(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in   = NULL;
    gb_file    *out  = NULL;
    float      *data = NULL;
    float      *res  = NULL;
    double     *ddat = NULL;    /* a double input's values */
    double     *dres = NULL;
    gb_axis     oax;
    char        b1[GB_NUM_MAX];
    double      pct[MAX_PCT];
    const char *pct_s, *p;
    int         npct, use_abs, k, dbl;
    int64_t     total, nfin, i;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("quantile"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("quantile", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("quantile"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("quantile %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("quantile"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    use_abs = gbcli_bool(&a, "abs", 0);
    pct_s   = gbcli_str(&a, "pct", "50");
    npct    = 1;
    for (p = pct_s; *p; p++)
        if (*p == ',') npct++;
    if (npct > MAX_PCT) {
        fprintf(stderr, "quantile: pct= holds %d entries; at most %d\n",
                npct, MAX_PCT);
        rc = 1;
        goto done;
    }
    if (gbcli_list("quantile", "pct", pct_s, npct, pct) != 0) {
        rc = 1;
        goto done;
    }
    for (k = 0; k < npct; k++) {
        if (!(pct[k] >= 0.0 && pct[k] <= 100.0)) {
            fprintf(stderr, "quantile: pct=%s is not between 0 and "
                    "100\n", num(b1, pct[k]));
            rc = 1;
            goto done;
        }
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("quantile", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type("quantile", in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof(double) : sizeof(float))) {
        fprintf(stderr, "quantile: the input holds nothing to rank\n");
        rc = 1;
        goto done;
    }
    /* a float input is held and ranked as float, as it always was; a
     * double one as double */
    if (dbl) {
        ddat = malloc((size_t)total * sizeof *ddat);
        dres = malloc((size_t)npct * sizeof *dres);
    } else {
        data = malloc((size_t)total * sizeof *data);
        res  = malloc((size_t)npct * sizeof *res);
    }
    if (dbl ? ddat == NULL || dres == NULL : data == NULL || res == NULL) {
        fprintf(stderr, "quantile: out of memory\n");
        rc = 1;
        goto done;
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("quantile", &e); goto done; }
    if (got < (ssize_t)total) {
        fprintf(stderr, "quantile: the input ended early\n");
        rc = 1;
        goto done;
    }

    /* a nan or inf is not an order statistic and would break the
     * sort's ordering: the finite values are packed to the front,
     * the rest counted and said, and the percentiles are of the
     * finite values alone. */
    nfin = 0;
    for (i = 0; i < total && dbl; i++) {
        double v = use_abs ? fabs(ddat[i]) : ddat[i];

        if (isfinite(v)) ddat[nfin++] = v;
    }
    for (i = 0; i < total && !dbl; i++) {
        float v = use_abs ? fabsf(data[i]) : data[i];

        if (isfinite(v)) data[nfin++] = v;
    }
    if (nfin < total)
        fprintf(stderr, "quantile: %lld nan or inf values left out; the "
                "percentiles are of the %lld finite values\n",
                (long long)(total - nfin), (long long)nfin);
    if (nfin == 0) {
        fprintf(stderr, "quantile: no value is finite; nothing to rank\n");
        rc = 1;
        goto done;
    }
    if (dbl) qsort(ddat, (size_t)nfin, sizeof *ddat, cmp_double);
    else     qsort(data, (size_t)nfin, sizeof *data, cmp_float);

    for (k = 0; k < npct; k++) {
        double  h  = pct[k] / 100.0 * (double)(nfin - 1);
        int64_t lo = (int64_t)h;
        double  f  = h - (double)lo;

        if (dbl) {
            dres[k] = lo + 1 < nfin ? lerp_d(ddat[lo], ddat[lo + 1], f)
                                    : ddat[lo];
            continue;
        }
        res[k] = lo + 1 < nfin
               ? (float)((1.0 - f) * (double)data[lo]
                       + f         * (double)data[lo + 1])
               : data[lo];
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("quantile", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("quantile"), &a, 1, &e) != 0) {
        rc = gbcli_fail("quantile", &e);
        goto done;
    }
    oax.n     = npct;
    oax.d     = 1.0;
    oax.o     = 0.0;
    oax.label = "Quantile";
    oax.unit  = NULL;
    if (gb_axis_set(out, 1, oax, &e) != 0 ||
        (dbl && gb_format_set(out, GB_NATIVE_DOUBLE, &e) != 0)) {
        rc = gbcli_fail("quantile", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, dres, (size_t)npct, &e)
             : gb_write_floats(out, res, (size_t)npct, &e)) < 0) {
        rc = gbcli_fail("quantile", &e);
        goto done;
    }

done:
    free(data);
    free(res);
    free(ddat);
    free(dres);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("quantile", &e);
    gbcli_free(&a);
    return rc;
}
