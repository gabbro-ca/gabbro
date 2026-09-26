/* the agc tool: Automatic gain control: divide by the rms in a sliding window.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, September 2026.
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
 * Provenance: original work.
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

/* replace the values along one line by their clipped box sums: out[i]
 * is the sum over max(0,i-r+1)..min(n-1,i+r-1), via a prefix sum. */
static void box_line(double *v, int64_t base, int64_t stride, int n,
                     int r, double *pfx)
{
    int i;

    pfx[0] = 0.0;
    for (i = 0; i < n; i++)
        pfx[i + 1] = pfx[i] + v[base + (int64_t)i * stride];
    for (i = 0; i < n; i++) {
        int64_t lo = (int64_t)i - r + 1;
        int64_t hi = (int64_t)i + r - 1;

        if (lo < 0)     lo = 0;
        if (hi > n - 1) hi = n - 1;
        v[base + (int64_t)i * stride] = pfx[hi + 1] - pfx[lo];
    }
}

int gb_tool_agc(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    double   *ss   = NULL;
    double   *cnt  = NULL;
    double   *pfx  = NULL;
    int       rect[GB_MAX_DIM + 1];
    int       n[GB_MAX_DIM + 1];
    int       nd, ax, maxrect, maxn;
    int64_t   total, i;
    double    level;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("agc"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("agc", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("agc"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("agc %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("agc"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    level = gbcli_float(&a, "level", 1.0);

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("agc", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr, "agc: float data only; run dd first\n");
        rc = 1;
        goto done;
    }

    nd = gb_ndim(in);
    for (ax = nd + 1; ax <= GB_MAX_DIM; ax++) {
        char key[16];

        snprintf(key, sizeof key, "rect%d", ax);
        if (gbcli_has(&a, key)) {
            fprintf(stderr,
                    "agc: axis %d outside the input's %d\n", ax, nd);
            rc = 1;
            goto done;
        }
    }

    maxrect = 1;
    maxn    = 1;
    for (ax = 1; ax <= nd; ax++) {
        char key[16];

        snprintf(key, sizeof key, "rect%d", ax);
        n[ax]    = gb_axis_get(in, ax).n;
        rect[ax] = gbcli_int(&a, key, 1);
        if (rect[ax] < 1) {
            fprintf(stderr, "agc: %s=%d must be positive\n",
                    key, rect[ax]);
            rc = 1;
            goto done;
        }
        if ((int64_t)2 * rect[ax] - 1 > n[ax]) {
            fprintf(stderr, "agc: %s=%d puts a %lld-sample window on an "
                    "axis of %d\n", key, rect[ax],
                    (long long)2 * rect[ax] - 1, n[ax]);
            rc = 1;
            goto done;
        }
        if (rect[ax] > maxrect) maxrect = rect[ax];
        if (n[ax]    > maxn)    maxn    = n[ax];
    }
    if (maxrect < 2) {
        fprintf(stderr, "agc: no rect= is 2 or more, so the window is "
                "one sample and the output would be all level=\n");
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(double)) {
        fprintf(stderr, "agc: the input holds nothing to gain\n");
        rc = 1;
        goto done;
    }
    data = malloc((size_t)total * sizeof *data);
    ss   = malloc((size_t)total * sizeof *ss);
    cnt  = malloc((size_t)total * sizeof *cnt);
    pfx  = malloc(((size_t)maxn + 1) * sizeof *pfx);
    if (data == NULL || ss == NULL || cnt == NULL || pfx == NULL) {
        fprintf(stderr, "agc: out of memory\n");
        rc = 1;
        goto done;
    }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("agc", &e); goto done; }
    if (got < (ssize_t)total) {
        fprintf(stderr, "agc: the input ended early\n");
        rc = 1;
        goto done;
    }

    for (i = 0; i < total; i++) {
        ss[i]  = (double)data[i] * (double)data[i];
        cnt[i] = 1.0;
    }

    for (ax = 1; ax <= nd; ax++) {
        int64_t stride, nlines, line;
        int     r = rect[ax];
        int     l;

        if (r == 1) continue;

        stride = 1;
        for (l = 1; l < ax; l++) stride *= n[l];
        nlines = total / n[ax];

        /* line k starts at the k-th position of the axes around axis
         * ax: the slow part jumps a whole block, the fast part steps
         * inside it. */
        for (line = 0; line < nlines; line++) {
            int64_t base = (line / stride) * stride * n[ax]
                         + (line % stride);

            box_line(ss,  base, stride, n[ax], r, pfx);
            box_line(cnt, base, stride, n[ax], r, pfx);
        }
    }

    for (i = 0; i < total; i++)
        data[i] = ss[i] > 0.0
                ? (float)((double)data[i] * level / sqrt(ss[i] / cnt[i]))
                : 0.0f;

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("agc", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("agc"), &a, 1, &e) != 0) {
        rc = gbcli_fail("agc", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("agc", &e);
        goto done;
    }
    if (gb_write_floats(out, data, (size_t)total, &e) < 0) {
        rc = gbcli_fail("agc", &e);
        goto done;
    }

done:
    free(data);
    free(ss);
    free(cnt);
    free(pfx);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("agc", &e);
    gbcli_free(&a);
    return rc;
}
