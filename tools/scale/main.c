/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define CHUNK 65536

static const char *summary =
    "Multiply by a constant, or normalize blockwise.";

static void usage(void)
{
    gbcli_usage_head("scale", summary);
    fprintf(stderr,
            "usage: scale dscale=2 in.rsf out.rsf\n"
            "       scale axis=2 < in.rsf > out.rsf\n"
            "\n"
            "  dscale=1      multiply every value by this\n"
            "  rscale=1      the same, in the older spelling\n"
            "  axis=         normalize instead: each block of the first\n"
            "                axis..axis axes is divided by its own\n"
            "                largest magnitude\n"
            "  --help        this text\n"
            "\n"
            "One or the other: a constant and a normalization together\n"
            "are refused. An all-zero block stays zero. Float data only;\n"
            "run dd first for anything else.\n");
}

int gb_tool_scale(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in  = NULL;
    gb_file  *out = NULL;
    float    *buf = NULL;
    double    factor;
    int       axis, nd, ax;
    int64_t   block, nblocks, t, i;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("scale"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("scale", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("scale"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("scale %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        usage();
        if (a.help) gbcli_usage_tail(gb_tool_find("scale"));
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    axis   = gbcli_int(&a, "axis", 0);
    factor = gbcli_float(&a, "dscale", gbcli_float(&a, "rscale", 1.0));
    if (axis != 0 &&
        (gbcli_has(&a, "dscale") || gbcli_has(&a, "rscale"))) {
        fprintf(stderr,
                "scale: a constant and a normalization together; "
                "pick one\n");
        gbcli_free(&a);
        return 1;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("scale", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr, "scale: float data only; run dd first\n");
        rc = 1;
        goto done;
    }

    nd = gb_ndim(in);
    if (axis < 0 || axis > nd) {
        fprintf(stderr, "scale: axis=%d outside the input's %d\n",
                axis, nd);
        rc = 1;
        goto done;
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("scale", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("scale"), &a, 1, &e) != 0) {
        rc = gbcli_fail("scale", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("scale", &e);
        goto done;
    }

    if (axis == 0) {
        /* one pass, a chunk at a time. */
        buf = malloc(CHUNK * sizeof *buf);
        if (buf == NULL) {
            fprintf(stderr, "scale: out of memory\n");
            rc = 1;
            goto done;
        }
        for (;;) {
            got = gb_read_floats(in, buf, CHUNK, &e);
            if (got < 0)  { rc = gbcli_fail("scale", &e); goto done; }
            if (got == 0) break;
            for (i = 0; i < got; i++)
                buf[i] = (float)(factor * (double)buf[i]);
            if (gb_write_floats(out, buf, (size_t)got, &e) < 0) {
                rc = gbcli_fail("scale", &e);
                goto done;
            }
        }
        goto done;
    }

    /* a block is everything on axes 1..axis; each is normalized by
     * its own largest magnitude, found before any of it is written. */
    block = 1;
    for (ax = 1; ax <= axis; ax++) block *= gb_axis_get(in, ax).n;
    nblocks = gb_size(in) / block;

    if ((uint64_t)block > SIZE_MAX / sizeof *buf) {
        fprintf(stderr, "scale: block too large\n");
        rc = 1;
        goto done;
    }
    buf = malloc((size_t)block * sizeof *buf);
    if (buf == NULL) {
        fprintf(stderr, "scale: out of memory\n");
        rc = 1;
        goto done;
    }

    for (t = 0; t < nblocks; t++) {
        double top = 0.0;

        got = gb_read_floats(in, buf, (size_t)block, &e);
        if (got < 0) { rc = gbcli_fail("scale", &e); goto done; }
        if (got < (ssize_t)block) {
            fprintf(stderr, "scale: the input ended early\n");
            rc = 1;
            goto done;
        }
        for (i = 0; i < block; i++)
            if (fabs((double)buf[i]) > top) top = fabs((double)buf[i]);
        if (top > 0.0)
            for (i = 0; i < block; i++)
                buf[i] = (float)((double)buf[i] / top);
        if (gb_write_floats(out, buf, (size_t)block, &e) < 0) {
            rc = gbcli_fail("scale", &e);
            goto done;
        }
    }

done:
    free(buf);
    gb_close(in, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("scale", &e);
    gbcli_free(&a);
    return rc;
}
