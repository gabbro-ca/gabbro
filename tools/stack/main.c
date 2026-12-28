/* the stack tool: Collapse an axis to one sample.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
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

#include "carry.h"
#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "tools.h"

enum { ST_MEAN, ST_SUM, ST_RMS, ST_MIN, ST_MAX, ST_PROD, ST_MEDIAN, ST_ARGMAX, ST_ARGMIN };

static int cmp_double(const void *pa, const void *pb)
{
    double a = *(const double *)pa, b = *(const double *)pb;

    return a < b ? -1 : a > b ? 1 : 0;
}

/* 1 for a row name key<k> (digits, no leading zero), else 0. */
static int row_key(const char *key)
{
    int k;

    return strncmp(key, "key", 3) == 0 && key[3] >= '1' && key[3] <= '9' &&
           gb_parse_int(key + 3, &k);
}

/* gb_copy_meta, less the row names key1..keyN when drop is set and the
 * header has them: they name the rows of axis 1, which a stack along
 * it collapses (issue #155). the other keys keep their order. */
static int copy_meta(const gb_file *in, gb_file *out, int drop, gb_error *e)
{
    int k, named = 0;

    for (k = 0; drop && k < gb_key_count(in) && !named; k++)
        named = row_key(gb_key_at(in, k));
    if (!named) return gb_copy_meta(in, out, e);
    if (gb_format_set(out, gb_format_get(in), e) != 0 ||
        gb_copy_meta_skip(in, out, "key", e) != 0) return -1;
    for (k = 0; k < gb_key_count(in); k++) {
        const char *key = gb_key_at(in, k);
        const char *val;

        if (strncmp(key, "key", 3) != 0 || row_key(key)) continue;
        if (gb_get_string(in, key, &val) &&
            gb_put_carried(out, key, val, in, key, e) != 0)
            return -1;
    }
    return 0;
}

/* the median of the na values at stride inner from v (a float input)
 * or dv (a double one), over every value or (live) the nonzero ones:
 * nan when any taken is nan, as a mean would be; the middle two
 * averaged for an even count; 0 when nothing is taken. */
static double median_at(const float *v, const double *dv, int na,
                        int64_t inner, int live, double *tmp)
{
    int k, m = 0;

    for (k = 0; k < na; k++) {
        double x = dv != NULL ? dv[(int64_t)k * inner]
                              : (double)v[(int64_t)k * inner];

        if (isnan(x)) return NAN;
        if (live && x == 0.0) continue;
        tmp[m++] = x;
    }
    if (m == 0) return 0.0;
    qsort(tmp, (size_t)m, sizeof *tmp, cmp_double);
    if (m % 2 == 1) return tmp[m / 2];
    return 0.5 * (tmp[m / 2 - 1] + tmp[m / 2]);
}

