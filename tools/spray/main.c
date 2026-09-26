/* the spray tool: Replicate data along a new axis.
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

int gb_tool_spray(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in  = NULL;
    gb_file       *out = NULL;
    unsigned char *blk = NULL;
    int            axis, n, nd, ax, k, ascii;
    size_t         esize;
    int64_t        inner, outer, t;
    ssize_t        got;
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("spray"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("spray", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("spray"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("spray %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("spray"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    n = gbcli_int(&a, "n", 0);
    if (n < 1) {
        fprintf(stderr, "spray: n= must be a positive count\n");
        gbcli_free(&a);
        return 1;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("spray", &e); goto done; }

    nd   = gb_ndim(in);
    axis = gbcli_int(&a, "axis", 2);
    if (axis < 1 || axis > nd + 1 || axis > GB_MAX_DIM) {
        fprintf(stderr, "spray: axis=%d outside 1..%d\n",
                axis, nd + 1 < GB_MAX_DIM ? nd + 1 : GB_MAX_DIM);
        rc = 1;
        goto done;
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("spray", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("spray"), &a, 1, &e) != 0) {
        rc = gbcli_fail("spray", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("spray", &e);
        goto done;
    }
    for (ax = nd; ax >= axis; ax--) {
        if (gb_axis_set(out, ax + 1, gb_axis_get(in, ax), &e) != 0) {
            rc = gbcli_fail("spray", &e);
            goto done;
        }
    }
    {
        gb_axis nax;

        nax.n     = n;
        nax.d     = gbcli_float(&a, "d", 1.0);
        nax.o     = gbcli_float(&a, "o", 0.0);
        nax.label = gbcli_str(&a, "label", NULL);
        nax.unit  = gbcli_str(&a, "unit", NULL);
        if (gb_axis_set(out, axis, nax, &e) != 0) {
            rc = gbcli_fail("spray", &e);
            goto done;
        }
    }

    ascii = gb_format_get(in) == GB_ASCII_FLOAT;
    esize = ascii ? sizeof(float) : gb_esize(in);
    inner = 1;
    for (ax = 1; ax < axis; ax++) inner *= gb_axis_get(in, ax).n;
    outer = 1;
    for (ax = axis; ax <= nd; ax++) outer *= gb_axis_get(in, ax).n;

    if ((uint64_t)inner > SIZE_MAX / esize) {
        fprintf(stderr, "spray: block too large\n");
        rc = 1;
        goto done;
    }
    blk = malloc((size_t)inner * esize);
    if (blk == NULL) {
        fprintf(stderr, "spray: out of memory\n");
        rc = 1;
        goto done;
    }

    /* one block is everything below the new axis; each is written n
     * times before the next is read. */
    for (t = 0; t < outer; t++) {
        if (ascii)
            got = gb_read_floats(in, (float *)(void *)blk,
                                 (size_t)inner, &e);
        else
            got = gb_read_raw(in, blk, (size_t)inner * esize, &e);
        if (got < 0) { rc = gbcli_fail("spray", &e); goto done; }
        if ((ascii && got < (ssize_t)inner) ||
            (!ascii && (size_t)got < (size_t)inner * esize)) {
            fprintf(stderr, "spray: the input ended early\n");
            rc = 1;
            goto done;
        }
        for (k = 0; k < n; k++) {
            if (ascii)
                got = gb_write_floats(out,
                                      (const float *)(const void *)blk,
                                      (size_t)inner, &e);
            else
                got = gb_write_raw(out, blk, (size_t)inner * esize, &e);
            if (got < 0) { rc = gbcli_fail("spray", &e); goto done; }
        }
    }

done:
    free(blk);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("spray", &e);
    gbcli_free(&a);
    return rc;
}
