/* the cat tool: Concatenate files along an axis.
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
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

int gb_tool_cat(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in[64] = { NULL };
    gb_file       *out = NULL;
    unsigned char *buf = NULL;
    int            nin = 0;
    int            i, ax, axis, nd;
    int            n[GB_MAX_DIM + 1];
    int            ascii;
    size_t         esize;
    int64_t        inner, outer, t, nsum;
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("cat"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("cat", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("cat"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("cat %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("cat"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    nin = gbcli_ninput(&a);
    if (nin > (int)(sizeof in / sizeof in[0])) {
        fprintf(stderr, "cat: more than %d inputs\n",
                (int)(sizeof in / sizeof in[0]));
        gbcli_free(&a);
        return 1;
    }
    if (nin < 1) {
        fprintf(stderr, "cat: nothing to concatenate\n");
        gbcli_free(&a);
        return 1;
    }
    for (i = 0; i < nin; i++) {
        in[i] = gb_open_read(gbcli_input(&a, i), &e);
        if (in[i] == NULL) { rc = gbcli_fail("cat", &e); goto done; }
    }

    /* the frame covers every input's axes, or an input with more of
     * them than the first would have its extra elements silently
     * never read; a missing higher axis counts as length one. */
    nd = gb_ndim(in[0]);
    for (i = 1; i < nin; i++)
        if (gb_ndim(in[i]) > nd) nd = gb_ndim(in[i]);
    axis = gbcli_int(&a, "axis", nd + 1);
    if (axis < 1 || axis > GB_MAX_DIM) {
        fprintf(stderr, "cat: axis=%d outside 1..%d\n", axis, GB_MAX_DIM);
        rc = 1;
        goto done;
    }
    if (axis > nd) nd = axis;

    for (ax = 1; ax <= nd; ax++)
        n[ax] = ax <= gb_ndim(in[0]) ? gb_axis_get(in[0], ax).n : 1;

    /* every input must agree everywhere but on the concatenated axis,
     * checked before the output exists. */
    nsum = 0;
    for (i = 0; i < nin; i++) {
        if (gb_format_get(in[i]) != gb_format_get(in[0])) {
            fprintf(stderr,
                    "cat: input %d has a different data format; "
                    "run dd first\n", i + 1);
            rc = 1;
            goto done;
        }
        for (ax = 1; ax <= nd; ax++) {
            int na = ax <= gb_ndim(in[i]) ? gb_axis_get(in[i], ax).n : 1;

            if (ax == axis) { nsum += na; continue; }
            if (na != n[ax]) {
                fprintf(stderr,
                        "cat: input %d has n%d=%d, the first has %d\n",
                        i + 1, ax, na, n[ax]);
                rc = 1;
                goto done;
            }
        }
    }
    if (nsum > INT_MAX) {
        fprintf(stderr, "cat: axis %d would hold %lld samples, past the "
                "int limit\n", axis, (long long)nsum);
        rc = 1;
        goto done;
    }

    out = gb_open_write(gbcli_output(&a, -1), &e);
    if (out == NULL) { rc = gbcli_fail("cat", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("cat"), &a, gbcli_ninput(&a), &e) != 0) {
        rc = gbcli_fail("cat", &e);
        goto done;
    }
    if (gb_copy_meta(in[0], out, &e) != 0) {
        rc = gbcli_fail("cat", &e);
        goto done;
    }
    for (ax = 1; ax <= nd; ax++) {
        gb_axis oax;

        if (ax <= gb_ndim(in[0])) {
            oax = gb_axis_get(in[0], ax);
        } else {
            oax.n     = 1;
            oax.d     = 1.0;
            oax.o     = 0.0;
            oax.label = NULL;
            oax.unit  = NULL;
        }
        if (ax == axis) oax.n = (int)nsum;
        if (gb_axis_set(out, ax, oax, &e) != 0) {
            rc = gbcli_fail("cat", &e);
            goto done;
        }
    }

    /* one block is everything below the concatenated axis times that
     * input's own length along it; blocks rotate through the inputs
     * once per position of the axes above. */
    ascii = gb_format_get(in[0]) == GB_ASCII_FLOAT;
    esize = ascii ? sizeof(float) : gb_esize(in[0]);
    inner = 1;
    for (ax = 1; ax < axis; ax++) inner *= n[ax];
    outer = 1;
    for (ax = axis + 1; ax <= nd; ax++) outer *= n[ax];

    for (t = 0; t < outer; t++) {
        for (i = 0; i < nin; i++) {
            int     na = axis <= gb_ndim(in[i])
                         ? gb_axis_get(in[i], axis).n : 1;
            int64_t left = inner * na;

            while (left > 0) {
                size_t  want = left > 65536 ? 65536 : (size_t)left;
                ssize_t got;

                if (buf == NULL) {
                    buf = malloc(65536 * esize);
                    if (buf == NULL) {
                        fprintf(stderr, "cat: out of memory\n");
                        rc = 1;
                        goto done;
                    }
                }
                if (ascii)
                    got = gb_read_floats(in[i], (float *)(void *)buf,
                                         want, &e);
                else
                    got = gb_read_raw(in[i], buf, want * esize, &e);
                if (got < 0) { rc = gbcli_fail("cat", &e); goto done; }
                if (got == 0) {
                    fprintf(stderr, "cat: input %d ended early\n", i + 1);
                    rc = 1;
                    goto done;
                }
                if (ascii)
                    got = gb_write_floats(out, (const float *)(const void *)buf,
                                          (size_t)got, &e);
                else
                    got = gb_write_raw(out, buf, (size_t)got, &e);
                if (got < 0) { rc = gbcli_fail("cat", &e); goto done; }
                left -= ascii ? got : got / (ssize_t)esize;
            }
        }
    }

done:
    free(buf);
    for (i = 0; i < nin; i++) if (in[i] != NULL) gb_close(in[i], &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("cat", &e);
    gbcli_free(&a);
    return rc;
}
