/* the rotate tool: Rotate axes cyclically.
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

int gb_tool_rotate(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in  = NULL;
    gb_file       *out = NULL;
    unsigned char *src = NULL;
    unsigned char *dst = NULL;
    int            n[GB_MAX_DIM + 1];
    int            rot[GB_MAX_DIM + 1];
    int            nd, ax, ascii;
    size_t         esize;
    int64_t        total, t;
    ssize_t        got;
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("rotate"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("rotate", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("rotate"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("rotate %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("rotate"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("rotate", &e); goto done; }

    nd = gb_ndim(in);
    for (ax = nd + 1; ax <= GB_MAX_DIM; ax++) {
        char key[16];

        snprintf(key, sizeof key, "rot%d", ax);
        if (gbcli_has(&a, key)) {
            fprintf(stderr,
                    "rotate: axis %d outside the input's %d\n", ax, nd);
            rc = 1;
            goto done;
        }
    }
    ascii = gb_format_get(in) == GB_ASCII_FLOAT;
    esize = ascii ? sizeof(float) : gb_esize(in);
    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / esize) {
        fprintf(stderr, "rotate: the input holds nothing to rotate\n");
        rc = 1;
        goto done;
    }

    for (ax = 1; ax <= nd; ax++) {
        char key[16];

        snprintf(key, sizeof key, "rot%d", ax);
        n[ax]   = gb_axis_get(in, ax).n;
        rot[ax] = gbcli_int(&a, key, 0) % n[ax];
        if (rot[ax] < 0) rot[ax] += n[ax];
    }

    src = malloc((size_t)total * esize);
    dst = malloc((size_t)total * esize);
    if (src == NULL || dst == NULL) {
        fprintf(stderr, "rotate: out of memory\n");
        rc = 1;
        goto done;
    }

    if (ascii)
        got = gb_read_floats(in, (float *)(void *)src, (size_t)total, &e);
    else
        got = gb_read_raw(in, src, (size_t)total * esize, &e);
    if (got < 0) { rc = gbcli_fail("rotate", &e); goto done; }
    if ((ascii && got < (ssize_t)total) ||
        (!ascii && (size_t)got < (size_t)total * esize)) {
        fprintf(stderr, "rotate: the input ended early\n");
        rc = 1;
        goto done;
    }

    /* output position i came from i-rot, wrapped. */
    for (t = 0; t < total; t++) {
        int64_t rest   = t;
        int64_t sidx   = 0;
        int64_t stride = 1;

        for (ax = 1; ax <= nd; ax++) {
            int idx = (int)(rest % n[ax]) - rot[ax];

            rest /= n[ax];
            if (idx < 0) idx += n[ax];
            sidx   += (int64_t)idx * stride;
            stride *= n[ax];
        }
        memcpy(dst + (size_t)t * esize,
               src + (size_t)sidx * esize, esize);
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("rotate", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("rotate"), &a, 1, &e) != 0) {
        rc = gbcli_fail("rotate", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("rotate", &e);
        goto done;
    }
    if (ascii)
        got = gb_write_floats(out, (const float *)(const void *)dst,
                              (size_t)total, &e);
    else
        got = gb_write_raw(out, dst, (size_t)total * esize, &e);
    if (got < 0) { rc = gbcli_fail("rotate", &e); goto done; }

done:
    free(src);
    free(dst);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("rotate", &e);
    gbcli_free(&a);
    return rc;
}
