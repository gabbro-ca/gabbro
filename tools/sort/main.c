/* the sort tool: Sort the values of a file.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "tools.h"

/* the comparators put every nan after every number in either order
 * (issue #482): a comparison with a nan is false both ways, which
 * gave qsort no order at all and left the numbers out of order. on
 * numbers they answer as (x > y) - (x < y) always did. */
static int cmp_asc(const void *pa, const void *pb)
{
    float x = *(const float *)pa;
    float y = *(const float *)pb;

    if (x != x || y != y) return (x != x) - (y != y);
    return (x > y) - (x < y);
}

static int cmp_desc(const void *pa, const void *pb)
{
    float x = *(const float *)pa;
    float y = *(const float *)pb;

    if (x != x || y != y) return (x != x) - (y != y);
    return (y > x) - (y < x);
}

static int cmp_asc_d(const void *pa, const void *pb)
{
    double x = *(const double *)pa;
    double y = *(const double *)pb;

    if (x != x || y != y) return (x != x) - (y != y);
    return (x > y) - (x < y);
}

static int cmp_desc_d(const void *pa, const void *pb)
{
    double x = *(const double *)pa;
    double y = *(const double *)pb;

    if (x != x || y != y) return (x != x) - (y != y);
    return (y > x) - (y < x);
}

int gb_tool_sort(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in  = NULL;
    gb_file    *out = NULL;
    float      *buf = NULL;
    double     *dbuf = NULL;    /* a double input's values */
    const char *order;
    int         desc, absolute, dbl;
    int64_t     total, i;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("sort"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("sort", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("sort"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("sort %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("sort"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    order = gbcli_str(&a, "order", "desc");
    if (strcmp(order, "desc") == 0)     desc = 1;
    else if (strcmp(order, "asc") == 0) desc = 0;
    else {
        fprintf(stderr, "sort: no order named '%s'\n", order);
        gbcli_free(&a);
        return 1;
    }
    absolute = gbcli_bool(&a, "absolute", 1);

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("sort", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type("sort", in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;

    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof *dbuf : sizeof *buf)) {
        fprintf(stderr, "sort: the input holds nothing to sort\n");
        rc = 1;
        goto done;
    }
    if (dbl) dbuf = malloc((size_t)total * sizeof *dbuf);
    else     buf  = malloc((size_t)total * sizeof *buf);
    if (buf == NULL && dbuf == NULL) {
        fprintf(stderr, "sort: out of memory\n");
        rc = 1;
        goto done;
    }
    got = dbl ? gb_read_reals(in, dbuf, (size_t)total, &e)
              : gb_read_floats(in, buf, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("sort", &e); goto done; }
    if (got < (ssize_t)total) {
        fprintf(stderr, "sort: the input ended early\n");
        rc = 1;
        goto done;
    }

    if (dbl) {
        if (absolute)
            for (i = 0; i < total; i++) dbuf[i] = fabs(dbuf[i]);
        qsort(dbuf, (size_t)total, sizeof *dbuf,
              desc ? cmp_desc_d : cmp_asc_d);
    } else {
        if (absolute)
            for (i = 0; i < total; i++) buf[i] = fabsf(buf[i]);
        qsort(buf, (size_t)total, sizeof *buf, desc ? cmp_desc : cmp_asc);
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("sort", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("sort"), &a, 1, &e) != 0) {
        rc = gbcli_fail("sort", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("sort", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, dbuf, (size_t)total, &e)
             : gb_write_floats(out, buf, (size_t)total, &e)) < 0) {
        rc = gbcli_fail("sort", &e);
        goto done;
    }

done:
    free(buf);
    free(dbuf);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("sort", &e);
    gbcli_free(&a);
    return rc;
}
