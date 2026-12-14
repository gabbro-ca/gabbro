/* the smooth tool: Triangle smoothing along any set of axes.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
#include <stdio.h>
#include <stdlib.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "tools.h"

#define SEG 4096                /* [samples] the least a long line is cut into */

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

/* the sums u[j] + ... + u[j + k - 1] for j = 0..m - k, written over
 * u[0..m - k]. the samples are cut into blocks of k, and a window is
 * the end of one block and the start of the next: suf takes a block's
 * sums from each sample to the block's end, and a second sum runs up
 * the block after it. these are additions alone, each window from its
 * own samples, so a sample costs the same for any k and no error is
 * carried along the line, as it would be by a sum that adds the
 * sample entering the window and takes off the one leaving it. */
static void box(double *u, int64_t m, int64_t k, double *suf)
{
    int64_t c, i;

    for (c = 0; c + k <= m; c += k) {
        double acc = 0.0;

        for (i = k - 1; i >= 0; i--) {
            acc   += u[c + i];
            suf[i] = acc;
        }
        u[c] = suf[0];
        acc  = 0.0;
        for (i = 1; i < k && c + i + k <= m; i++) {
            acc     += u[c + k + i - 1];
            u[c + i] = suf[i] + acc;
        }
    }
}

/* the doubles smooth_line needs for a line of n samples and a rect
 * of r: a segment with rm - 1 samples beyond each end, a block's
 * sums, and the samples kept for the next segment. */
static int64_t line_scratch(int n, int r)
{
    const int64_t h   = r % (2 * (int64_t)n) - 1;
    const int64_t seg = h > SEG ? h : SEG;

    return h < 1 ? 0 : (n < seg ? n : seg) + 4 * h + 1;
}

/* a count of bytes as gigabytes for a message, at three significant
 * digits and with no exponent at any size. up rounds it up, else
 * down: the need printed, typed as mem=, is then enough. */
static void fmt_gb(char *buf, size_t cap, double bytes, int up)
{
    const double gb  = bytes / 1073741824.0;
    double       p   = 100.0;
    int          dec = 2;
    double       v;

    while (dec > 0 && gb * p >= 1000.0) { p /= 10.0; dec--; }
    while (dec < 12 && gb > 0.0 && gb * p < 100.0) { p *= 10.0; dec++; }
    v = (double)(int64_t)(gb * p);
    if (up && v < gb * p) v += 1.0;
    snprintf(buf, cap, "%.*f", dec, v / p);
}

/* sample k of the data, held as float (f) or as double (d), the other
 * NULL: a float widens exactly. */
static double get(const float *f, const double *d, int64_t k)
{
    return d != NULL ? d[k] : (double)f[k];
}

/* v stored as sample k: float data takes it narrowed, as every pass
 * of the float path has always stored it. */
static void put(float *f, double *d, int64_t k, double v)
{
    if (d != NULL) d[k] = v;
    else           f[k] = (float)v;
}

/* one triangle pass along the line that starts at base and steps by
 * stride, in place. the triangle of r is two boxes of r in a row over
 * the mirrored line, which repeats with period 2n: the whole periods
 * in r add the period's sum q (r + rm) times (wrap), and box() sums
 * the rm = r mod 2n samples left over. the line goes through in
 * segments, so the scratch stays small beside a long line: ext is a
 * segment in double with rm - 1 samples beyond each end, and halo
 * keeps the last rm - 1 input samples of a segment for the next one,
 * whose output has replaced them by then. a segment is at least
 * rm - 1 long, so the mirror at the far end reaches no further back
 * than the halo. the data is float (data) or double (ddat), the
 * other NULL. */
