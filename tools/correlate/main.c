/* the correlate tool: Cross-correlate traces along axis 1 onto a lag axis.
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
    fprintf(stderr, "correlate: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* one trace of c(l) = sum over i of a(i + l) b(i), l from minlag to
 * maxlag, in double. */
static void corr_float(const float *pa, const float *pb, float *dst,
                       int na, int nb, int minlag, int maxlag)
{
    int i, l;

    for (l = minlag; l <= maxlag; l++) {
        double acc = 0.0;

        for (i = 0; i < nb; i++) {
            int j = i + l;

            if (j >= 0 && j < na)
                acc += (double)pa[j] * (double)pb[i];
        }
        dst[l - minlag] = (float)acc;
    }
}

/* the same for a double input, written without narrowing. */
static void corr_double(const double *pa, const double *pb, double *dst,
                        int na, int nb, int minlag, int maxlag)
{
    int i, l;

    for (l = minlag; l <= maxlag; l++) {
        double acc = 0.0;

        for (i = 0; i < nb; i++) {
            int j = i + l;

            if (j >= 0 && j < na)
                acc += pa[j] * pb[i];
        }
        dst[l - minlag] = acc;
    }
}

int gb_tool_correlate(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *fa   = NULL;
    gb_file  *fb   = NULL;
    gb_file  *out  = NULL;
    float    *da   = NULL;
    float    *db   = NULL;
    float    *res  = NULL;
    double   *dda  = NULL;      /* the inputs and output when double */
    double   *ddb  = NULL;
    double   *dres = NULL;
    gb_axis   axa, axb, oax;
    int64_t   total, ntr, tr;
    int       na, nb, minlag, maxlag, nlag, one_b, dbl, k, nd;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("correlate"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("correlate", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("correlate"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("correlate %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("correlate"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (gbcli_ninput(&a) < 2) {
        rc = fail_msg("two inputs to correlate");
        goto done;
    }

    fa = gb_open_read(gbcli_input(&a, 0), &e);
    if (fa == NULL) { rc = gbcli_fail("correlate", &e); goto done; }
    fb = gb_open_read(gbcli_input(&a, 1), &e);
    if (fb == NULL) { rc = gbcli_fail("correlate", &e); goto done; }

    if (gb_real_kind(fa) == GB_REAL_NONE || gb_real_kind(fb) == GB_REAL_NONE) {
        rc = gb_refuse_type("correlate",
                            gb_real_kind(fa) == GB_REAL_NONE ? fa : fb, NULL,
                            GB_REAL_TAKES);
        goto done;
    }
    /* either input double: both are held as double and the output is
     * double, a float input widened exactly */
    dbl = gb_real_kind(fa) == GB_REAL_DOUBLE ||
          gb_real_kind(fb) == GB_REAL_DOUBLE;

    axa = gb_axis_get(fa, 1);
    axb = gb_axis_get(fb, 1);
    na  = axa.n;
    nb  = axb.n;
    if (gb_ndim(fa) < 1 || na < 1) {
        rc = fail_msg("the first input has no axis 1 to correlate along");
        goto done;
    }
    if (!(axa.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1); "
                      "put d1= first");
        goto done;
    }
    if (axb.d != axa.d) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "correlate: the second input's d1=%s is not the "
                "first's d1=%s\n", num(b1, axb.d), num(b2, axa.d));
        rc = 1;
        goto done;
    }

    total = gb_size(fa);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof(double) : sizeof(float))) {
        rc = fail_msg("the first input holds nothing to correlate");
        goto done;
    }
    ntr   = total / na;
    one_b = gb_size(fb) == (int64_t)nb;
    /* pairwise: as many traces as the first, every axis but axis 1 the
     * same; axis 1 may differ in length */
    nd = gb_ndim(fa) > gb_ndim(fb) ? gb_ndim(fa) : gb_ndim(fb);
    for (k = 2; !one_b && k <= nd; k++) {
        int ka = k <= gb_ndim(fa) ? gb_axis_get(fa, k).n : 1;
        int kb = k <= gb_ndim(fb) ? gb_axis_get(fb, k).n : 1;

        if (ka != kb) {
            fprintf(stderr, "correlate: the second input must be one trace, or as many traces as "
                    "the first with every axis but axis 1 the same; its axis %d has %d samples "
                    "where the first's has %d\n", k, kb, ka);
            rc = 1;
            goto done;
        }
    }

    maxlag = gbcli_int(&a, "maxlag",
                       (na > nb ? na : nb) - 1);
    minlag = gbcli_int(&a, "minlag", -maxlag);
    if (!gbcli_has(&a, "minlag") && maxlag < 0) {
        fprintf(stderr, "correlate: maxlag=%d must not be negative\n",
                maxlag);
        rc = 1;
        goto done;
    }
    if (maxlag > (na > nb ? na : nb) - 1) {
        fprintf(stderr, "correlate: maxlag=%d is past any overlap of "
                "%d and %d samples\n", maxlag, na, nb);
        rc = 1;
        goto done;
    }
    if (minlag < -((na > nb ? na : nb) - 1)) {
        fprintf(stderr, "correlate: minlag=%d is past any overlap of "
                "%d and %d samples\n", minlag, na, nb);
        rc = 1;
        goto done;
    }
    if (minlag > maxlag) {
        fprintf(stderr, "correlate: minlag=%d is above maxlag=%d; the lags run from "
                "minlag= to maxlag=\n", minlag, maxlag);
        rc = 1;
        goto done;
    }
    nlag = maxlag - minlag + 1;

    if (dbl) {
        dda  = malloc((size_t)total * sizeof *dda);
        ddb  = malloc((size_t)gb_size(fb) * sizeof *ddb);
        dres = malloc((size_t)ntr * (size_t)nlag * sizeof *dres);
    } else {
        da   = malloc((size_t)total * sizeof *da);
        db   = malloc((size_t)gb_size(fb) * sizeof *db);
        res  = malloc((size_t)ntr * (size_t)nlag * sizeof *res);
    }
    if (dbl ? (dda == NULL || ddb == NULL || dres == NULL)
            : (da == NULL || db == NULL || res == NULL)) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = dbl ? gb_read_reals(fa, dda, (size_t)total, &e)
              : gb_read_floats(fa, da, (size_t)total, &e);
    if (got < (ssize_t)total) {
        rc = got < 0 ? gbcli_fail("correlate", &e)
                     : fail_msg("the first input ended early");
        goto done;
    }
    got = dbl ? gb_read_reals(fb, ddb, (size_t)gb_size(fb), &e)
              : gb_read_floats(fb, db, (size_t)gb_size(fb), &e);
    if (got < (ssize_t)gb_size(fb)) {
        rc = got < 0 ? gbcli_fail("correlate", &e)
                     : fail_msg("the second input ended early");
        goto done;
    }

    for (tr = 0; tr < ntr; tr++) {
        if (dbl)
            corr_double(dda + tr * na, one_b ? ddb : ddb + tr * nb,
                        dres + tr * nlag, na, nb, minlag, maxlag);
        else
            corr_float(da + tr * na, one_b ? db : db + tr * nb,
                       res + tr * nlag, na, nb, minlag, maxlag);
    }

    out = gbcli_open_output(&a, 2, &e);
    if (out == NULL) { rc = gbcli_fail("correlate", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("correlate"), &a, 2, &e) != 0) {
        rc = gbcli_fail("correlate", &e);
        goto done;
    }
    if (gb_copy_meta(fa, out, &e) != 0) {
        rc = gbcli_fail("correlate", &e);
        goto done;
    }
    if (dbl && gb_format_set(out, GB_NATIVE_DOUBLE, &e) != 0) {
        rc = gbcli_fail("correlate", &e);
        goto done;
    }
    oax       = axa;
    oax.n     = nlag;
    oax.o     = gb_snap(axa.o - axb.o + (double)minlag * axa.d);
    oax.label = "Lag";
    if (gb_axis_set(out, 1, oax, &e) != 0) {
        rc = gbcli_fail("correlate", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, dres, (size_t)ntr * (size_t)nlag, &e)
             : gb_write_floats(out, res, (size_t)ntr * (size_t)nlag, &e)) < 0) {
        rc = gbcli_fail("correlate", &e);
        goto done;
    }

done:
    free(da);
    free(db);
    free(res);
    free(dda);
    free(ddb);
    free(dres);
    gb_close(fa, &e);
    gb_close(fb, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("correlate", &e);
    gbcli_free(&a);
    return rc;
}