int gb_tool_stack(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in   = NULL;
    gb_file    *out  = NULL;
    float      *buf  = NULL;
    float      *all  = NULL;    /* median: the na blocks of one outer index */
    double     *dbuf = NULL;    /* a double input's buf and all */
    double     *dall = NULL;
    double     *acc  = NULL;
    double     *tmp  = NULL;
    int64_t    *cnt  = NULL;    /* count=live: the live samples, per position */
    int64_t    *arg  = NULL;    /* argmax, argmin: the index of the best so far */
    gb_axis     sax;
    const char *ops, *cnts;
    int         op, live, axis, nd, ax, na, k, dbl;
    int64_t     inner, outer, t, i;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("stack"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("stack", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("stack"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("stack %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("stack"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    ops = gbcli_str(&a, "op", "mean");
    if (strcmp(ops, "mean") == 0)      op = ST_MEAN;
    else if (strcmp(ops, "sum") == 0)  op = ST_SUM;
    else if (strcmp(ops, "rms") == 0)  op = ST_RMS;
    else if (strcmp(ops, "min") == 0)  op = ST_MIN;
    else if (strcmp(ops, "max") == 0)  op = ST_MAX;
    else if (strcmp(ops, "prod") == 0) op = ST_PROD;
    else if (strcmp(ops, "median") == 0) op = ST_MEDIAN;
    else if (strcmp(ops, "argmax") == 0) op = ST_ARGMAX;
    else if (strcmp(ops, "argmin") == 0) op = ST_ARGMIN;
    else {
        fprintf(stderr, "stack: no op named '%s'\n", ops);
        gbcli_free(&a);
        return 1;
    }
    cnts = gbcli_str(&a, "count", "all");
    if (strcmp(cnts, "all") == 0)       live = 0;
    else if (strcmp(cnts, "live") == 0) live = 1;
    else {
        fprintf(stderr, "stack: count=%s is not all or live\n", cnts);
        gbcli_free(&a);
        return 1;
    }
    if (live && op != ST_MEAN && op != ST_RMS && op != ST_MEDIAN) {
        fprintf(stderr, "stack: count=live changes mean, rms, and median "
                "only; op=%s takes every sample\n", ops);
        gbcli_free(&a);
        return 1;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("stack", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type("stack", in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    nd   = gb_ndim(in);
    axis = gbcli_int(&a, "axis", 2);
    if (axis < 1 || axis > nd) {
        fprintf(stderr, "stack: axis=%d outside the input's %d\n",
                axis, nd);
        rc = 1;
        goto done;
    }
    na  = gb_axis_get(in, axis).n;
    sax = gb_axis_get(in, axis);
    if (na == 0) {
        fprintf(stderr, "stack: axis %d holds no samples to stack\n", axis);
        rc = 1;
        goto done;
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("stack", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("stack"), &a, 1, &e) != 0) {
        rc = gbcli_fail("stack", &e);
        goto done;
    }
    if (copy_meta(in, out, axis == 1, &e) != 0) {
        rc = gbcli_fail("stack", &e);
        goto done;
    }
    {
        gb_axis oax = gb_axis_get(in, axis);

        oax.n = 1;
        if (gb_axis_set(out, axis, oax, &e) != 0) {
            rc = gbcli_fail("stack", &e);
            goto done;
        }
    }

    inner = 1;
    for (ax = 1; ax < axis; ax++) inner *= gb_axis_get(in, ax).n;
    outer = 1;
    for (ax = axis + 1; ax <= nd; ax++) outer *= gb_axis_get(in, ax).n;

    if ((uint64_t)inner > SIZE_MAX / sizeof *acc ||
        (op == ST_MEDIAN &&
         (uint64_t)inner > SIZE_MAX / (dbl ? sizeof *dall : sizeof *all) /
                           (uint64_t)na)) {
        fprintf(stderr, "stack: block too large\n");
        rc = 1;
        goto done;
    }
    /* a float input keeps its float blocks; a double one holds them
     * as double */
    if (dbl) dbuf = malloc((size_t)inner * sizeof *dbuf);
    else     buf  = malloc((size_t)inner * sizeof *buf);
    acc = malloc((size_t)inner * sizeof *acc);
    cnt = calloc((size_t)inner, sizeof *cnt);
    arg = calloc((size_t)inner, sizeof *arg);
    if (op == ST_MEDIAN) {
        if (dbl) dall = malloc((size_t)inner * (size_t)na * sizeof *dall);
        else     all  = malloc((size_t)inner * (size_t)na * sizeof *all);
        tmp = malloc((size_t)na * sizeof *tmp);
    }
    if ((buf == NULL && dbuf == NULL) || acc == NULL || cnt == NULL || arg == NULL ||
        (op == ST_MEDIAN && ((all == NULL && dall == NULL) || tmp == NULL))) {
        fprintf(stderr, "stack: out of memory\n");
        rc = 1;
        goto done;
    }

    for (t = 0; t < outer; t++) {
        for (k = 0; k < na; k++) {
            if (dbl)
                got = gb_read_reals(in, op == ST_MEDIAN
                                        ? dall + (int64_t)k * inner : dbuf,
                                    (size_t)inner, &e);
            else
                got = gb_read_floats(in, op == ST_MEDIAN
                                         ? all + (int64_t)k * inner : buf,
                                     (size_t)inner, &e);
            if (got < 0) { rc = gbcli_fail("stack", &e); goto done; }
            if (got < (ssize_t)inner) {
                fprintf(stderr, "stack: the input ended early\n");
                rc = 1;
                goto done;
            }
            if (op == ST_MEDIAN) continue;
            for (i = 0; i < inner; i++) {
                double v = dbl ? dbuf[i] : (double)buf[i];

                if (k == 0) cnt[i] = 0;
                if (v != 0.0) cnt[i]++;
                if (k == 0) {
                    acc[i] = op == ST_RMS ? v * v : v;
                    arg[i] = 0;
                } else if (op == ST_ARGMAX || op == ST_ARGMIN) {
                    /* the first of equal values; a nan anywhere along
                     * the axis gives nan, as max and min do */
                    if (isnan(acc[i])) continue;
                    if (isnan(v)) acc[i] = v;
                    else if (op == ST_ARGMAX ? v > acc[i] : v < acc[i]) {
                        acc[i] = v;
                        arg[i] = k;
                    }
                } else if (op == ST_MIN) {
                    if (v < acc[i] || isnan(v)) acc[i] = v;
                } else if (op == ST_MAX) {
                    if (v > acc[i] || isnan(v)) acc[i] = v;
                } else if (op == ST_PROD) {
                    acc[i] *= v;
                } else {
                    acc[i] += op == ST_RMS ? v * v : v;
                }
            }
        }
        for (i = 0; i < inner; i++) {
            double v = acc[i];
            double n = live ? (double)cnt[i] : (double)na;

            if (op == ST_MEDIAN)
                v = median_at(dbl ? NULL : all + i, dbl ? dall + i : NULL,
                              na, inner, live, tmp);
            else if (op == ST_ARGMAX || op == ST_ARGMIN)
                v = isnan(v) ? v : gb_snap(sax.o + (double)arg[i] * sax.d);
            else if ((op == ST_MEAN || op == ST_RMS) && n == 0.0)
                v = 0.0;
            else if (op == ST_MEAN)
                v /= n;
            else if (op == ST_RMS)
                v = sqrt(v / n);
            if (dbl) dbuf[i] = v;
            else     buf[i]  = (float)v;
        }
        if ((dbl ? gb_write_reals(out, dbuf, (size_t)inner, &e)
                 : gb_write_floats(out, buf, (size_t)inner, &e)) < 0) {
            rc = gbcli_fail("stack", &e);
            goto done;
        }
    }

done:
    free(buf);
    free(all);
    free(dbuf);
    free(dall);
    free(acc);
    free(tmp);
    free(cnt);
    free(arg);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("stack", &e);
    gbcli_free(&a);
    return rc;
}
