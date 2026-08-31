/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

static const char *summary = "Triangle smoothing along any set of axes.";

static void usage(void)
{
    gbcli_usage_head("smooth", summary);
    fprintf(stderr,
            "usage: smooth rect1=... [rect2=...] in.rsf out.rsf\n"
            "       smooth rect1=3 < in.rsf > out.rsf\n"
            "\n"
            "  rect1= .. rect9=  triangle half-width plus one per axis;\n"
            "                    1 leaves the axis alone\n"
            "  repeat=1          apply the whole smoothing this many times\n"
            "  --help            this text\n"
            "\n"
            "rect=r averages with the weights (r-|lag|)/r^2 over lags\n"
            "-(r-1)..r-1, one axis at a time. The edges mirror, so a\n"
            "constant stays exactly constant. Float data only; run dd\n"
            "first for anything else.\n");
}

/* mirror an index into 0..n-1, folding as often as the overhang
 * needs. the fold is about the half-sample outside each end, so
 * -1 maps to 0 and n maps to n-1. */
static int reflect(int i, int n)
{
    for (;;) {
        if (i < 0)       i = -1 - i;
        else if (i >= n) i = 2 * n - 1 - i;
        else             return i;
    }
}

/* one triangle pass along the lines that start at base and step by
 * stride, reading from src and writing to dst. */
static void smooth_line(const float *src, float *dst, int64_t base,
                        int64_t stride, int n, int r, const double *w)
{
    int i, l;

    for (i = 0; i < n; i++) {
        double acc = 0.0;

        for (l = -(r - 1); l <= r - 1; l++)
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
        usage();
        if (a.help) gbcli_usage_tail(gb_tool_find("smooth"));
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
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("smooth", &e);
    gbcli_free(&a);
    return rc;
}
