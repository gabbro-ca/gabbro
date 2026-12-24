/* the agc tool: Automatic gain control: divide by the rms in a sliding window.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, September 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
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
#include "gbreal.h"
#include "gbutil.h"
#include "tools.h"

#define CHUNK 65536     /* samples a block of traces fills, at least one trace */

/* replace the values along one line by their clipped box sums: out[i]
 * is the sum over lo = max(0,i-r+1) .. hi = min(n-1,i+r-1). the line
 * is cut into blocks of L = 2r - 1, a whole window's length: a whole
 * window is the end of one block (suf, from lo to that block's end)
 * and the start of the next (run, from its start up to hi), and a
 * window clipped by an end of the line lies in one block, from its
 * start or to the line's end. additions alone, each box from its own
 * samples, so a nan or a loud stretch reaches only the boxes that
 * hold it; the difference of two prefix sums over the whole line that
 * this replaces carried both to every later box (issue #617). tmp
 * holds 2n doubles: the line and its suffix sums. */
static void box_line(double *v, int64_t base, int64_t stride, int n,
                     int r, double *tmp)
{
    const int L   = 2 * r - 1;
    double   *u   = tmp;
    double   *suf = tmp + n;
    double    run = 0.0;
    int       i, c, j, hi = -1;

    for (i = 0; i < n; i++) u[i] = v[base + (int64_t)i * stride];
    for (c = 0; c < n; c += L) {
        const int end = c + L < n ? c + L : n;
        double    acc = 0.0;

        for (j = end - 1; j >= c; j--) {
            acc   += u[j];
            suf[j] = acc;
        }
    }
    for (i = 0; i < n; i++) {
        const int lo = i - r + 1 < 0     ? 0     : i - r + 1;
        const int h  = i + r - 1 > n - 1 ? n - 1 : i + r - 1;

        while (hi < h) {
            hi++;
            run = hi % L == 0 ? u[hi] : run + u[hi];
        }
        if (lo / L != hi / L)  v[base + (int64_t)i * stride] = suf[lo] + run;
        else if (lo % L == 0)  v[base + (int64_t)i * stride] = run;
        else                   v[base + (int64_t)i * stride] = suf[lo];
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
 * box holds only zeros. the samples are held as double whatever the
 * input; a float output narrows them as it is written. */
static double agc_of(double x, double ss, double cnt, double level)
{
    return ss > 0.0 ? x * level / sqrt(ss / cnt) : 0.0;
}

static int ended_early(void)
{
    fprintf(stderr, "agc: the input ended early\n");
    return 1;
}

/* a window on axis 1 alone: every trace on its own, a block of traces
 * at a time; cnt is the box's sample count, the same on every trace. */
static int agc_traces(gb_file *in, gb_file *out, double *data, double *ss,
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

        got = gb_read_reals(in, data, (size_t)nb * (size_t)n1, e);
        if (got < 0)                  return gbcli_fail("agc", e);
        if (got < (ssize_t)nb * n1)   return ended_early();
        for (b = 0; b < nb; b++) {
            double *x = data + (size_t)b * (size_t)n1;

            for (i = 0; i < n1; i++) ss[i] = x[i] * x[i];
            box_block(ss, n, rect, 1, n1, pfx);
            for (i = 0; i < n1; i++) x[i] = agc_of(x[i], ss[i], cnt[i], level);
        }
        if (gb_write_reals(out, data, (size_t)nb * (size_t)n1, e) < 0)
            return gbcli_fail("agc", e);
    }
    return 0;
}

/* write slab jo of a line along axis top: its box sums are s, or s
 * and t added when the box spans two blocks (t NULL otherwise), its
 * count the slab's own count times the window's length on axis top
 * (whole numbers, so exact). */
static int agc_emit(gb_file *out, double *xs, const double *s,
                    const double *t, const double *cs, int64_t jo,
                    int64_t nk, int64_t r, int64_t slab, double level,
                    gb_error *e)
{
    const int64_t lo = jo - r + 1 < 0      ? 0      : jo - r + 1;
    const int64_t hi = jo + r - 1 > nk - 1 ? nk - 1 : jo + r - 1;
    double       *x  = xs + (size_t)(jo % r) * (size_t)slab;
    const double  w  = (double)(hi - lo + 1);
    int64_t       p;

    for (p = 0; p < slab; p++)
        x[p] = agc_of(x[p], t != NULL ? s[p] + t[p] : s[p], cs[p] * w,
                      level);
    if (gb_write_reals(out, x, (size_t)slab, e) < 0)
        return gbcli_fail("agc", e);
    return 0;
}

/* suffix sums of m slabs in place: slab k becomes slabs k .. m - 1. */
static void suffix(double *q, int64_t m, int64_t slab)
{
    int64_t k, p;

    for (k = m - 2; k >= 0; k--) {
        double       *a = q + (size_t)k * (size_t)slab;
        const double *b = a + (size_t)slab;

        for (p = 0; p < slab; p++) a[p] += b[p];
    }
}

/* a window on axis top > 1: the line along that axis is cut into
 * blocks of L = 2r - 1 slabs (a slab is a block of axes 1..top-1), and
 * slab jo's box is the end of one block (its suffix sums, from lo to
 * the block's end) and the start of the next (a sum running from that
 * block's start up to hi), as box_line does along one line: additions
 * alone, so a nan or a loud stretch reaches only the boxes that hold
 * it (issue #617). the input streams a slab at a time. held: the last
 * r slabs of input, the squares of the block being read (cur), the
 * suffix sums of the block before it (prev) and the running sum; slab
 * jo is written once slab jo + r - 1 is read. ss holds 2L + 1 slabs. */
static int agc_slide(gb_file *in, gb_file *out, double *xs, double *ss,
                     const double *cs, double *tmp, const int *n,
                     const int *rect, int top, int64_t slab, int64_t nouter,
                     double level, gb_error *e)
{
    const int64_t nk  = n[top];
    const int64_t r   = rect[top];
    const int64_t L   = 2 * r - 1;
    double       *run = ss + (size_t)(2 * L) * (size_t)slab;
    int64_t       outer, j, jo, p, nb;
    ssize_t       got;

    for (outer = 0; outer < nouter; outer++) {
        double *cur  = ss;
        double *prev = ss + (size_t)L * (size_t)slab;

        for (j = 0; j < nk; j++) {
            double *x = xs + (size_t)(j % r) * (size_t)slab;
            double *q = cur + (size_t)(j % L) * (size_t)slab;

            got = gb_read_reals(in, x, (size_t)slab, e);
            if (got < 0)                return gbcli_fail("agc", e);
            if (got < (ssize_t)slab)    return ended_early();
            for (p = 0; p < slab; p++) q[p] = x[p] * x[p];
            box_block(q, n, rect, top - 1, slab, tmp);
            if (j % L == 0) for (p = 0; p < slab; p++) run[p]  = q[p];
            else            for (p = 0; p < slab; p++) run[p] += q[p];
            if (j >= r - 1) {
                const int64_t lo = j - L + 1;
                const int     one = lo <= 0 || j % L == L - 1;
                const double *s  = one ? run : prev + (size_t)(lo % L) * (size_t)slab;

                if (agc_emit(out, xs, s, one ? NULL : run, cs, j - r + 1, nk,
                             r, slab, level, e) != 0)
                    return 1;
            }
            if (j % L == L - 1 && j != nk - 1) {
                double *w = prev;

                suffix(cur, L, slab);
                prev = cur;
                cur  = w;
            }
        }
        /* the last block, cut short by the end of the line, and the
         * slabs whose boxes end there */
        nb = (nk - 1) / L * L;
        suffix(cur, nk - nb, slab);
        for (jo = nk - r + 1; jo < nk; jo++) {
            const int64_t lo = jo - r + 1;
            int           rc;

            if (lo >= nb)
                rc = agc_emit(out, xs, cur + (size_t)(lo - nb) * (size_t)slab,
                              NULL, cs, jo, nk, r, slab, level, e);
            else
                rc = agc_emit(out, xs, prev + (size_t)(lo - nb + L) * (size_t)slab,
                              run, cs, jo, nk, r, slab, level, e);
            if (rc != 0) return 1;
        }
    }
    return 0;
}

int gb_tool_agc(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    double   *data = NULL;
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
    if (!isfinite(level)) {
        fprintf(stderr, "agc: level=%s is not finite\n",
                gbcli_str(&a, "level", ""));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("agc", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type("agc", in, NULL, GB_REAL_TAKES);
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
     * for axis 1 alone, else rect slabs of the axes below it and the
     * 2 (2 rect - 1) + 1 slabs of sums agc_slide keeps. a slab is boxed
     * on axes 1..nbox, and cnt is the box's count on one, found by
     * boxing ones the same way. */
    nbox = top == 1 ? 1 : top - 1;
    slab = 1;
    maxn = 1;
    for (ax = 1; ax <= nbox; ax++) {
        slab *= n[ax];
        if (n[ax] > maxn) maxn = n[ax];
    }
    nblk  = 1;
    nkeep = rect[top];
    nsum  = 4 * nkeep - 1;
    if (top == 1) {
        nblk = CHUNK / n[1];
        if (nblk > total / n[1]) nblk = (int)(total / n[1]);
        if (nblk < 1)            nblk = 1;
        nkeep = nblk;
        nsum  = 1;
    }
    if ((uint64_t)slab > SIZE_MAX / sizeof(double) / (uint64_t)nsum ||
        (uint64_t)slab > SIZE_MAX / sizeof(double) / (uint64_t)nkeep) {
        fprintf(stderr, "agc: out of memory\n");
        rc = 1;
        goto done;
    }
    data = malloc((size_t)nkeep * (size_t)slab * sizeof *data);
    ss   = malloc((size_t)nsum  * (size_t)slab * sizeof *ss);
    cnt  = malloc((size_t)slab * sizeof *cnt);
    pfx  = malloc(2 * (size_t)maxn * sizeof *pfx);
    if (data == NULL || ss == NULL || cnt == NULL || pfx == NULL) {
        fprintf(stderr, "agc: out of memory\n");
        rc = 1;
        goto done;
    }
    for (i = 0; i < slab; i++) cnt[i] = 1.0;
    box_block(cnt, n, rect, nbox, slab, pfx);

    out = gbcli_open_output(&a, 1, &e);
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
