/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

static const char *summary = "Sort the values of a file.";

static void usage(void)
{
    gbcli_usage_head("sort", summary);
    fprintf(stderr,
            "usage: sort [order=desc] in.rsf out.rsf\n"
            "       sort order=asc absolute=n < in.rsf > out.rsf\n"
            "\n"
            "  order=desc    desc or asc\n"
            "  absolute=y    sort and write magnitudes; absolute=n\n"
            "                keeps the signed values\n"
            "  --help        this text\n"
            "\n"
            "The whole file sorts as one sequence and refills the same\n"
            "shape, which is what picking a threshold or a quantile\n"
            "wants. Float data only; run dd first for anything else.\n");
}

static int cmp_asc(const void *pa, const void *pb)
{
    float x = *(const float *)pa;
    float y = *(const float *)pb;

    return (x > y) - (x < y);
}

static int cmp_desc(const void *pa, const void *pb)
{
    return cmp_asc(pb, pa);
}

int gb_tool_sort(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in  = NULL;
    gb_file    *out = NULL;
    float      *buf = NULL;
    const char *order;
    int         desc, absolute;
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
        usage();
        if (a.help) gbcli_usage_tail(gb_tool_find("sort"));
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

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr, "sort: float data only; run dd first\n");
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof *buf) {
        fprintf(stderr, "sort: the input holds nothing to sort\n");
        rc = 1;
        goto done;
    }
    buf = malloc((size_t)total * sizeof *buf);
    if (buf == NULL) {
        fprintf(stderr, "sort: out of memory\n");
        rc = 1;
        goto done;
    }
    got = gb_read_floats(in, buf, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("sort", &e); goto done; }
    if (got < (ssize_t)total) {
        fprintf(stderr, "sort: the input ended early\n");
        rc = 1;
        goto done;
    }

    if (absolute)
        for (i = 0; i < total; i++) buf[i] = fabsf(buf[i]);
    qsort(buf, (size_t)total, sizeof *buf, desc ? cmp_desc : cmp_asc);

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("sort", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("sort"), &a, 1, &e) != 0) {
        rc = gbcli_fail("sort", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("sort", &e);
        goto done;
    }
    if (gb_write_floats(out, buf, (size_t)total, &e) < 0) {
        rc = gbcli_fail("sort", &e);
        goto done;
    }

done:
    free(buf);
    gb_close(in, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("sort", &e);
    gbcli_free(&a);
    return rc;
}
