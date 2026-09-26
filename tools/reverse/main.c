/* the reverse tool: Reverse one or more axes.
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

#include "fmt.h"
#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

int gb_tool_reverse(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in  = NULL;
    gb_file       *out = NULL;
    unsigned char *src = NULL;
    unsigned char *dst = NULL;
    int            n[GB_MAX_DIM + 1];
    int            flip[GB_MAX_DIM + 1];
    int            nd, ax, which, opt, ascii;
    size_t         esize;
    int64_t        total, t;
    ssize_t        got;
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("reverse"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("reverse", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("reverse"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("reverse %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("reverse"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("reverse", &e); goto done; }

    nd    = gb_ndim(in);
    which = gbcli_int(&a, "which", 1);
    opt   = gbcli_bool(&a, "opt", 1);
    if (which < 0 || which >= (1 << nd)) {
        fprintf(stderr,
                "reverse: which=%d names an axis outside the input's %d\n",
                which, nd);
        rc = 1;
        goto done;
    }
    for (ax = 1; ax <= nd; ax++) {
        n[ax]    = gb_axis_get(in, ax).n;
        flip[ax] = (which >> (ax - 1)) & 1;
    }

    ascii = gb_format_get(in) == GB_ASCII_FLOAT;
    esize = ascii ? sizeof(float) : gb_esize(in);
    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / esize) {
        fprintf(stderr, "reverse: the input holds nothing to flip\n");
        rc = 1;
        goto done;
    }
    src = malloc((size_t)total * esize);
    dst = malloc((size_t)total * esize);
    if (src == NULL || dst == NULL) {
        fprintf(stderr, "reverse: out of memory\n");
        rc = 1;
        goto done;
    }

    if (ascii)
        got = gb_read_floats(in, (float *)(void *)src, (size_t)total, &e);
    else
        got = gb_read_raw(in, src, (size_t)total * esize, &e);
    if (got < 0) { rc = gbcli_fail("reverse", &e); goto done; }
    if ((ascii && got < (ssize_t)total) ||
        (!ascii && (size_t)got < (size_t)total * esize)) {
        fprintf(stderr, "reverse: the input ended early\n");
        rc = 1;
        goto done;
    }

    for (t = 0; t < total; t++) {
        int64_t rest   = t;
        int64_t sidx   = 0;
        int64_t stride = 1;

        for (ax = 1; ax <= nd; ax++) {
            int idx = (int)(rest % n[ax]);

            rest /= n[ax];
            if (flip[ax]) idx = n[ax] - 1 - idx;
            sidx   += (int64_t)idx * stride;
            stride *= n[ax];
        }
        memcpy(dst + (size_t)t * esize,
               src + (size_t)sidx * esize, esize);
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("reverse", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("reverse"), &a, 1, &e) != 0) {
        rc = gbcli_fail("reverse", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("reverse", &e);
        goto done;
    }
    if (opt)
        for (ax = 1; ax <= nd; ax++) {
            gb_axis oax = gb_axis_get(in, ax);

            if (!flip[ax]) continue;
            oax.o  = gb_snap(oax.o + (double)(oax.n - 1) * oax.d);
            oax.d  = -oax.d;
            if (gb_axis_set(out, ax, oax, &e) != 0) {
                rc = gbcli_fail("reverse", &e);
                goto done;
            }
        }

    if (ascii)
        got = gb_write_floats(out, (const float *)(const void *)dst,
                              (size_t)total, &e);
    else
        got = gb_write_raw(out, dst, (size_t)total * esize, &e);
    if (got < 0) { rc = gbcli_fail("reverse", &e); goto done; }

done:
    free(src);
    free(dst);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("reverse", &e);
    gbcli_free(&a);
    return rc;
}
