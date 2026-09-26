/* the smooth tool: Triangle smoothing along any set of axes.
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

/* mirror an index into 0..n-1. the fold is about the half-sample
 * outside each end, so -1 maps to 0 and n maps to n-1; the mirrored
 * line repeats with period 2n, so an index any number of axis
 * lengths away lands in one step rather than one fold per length. */
static int reflect(int64_t i, int n)
{
    int64_t p = 2 * (int64_t)n;
    int64_t m = i % p;

    if (m < 0) m += p;
    return (int)(m < n ? m : p - 1 - m);
}

/* one triangle pass along the lines that start at base and step by
 * stride, reading from src and writing to dst. the lag is int64_t so
 * a rect near INT_MAX cannot wrap it. */
static void smooth_line(const float *src, float *dst, int64_t base,
                        int64_t stride, int n, int r, const double *w)
{
    int     i;
    int64_t l;

    for (i = 0; i < n; i++) {
        double acc = 0.0;

        for (l = -((int64_t)r - 1); l <= r - 1; l++)
            acc += w[l < 0 ? -l : l] *
                   (double)src[base + (int64_t)reflect(i + l, n) * stride];
        dst[base + (int64_t)i * stride] = (float)acc;
    }
}

int gb_tool_smooth(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *work = NULL;
    double   *w    = NULL;
    int       rect[GB_MAX_DIM + 1];
    int       n[GB_MAX_DIM + 1];
    int       nd, ax, rep, repeat, maxrect;
    int64_t   total;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("smooth"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("smooth", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("smooth"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("smooth %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("smooth"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("smooth", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr, "smooth: float data only; run dd first\n");
        rc = 1;
        goto done;
    }

    nd = gb_ndim(in);
    for (ax = nd + 1; ax <= GB_MAX_DIM; ax++) {
        char key[16];

        snprintf(key, sizeof key, "rect%d", ax);
        if (gbcli_has(&a, key)) {
            fprintf(stderr,
                    "smooth: axis %d outside the input's %d\n", ax, nd);
            rc = 1;
            goto done;
        }
    }

    maxrect = 1;
    for (ax = 1; ax <= nd; ax++) {
        char key[16];

        snprintf(key, sizeof key, "rect%d", ax);
        n[ax]    = gb_axis_get(in, ax).n;
        rect[ax] = gbcli_int(&a, key, 1);
        if (rect[ax] < 1) {
            fprintf(stderr, "smooth: %s=%d must be positive\n",
                    key, rect[ax]);
            rc = 1;
            goto done;
        }
        if (rect[ax] > maxrect) maxrect = rect[ax];
    }
    repeat = gbcli_int(&a, "repeat", 1);
    if (repeat < 1) {
        fprintf(stderr, "smooth: repeat=%d must be positive\n", repeat);
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        fprintf(stderr, "smooth: the input holds nothing to smooth\n");
        rc = 1;
        goto done;
    }
    data = malloc((size_t)total * sizeof *data);
    work = malloc((size_t)total * sizeof *work);
    w    = malloc((size_t)maxrect * sizeof *w);
    if (data == NULL || work == NULL || w == NULL) {
        fprintf(stderr, "smooth: out of memory\n");
        rc = 1;
        goto done;
    }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("smooth", &e); goto done; }
    if (got < (ssize_t)total) {
        fprintf(stderr, "smooth: the input ended early\n");
        rc = 1;
        goto done;
    }

    for (rep = 0; rep < repeat; rep++) {
        for (ax = 1; ax <= nd; ax++) {
            int64_t stride, nlines, line;
            int     r = rect[ax];
            int     l;

            if (r == 1) continue;

            for (l = 0; l < r; l++)
                w[l] = (double)(r - l) / ((double)r * (double)r);

            stride = 1;
            for (l = 1; l < ax; l++) stride *= n[l];
            nlines = total / n[ax];

            /* line k starts at the k-th position of the axes around
             * axis ax: the slow part jumps a whole block, the fast
             * part steps inside it. */
            for (line = 0; line < nlines; line++) {
                int64_t base = (line / stride) * stride * n[ax]
                             + (line % stride);

                smooth_line(data, work, base, stride, n[ax], r, w);
            }
            memcpy(data, work, (size_t)total * sizeof *data);
        }
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("smooth", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("smooth"), &a, 1, &e) != 0) {
        rc = gbcli_fail("smooth", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("smooth", &e);
        goto done;
    }
    if (gb_write_floats(out, data, (size_t)total, &e) < 0) {
        rc = gbcli_fail("smooth", &e);
        goto done;
    }

done:
    free(data);
    free(work);
    free(w);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("smooth", &e);
    gbcli_free(&a);
    return rc;
}
