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

#define CHUNK 65536     /* floats a block of traces fills, at least one trace */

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

/* box one block of axes 1..top in place, axis by axis in order: line
 * k starts at the k-th position of the axes around axis ax, the slow
 * part jumping a whole block, the fast part stepping inside it. */
static void box_block(double *v, const int *n, const int *rect, int top,
                      int64_t size, double *pfx)
{
    int ax, l;

    for (ax = 1; ax <= top; ax++) {
        int64_t stride = 1;
        int64_t nlines, line;

        if (rect[ax] == 1) continue;
        for (l = 1; l < ax; l++) stride *= n[l];
        nlines = size / n[ax];
        for (line = 0; line < nlines; line++) {
            int64_t base = (line / stride) * stride * n[ax]
                         + (line % stride);

            box_line(v, base, stride, n[ax], rect[ax], pfx);
        }
    }
}

/* one sample scaled to level over the rms of its box; zero where the
 * box holds only zeros. */
static float agc_of(float x, double ss, double cnt, double level)
{
    return ss > 0.0 ? (float)((double)x * level / sqrt(ss / cnt)) : 0.0f;
}

static int ended_early(void)
{
    fprintf(stderr, "agc: the input ended early\n");
    return 1;
}

/* a window on axis 1 alone: every trace on its own, a block of traces
 * at a time; cnt is the box's sample count, the same on every trace. */
static int agc_traces(gb_file *in, gb_file *out, float *data, double *ss,
                      const double *cnt, double *pfx, const int *n,
                      const int *rect, int64_t ntr, int nblk, double level,
                      gb_error *e)
{
    const int n1 = n[1];
    int64_t   tr;
    ssize_t   got;

    for (tr = 0; tr < ntr; tr += nblk) {
        const int nb = ntr - tr < nblk ? (int)(ntr - tr) : nblk;
        int       b, i;

        got = gb_read_floats(in, data, (size_t)nb * (size_t)n1, e);
        if (got < 0)                  return gbcli_fail("agc", e);
        if (got < (ssize_t)nb * n1)   return ended_early();
        for (b = 0; b < nb; b++) {
            float *x = data + (size_t)b * (size_t)n1;

            for (i = 0; i < n1; i++) ss[i] = (double)x[i] * (double)x[i];
            box_block(ss, n, rect, 1, n1, pfx);
            for (i = 0; i < n1; i++) x[i] = agc_of(x[i], ss[i], cnt[i], level);
        }
        if (gb_write_floats(out, data, (size_t)nb * (size_t)n1, e) < 0)
            return gbcli_fail("agc", e);
    }
    return 0;
}

/* write slab jo of a line along axis top: its box sums are the prefix
 * at hi + 1 less the prefix at lo, its count the slab's own count
 * times the window's length on axis top (whole numbers, so exact). */
static int agc_emit(gb_file *out, float *xs, const double *ps,
                    const double *cs, int64_t jo, int64_t nk, int64_t r,
                    int64_t slab, double level, gb_error *e)
{
    const int64_t lo = jo - r + 1 < 0      ? 0      : jo - r + 1;
    const int64_t hi = jo + r - 1 > nk - 1 ? nk - 1 : jo + r - 1;
    float        *x  = xs + (size_t)(jo % r) * (size_t)slab;
    const double *up = ps + (size_t)((hi + 1) % (2 * r)) * (size_t)slab;
    const double *dn = ps + (size_t)(lo % (2 * r)) * (size_t)slab;
    const double  w  = (double)(hi - lo + 1);
    int64_t       p;

    for (p = 0; p < slab; p++)
        x[p] = agc_of(x[p], up[p] - dn[p], cs[p] * w, level);
    if (gb_write_floats(out, x, (size_t)slab, e) < 0)
        return gbcli_fail("agc", e);
    return 0;
}

/* a window on axis top > 1: along each line of that axis the box sum
 * is a difference of running prefix sums, so the input streams a slab
 * (a block of axes 1..top-1) at a time. the last r slabs of input and
 * the last 2r prefix slabs are held, and slab jo is written once the
 * prefix has reached r - 1 slabs past it: the sums the whole line
 * gives, added in the same order. */
