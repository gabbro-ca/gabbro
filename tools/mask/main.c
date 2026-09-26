/* the mask tool: One where a value is inside the bounds, zero outside.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated September 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <stdio.h>
#include <stdlib.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define CHUNK 65536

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

    /* the count is the header's, not the stream's: a pipe cannot be
     * measured at open, so a short stream and a long one are both
     * found here, and neither is masked under the declared shape. */
    left = gb_size(in);
    while (left > 0) {
        size_t want = left > CHUNK ? CHUNK : (size_t)left;

        got = gb_read_floats(in, buf, want, &e);
        if (got < 0) { rc = gbcli_fail("mask", &e); goto done; }
        if ((size_t)got < want) {
            fprintf(stderr, "mask: the input ended early\n");
            rc = 1;
            goto done;
        }
        for (i = 0; i < got; i++) {
            double v = (double)buf[i];

            msk[i] = (!has_lo || v >= lo) && (!has_hi || v <= hi);
        }
        if (gb_write_ints(out, msk, (size_t)got, &e) < 0) {
            rc = gbcli_fail("mask", &e);
            goto done;
        }
        left -= got;
    }
    got = gb_read_floats(in, buf, 1, &e);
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
