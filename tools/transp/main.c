/* the transp tool: Swap two axes of a hypercube.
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
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

int gb_tool_transp(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in  = NULL;
    gb_file       *out = NULL;
    unsigned char *src = NULL;
    unsigned char *dst = NULL;
    gb_axis        oax[GB_MAX_DIM + 1];
    int            n[GB_MAX_DIM + 1];
    int            plane, pa, pb, nd, ax, ascii;
    size_t         esize;
    int64_t        total, t;
    int64_t        istride[GB_MAX_DIM + 1];
    ssize_t        got;
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("transp"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("transp", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("transp"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("transp %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("transp"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    plane = gbcli_int(&a, "plane", 12);
    pa    = plane / 10;
    pb    = plane % 10;
    if (pa < 1 || pa > GB_MAX_DIM || pb < 1 || pb > GB_MAX_DIM ||
        pa == pb || plane > 99) {
        fprintf(stderr, "transp: plane=%d is not two distinct axes\n",
                plane);
        gbcli_free(&a);
        return 1;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("transp", &e); goto done; }

    nd = gb_ndim(in);
    if (pa > nd || pb > nd) nd = pa > pb ? pa : pb;

    for (ax = 1; ax <= nd; ax++) {
        if (ax <= gb_ndim(in)) {
            oax[ax] = gb_axis_get(in, ax);
        } else {
            oax[ax].n     = 1;
            oax[ax].d     = 1.0;
            oax[ax].o     = 0.0;
            oax[ax].label = NULL;
            oax[ax].unit  = NULL;
        }
        n[ax] = oax[ax].n;
    }

    ascii = gb_format_get(in) == GB_ASCII_FLOAT;
    esize = ascii ? sizeof(float) : gb_esize(in);
    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / esize) {
        fprintf(stderr, "transp: the input holds nothing to move\n");
        rc = 1;
        goto done;
    }
    src = malloc((size_t)total * esize);
    dst = malloc((size_t)total * esize);
    if (src == NULL || dst == NULL) {
        fprintf(stderr, "transp: out of memory\n");
        rc = 1;
        goto done;
    }

    if (ascii)
        got = gb_read_floats(in, (float *)(void *)src, (size_t)total, &e);
    else
        got = gb_read_raw(in, src, (size_t)total * esize, &e);
    if (got < 0) { rc = gbcli_fail("transp", &e); goto done; }
    if ((ascii && got < (ssize_t)total) ||
        (!ascii && (size_t)got < (size_t)total * esize)) {
        fprintf(stderr, "transp: the input ended early\n");
        rc = 1;
        goto done;
    }

    /* input strides in the input's own order, then the two axes trade
     * descriptors; walking the output in order while stepping the
     * input by the swapped strides is the whole transpose. */
    istride[1] = 1;
    for (ax = 2; ax <= nd; ax++) istride[ax] = istride[ax - 1] * n[ax - 1];
    {
        int64_t tmp = istride[pa];
        gb_axis tax = oax[pa];

        istride[pa] = istride[pb];
        istride[pb] = tmp;
        oax[pa]     = oax[pb];
        oax[pb]     = tax;
        n[pa]       = oax[pa].n;
        n[pb]       = oax[pb].n;
    }

    for (t = 0; t < total; t++) {
        int64_t rest = t;
        int64_t sidx = 0;

        for (ax = 1; ax <= nd; ax++) {
            sidx += (rest % n[ax]) * istride[ax];
            rest /= n[ax];
        }
        memcpy(dst + (size_t)t * esize,
               src + (size_t)sidx * esize, esize);
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("transp", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("transp"), &a, 1, &e) != 0) {
        rc = gbcli_fail("transp", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("transp", &e);
        goto done;
    }
    for (ax = 1; ax <= nd; ax++)
        if (gb_axis_set(out, ax, oax[ax], &e) != 0) {
            rc = gbcli_fail("transp", &e);
            goto done;
        }

    if (ascii)
        got = gb_write_floats(out, (const float *)(const void *)dst,
                              (size_t)total, &e);
    else
        got = gb_write_raw(out, dst, (size_t)total * esize, &e);
    if (got < 0) { rc = gbcli_fail("transp", &e); goto done; }

done:
    free(src);
    free(dst);
    gb_close(in, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("transp", &e);
    gbcli_free(&a);
    return rc;
}
