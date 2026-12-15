/* the mask tool: One where a value is inside the bounds, zero outside.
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
#include <float.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "tools.h"

#define CHUNK 65536

int gb_tool_mask(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in  = NULL;
    gb_file  *out = NULL;
    double   *buf = NULL;
    int32_t  *msk = NULL;
    double    lo, hi;
    int       has_lo, has_hi;
    int64_t   left;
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
        gbcli_usage(gb_tool_find("mask"), a.help);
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

    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type("mask", in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    /* a bound is compared in the input's own type (issue #485): on
     * float data it is rounded to float first, so max=0.1 keeps a
     * sample written as 0.1. a bound past the largest float is left
     * as given, so a finite bound stays finite. */
    if (gb_real_kind(in) == GB_REAL_FLOAT) {
        if (fabs(lo) <= FLT_MAX) lo = (double)(float)lo;
        if (fabs(hi) <= FLT_MAX) hi = (double)(float)hi;
    }

    out = gbcli_open_output(&a, 1, &e);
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

    /* the count is the header's, not the stream's: a pipe cannot be
     * measured at open, so a short stream and a long one are both
     * found here, and neither is masked under the declared shape. */
    left = gb_size(in);
    while (left > 0) {
        size_t want = left > CHUNK ? CHUNK : (size_t)left;

        got = gb_read_reals(in, buf, want, &e);
        if (got < 0) { rc = gbcli_fail("mask", &e); goto done; }
        if ((size_t)got < want) {
            fprintf(stderr, "mask: the input ended early\n");
            rc = 1;
            goto done;
        }
        for (i = 0; i < got; i++) {
            double v = buf[i];

            msk[i] = (!has_lo || v >= lo) && (!has_hi || v <= hi);
        }
        if (gb_write_ints(out, msk, (size_t)got, &e) < 0) {
            rc = gbcli_fail("mask", &e);
            goto done;
        }
        left -= got;
    }
    got = gb_read_reals(in, buf, 1, &e);
    if (got < 0) { rc = gbcli_fail("mask", &e); goto done; }
    if (got > 0) {
        fprintf(stderr, "mask: the input holds more than the header declares\n");
        rc = 1;
        goto done;
    }

done:
    free(buf);
    free(msk);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("mask", &e);
    gbcli_free(&a);
    return rc;
}
