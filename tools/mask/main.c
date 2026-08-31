/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <stdio.h>
#include <stdlib.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define CHUNK 65536

static const char *summary =
    "One where a value is inside the bounds, zero outside.";

static void usage(void)
{
    gbcli_usage_head("mask", summary);
    fprintf(stderr,
            "usage: mask min=0 [max=1] in.rsf out.rsf\n"
            "       mask max=0.5 < in.rsf > out.rsf\n"
            "\n"
            "  min=          lowest value inside, inclusive\n"
            "  max=          highest value inside, inclusive\n"
            "  --help        this text\n"
            "\n"
            "The output is int data, one per element inside the bounds\n"
            "and zero per element outside; at least one bound must be\n"
            "given. Float data only; run dd first for anything else.\n");
}

int gb_tool_mask(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in  = NULL;
    gb_file  *out = NULL;
    float    *buf = NULL;
    int32_t  *msk = NULL;
    double    lo, hi;
    int       has_lo, has_hi;
    ssize_t   got, i;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("mask"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("mask", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("mask"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("mask %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        usage();
        if (a.help) gbcli_usage_tail(gb_tool_find("mask"));
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    has_lo = gbcli_has(&a, "min");
    has_hi = gbcli_has(&a, "max");
    lo     = gbcli_float(&a, "min", 0.0);
    hi     = gbcli_float(&a, "max", 0.0);
    if (!has_lo && !has_hi) {
        fprintf(stderr, "mask: at least one of min= and max=\n");
        gbcli_free(&a);
        return 1;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("mask", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr, "mask: float data only; run dd first\n");
        rc = 1;
        goto done;
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("mask", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("mask"), &a, 1, &e) != 0) {
        rc = gbcli_fail("mask", &e);
        goto done;
    }
    if (gb_copy_meta_except_format(in, out, &e) != 0) {
        rc = gbcli_fail("mask", &e);
        goto done;
    }
    if (gb_format_set(out, GB_NATIVE_INT, &e) != 0) {
        rc = gbcli_fail("mask", &e);
        goto done;
    }

    buf = malloc(CHUNK * sizeof *buf);
    msk = malloc(CHUNK * sizeof *msk);
    if (buf == NULL || msk == NULL) {
        fprintf(stderr, "mask: out of memory\n");
        rc = 1;
        goto done;
    }

    for (;;) {
        got = gb_read_floats(in, buf, CHUNK, &e);
        if (got < 0)  { rc = gbcli_fail("mask", &e); goto done; }
        if (got == 0) break;
        for (i = 0; i < got; i++) {
            double v = (double)buf[i];

            msk[i] = (!has_lo || v >= lo) && (!has_hi || v <= hi);
        }
        if (gb_write_ints(out, msk, (size_t)got, &e) < 0) {
            rc = gbcli_fail("mask", &e);
            goto done;
        }
    }

done:
    free(buf);
    free(msk);
    gb_close(in, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("mask", &e);
    gbcli_free(&a);
    return rc;
}