static void smooth_line(float *data, double *ddat, int64_t base,
                        int64_t stride, int n, int r, double *scr)
{
    const int64_t p    = 2 * (int64_t)n;
    const int64_t q    = r / p;
    const int64_t rm   = r % p;
    const int64_t h    = rm - 1;
    const int64_t seg  = h > SEG ? h : SEG;
    const double  norm = (double)r * (double)r;
    double        wrap = 0.0;
    double       *ext, *suf, *halo;
    int64_t       s, i;

    if (q > 0) {
        double sum = 0.0;

        for (i = 0; i < n; i++) sum += get(data, ddat, base + i * stride);
        wrap = (double)(q * (r + rm)) * 2.0 * sum;
    }
    if (h < 1) {
        for (i = 0; i < n; i++) {
            const int64_t k = base + i * stride;

            put(data, ddat, k,
                (wrap + (rm == 1 ? get(data, ddat, k) : 0.0)) / norm);
        }
        return;
    }

    ext  = scr;
    suf  = ext + (n < seg ? n : seg) + 2 * h;
    halo = suf + rm;
    for (s = 0; s < n; s += seg) {
        const int64_t len = n - s < seg ? n - s : seg;
        const int64_t m   = len + 2 * h;

        for (i = 0; i < m; i++) {
            const int64_t e  = s - h + i;
            const int64_t at = (e >= 0 && e < n) ? e : reflect(e, n);

            ext[i] = at < s ? halo[at - s + h]
                            : get(data, ddat, base + at * stride);
        }
        for (i = 0; i < h; i++) halo[i] = ext[len + i];

        box(ext, m, rm, suf);
        box(ext, m - h, rm, suf);
        for (i = 0; i < len; i++)
            put(data, ddat, base + (s + i) * stride, (wrap + ext[i]) / norm);
    }
}

int gb_tool_smooth(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    double   *ddat = NULL;      /* a double input's samples */
    double   *scr  = NULL;
    int       rect[GB_MAX_DIM + 1];
    int       n[GB_MAX_DIM + 1];
    int       nd, ax, rep, repeat, dbl;
    int64_t   total, budget, nscr, held, es;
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

    budget = gbcli_mem_budget(&a, "smooth");
    if (budget < 0) { gbcli_free(&a); return 1; }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("smooth", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        gb_refuse_type("smooth", in, NULL, GB_REAL_TAKES);
        rc = 1;
        goto done;
    }
    /* a double input is held and smoothed as double; a float one is
     * held as float and narrowed after each pass, as it always was */
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    es  = dbl ? (int64_t)sizeof(double) : (int64_t)sizeof(float);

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
    }
    repeat = gbcli_int(&a, "repeat", 1);
    if (repeat < 1) {
        fprintf(stderr, "smooth: repeat=%d must be positive\n", repeat);
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / (uint64_t)es) {
        fprintf(stderr, "smooth: the input holds nothing to smooth\n");
        rc = 1;
        goto done;
    }

    /* what is held at once: the input, and the scratch of the line
     * that needs the most. */
    nscr = 0;
    for (ax = 1; ax <= nd; ax++) {
        const int64_t want = rect[ax] > 1 ? line_scratch(n[ax], rect[ax]) : 0;

        if (want > nscr) nscr = want;
    }
    held = nscr * (int64_t)sizeof(double);
    if (held > budget || total > (budget - held) / es) {
        char need[32], have[32];

        fmt_gb(need, sizeof need,
               (double)total * (double)es + (double)held, 1);
        fmt_gb(have, sizeof have, (double)budget, 0);
        fprintf(stderr, "smooth: the input needs about %s GB, more than "
                "the %s GB budget; raise mem=\n", need, have);
        rc = 1;
        goto done;
    }
    if (dbl) ddat = malloc((size_t)total * sizeof *ddat);
    else     data = malloc((size_t)total * sizeof *data);
    scr = malloc((size_t)(nscr > 0 ? nscr : 1) * sizeof *scr);
    if ((data == NULL && ddat == NULL) || scr == NULL) {
        fprintf(stderr, "smooth: out of memory\n");
        rc = 1;
        goto done;
    }

    got = dbl ? gb_read_reals(in, ddat, (size_t)total, &e)
              : gb_read_floats(in, data, (size_t)total, &e);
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

            stride = 1;
            for (l = 1; l < ax; l++) stride *= n[l];
            nlines = total / n[ax];

            /* line k starts at the k-th position of the axes around
             * axis ax: the slow part jumps a whole block, the fast
             * part steps inside it. */
            for (line = 0; line < nlines; line++) {
                int64_t base = (line / stride) * stride * n[ax]
                             + (line % stride);

                smooth_line(data, ddat, base, stride, n[ax], r, scr);
            }
        }
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("smooth", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("smooth"), &a, 1, &e) != 0) {
        rc = gbcli_fail("smooth", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("smooth", &e);
        goto done;
    }
    if ((dbl ? gb_write_reals(out, ddat, (size_t)total, &e)
             : gb_write_floats(out, data, (size_t)total, &e)) < 0) {
        rc = gbcli_fail("smooth", &e);
        goto done;
    }

done:
    free(data);
    free(ddat);
    free(scr);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("smooth", &e);
    gbcli_free(&a);
    return rc;
}