static int agc_slide(gb_file *in, gb_file *out, float *xs, double *ps,
                     const double *cs, double *pfx, const int *n,
                     const int *rect, int top, int64_t slab, int64_t nouter,
                     double level, gb_error *e)
{
    const int64_t nk = n[top];
    const int64_t r  = rect[top];
    int64_t       outer, j, p;
    ssize_t       got;

    for (outer = 0; outer < nouter; outer++) {
        for (p = 0; p < slab; p++) ps[p] = 0.0;
        for (j = 0; j < nk; j++) {
            float  *x    = xs + (size_t)(j % r) * (size_t)slab;
            double *prev = ps + (size_t)(j % (2 * r)) * (size_t)slab;
            double *next = ps + (size_t)((j + 1) % (2 * r)) * (size_t)slab;

            got = gb_read_floats(in, x, (size_t)slab, e);
            if (got < 0)                return gbcli_fail("agc", e);
            if (got < (ssize_t)slab)    return ended_early();
            for (p = 0; p < slab; p++) next[p] = (double)x[p] * (double)x[p];
            box_block(next, n, rect, top - 1, slab, pfx);
            for (p = 0; p < slab; p++) next[p] = prev[p] + next[p];
            if (j >= r - 1 &&
                agc_emit(out, xs, ps, cs, j - r + 1, nk, r, slab, level, e) != 0)
                return 1;
        }
        for (j = nk - r + 1; j < nk; j++)
            if (agc_emit(out, xs, ps, cs, j, nk, r, slab, level, e) != 0)
                return 1;
    }
    return 0;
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
    int       nd, ax, maxrect, maxn, top, nbox, nblk;
    int64_t   total, slab, nkeep, nsum, i;
    double    level;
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
    top     = 1;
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
        if (rect[ax] > 1)       top     = ax;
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

    /* the highest windowed axis bounds what is held: a block of traces
     * for axis 1 alone, else rect slabs of the axes below it and 2 rect
     * slabs of prefix sums. a slab is boxed on axes 1..nbox, and cnt
     * is the box's count on one, found by boxing ones the same way. */
    nbox = top == 1 ? 1 : top - 1;
    slab = 1;
    maxn = 1;
    for (ax = 1; ax <= nbox; ax++) {
        slab *= n[ax];
        if (n[ax] > maxn) maxn = n[ax];
    }
    nblk  = 1;
    nkeep = rect[top];
    nsum  = 2 * nkeep;
    if (top == 1) {
        nblk = CHUNK / n[1];
        if (nblk > total / n[1]) nblk = (int)(total / n[1]);
        if (nblk < 1)            nblk = 1;
        nkeep = nblk;
        nsum  = 1;
    }
    if ((uint64_t)slab > SIZE_MAX / sizeof(double) / (uint64_t)nsum ||
        (uint64_t)slab > SIZE_MAX / sizeof(float)  / (uint64_t)nkeep) {
        fprintf(stderr, "agc: out of memory\n");
        rc = 1;
        goto done;
    }
    data = malloc((size_t)nkeep * (size_t)slab * sizeof *data);
    ss   = malloc((size_t)nsum  * (size_t)slab * sizeof *ss);
    cnt  = malloc((size_t)slab * sizeof *cnt);
    pfx  = malloc(((size_t)maxn + 1) * sizeof *pfx);
    if (data == NULL || ss == NULL || cnt == NULL || pfx == NULL) {
        fprintf(stderr, "agc: out of memory\n");
        rc = 1;
        goto done;
    }
    for (i = 0; i < slab; i++) cnt[i] = 1.0;
    box_block(cnt, n, rect, nbox, slab, pfx);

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

    if (top == 1)
        rc = agc_traces(in, out, data, ss, cnt, pfx, n, rect,
                        total / n[1], nblk, level, &e);
    else
        rc = agc_slide(in, out, data, ss, cnt, pfx, n, rect, top, slab,
                       total / (slab * n[top]), level, &e);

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
