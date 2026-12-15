/* the eventmask tool: Zero the loudest fraction of each window, judged by the stacked envelope.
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
 * Algorithm:  Girard (2019), UWA PhD thesis, ch. 3,
 *             doi:10.26182/5d1ad35f77f01;
 *             Girard and Shragge (2020), Geophysical Prospecting
 *             68(1):293-312, doi:10.1111/1365-2478.12794;
 *             after Claerbout (2014), Geophysical Image
 *             Estimation by Example, LULU Press.
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbreal.h"
#include "gbutil.h"
#include "pocketfft/pocketfft.h"
#include "tools.h"

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

#define CHUNK 65536     /* samples a block of traces fills, at least one trace */

static int fail_msg(const char *msg)
{
    fprintf(stderr, "eventmask: %s\n", msg);
    return 1;
}

/* segment writes its windows on a new axis 2 labelled Window and
 * shifts the receivers up; this tool reads receivers on axis 2 and
 * windows last (qc-chain-v1.md sect. 2), so that layout would be read
 * with the two swapped. only the exact label segment writes is
 * matched (issue #366). */
static int window_on_axis2(const gb_file *in, const char *path)
{
    const char *lab = gb_axis_get(in, 2).label;

    if (lab == NULL || strcmp(lab, "Window") != 0) return 0;
    fprintf(stderr, "eventmask: %s has axis 2 labelled Window, as segment "
            "writes it, but the QC chain reads receivers on axis 2 and "
            "windows last; run transp plane=23 first\n",
            path != NULL ? path : "stdin");
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

static int cmp_double(const void *pa, const void *pb)
{
    double a = *(const double *)pa, b = *(const double *)pb;

    return a < b ? -1 : a > b ? 1 : 0;
}

/* the q-th percentile of n sorted values, linearly interpolated
 * between order statistics as quantile and numpy.percentile do. */
static double percentile(const double *sorted, int n, double q)
{
    double pos = q / 100.0 * (double)(n - 1);
    int    lo  = (int)floor(pos);
    double fr  = pos - (double)lo;

    if (lo >= n - 1) return sorted[n - 1];
    return sorted[lo] + fr * (sorted[lo + 1] - sorted[lo]);
}

/* the envelope of one trace, as the envelope tool computes it: the
 * analytic signal through the trace's own circular transform. the
 * trace is float (trace) or double (dtr), the other NULL; a float
 * widens exactly. */
static int envelope_of(cfft_plan plan, const float *trace,
                       const double *dtr, int n, double *cx, double *env)
{
    int i, k;

    for (i = 0; i < n; i++) {
        cx[2 * i]     = dtr != NULL ? dtr[i] : (double)trace[i];
        cx[2 * i + 1] = 0.0;
    }
    if (cfft_forward(plan, cx, 1.0) != 0) return -1;
    for (k = 1; k < n; k++) {
        if (2 * k < n) {
            cx[2 * k]     *= 2.0;
            cx[2 * k + 1] *= 2.0;
        } else if (2 * k > n) {
            cx[2 * k]     = 0.0;
            cx[2 * k + 1] = 0.0;
        }
    }
    if (cfft_backward(plan, cx, 1.0 / (double)n) != 0) return -1;
    for (i = 0; i < n; i++)
        env[i] = sqrt(cx[2 * i] * cx[2 * i] + cx[2 * i + 1] * cx[2 * i + 1]);
    return 0;
}

/* smooth by the clipped box of agc: the mean over max(0,i-r+1)..
 * min(n-1,i+r-1), via a prefix sum. */
static void box_smooth(double *v, int n, int r, double *pfx)
{
    int i;

    pfx[0] = 0.0;
    for (i = 0; i < n; i++) pfx[i + 1] = pfx[i] + v[i];
    for (i = 0; i < n; i++) {
        int64_t lo = (int64_t)i - r + 1;
        int64_t hi = (int64_t)i + r - 1;

        if (lo < 0)     lo = 0;
        if (hi > n - 1) hi = n - 1;
        v[i] = (pfx[hi + 1] - pfx[lo]) / (double)(hi - lo + 1);
    }
}

/* one window's mask from the sum of its n2 envelopes, in stk: the
 * positive part of the excess of their mean over its own rms, tapered
 * at the ends, box-smoothed, and cut at the two percentiles. it is
 * stored as float (mask), as the float path has always stored it, or
 * as double (dmask), the other NULL. */
static void mask_of(double *stk, int n1, int n2, int len, int rect,
                    double pct, double ramp, double *srt, double *pfx,
                    float *mask, double *dmask)
{
    double ss = 0.0;
    double plo, phi;
    int    i;

    for (i = 0; i < n1; i++) {
        stk[i] /= (double)n2;
        ss     += stk[i] * stk[i];
    }

    /* the positive part of the excess over the stack's own rms,
     * tapered at the ends. the clip is qc-chain-v1.md D8, ruled
     * 2026-09-24: tapering the raw excess brings the ends to zero
     * excess, which sits above phi whenever the event dominates
     * the rms, so an event-dominated window lost the very ends the
     * taper exists to protect. clipping first leaves the ends
     * untouched in every window and changes a quiet window not at
     * all, since clipping below cannot move an upper percentile. */
    ss = sqrt(ss / (double)n1);
    for (i = 0; i < n1; i++) {
        stk[i] -= ss;
        if (stk[i] < 0.0) stk[i] = 0.0;
    }
    for (i = 0; i < len; i++) {
        double s = sin(M_PI * (i + 1) / (2.0 * (len + 1)));
        double t = s * s;

        stk[i]          *= t;
        stk[n1 - 1 - i] *= t;
    }
    if (rect > 1) box_smooth(stk, n1, rect, pfx);

    /* the two levels, and the mask between them */
    memcpy(srt, stk, (size_t)n1 * sizeof *srt);
    qsort(srt, (size_t)n1, sizeof *srt, cmp_double);
    plo = percentile(srt, n1, 100.0 - pct - ramp);
    phi = percentile(srt, n1, 100.0 - pct);
    for (i = 0; i < n1; i++) {
        double m;

        if (stk[i] <= plo)      m = 1.0;
        else if (stk[i] >= phi) m = 0.0;
        else m = 0.5 * (1.0 + cos(M_PI * (stk[i] - plo) / (phi - plo)));
        if (dmask != NULL) dmask[i] = m;
        else               mask[i]  = (float)m;
    }
}

int gb_tool_eventmask(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in    = NULL;
    gb_file    *out   = NULL;
    gb_file    *mout  = NULL;
    float      *data  = NULL;
    float      *mask  = NULL;
    double     *ddat  = NULL;       /* a double input's traces */
    double     *dmask = NULL;       /* and its mask */
    double     *cx    = NULL;
    double     *env   = NULL;
    double     *stk   = NULL;
    double     *srt   = NULL;
    double     *pfx   = NULL;
    cfft_plan   plan  = NULL;
    const char *mpath;
    double      pct, ramp;
    int         len, rect, nd, n1, n2, nblk, twice, dbl, i, j;
    int64_t     total, nwin, w;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("eventmask"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("eventmask", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("eventmask"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("eventmask %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("eventmask"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    pct   = gbcli_float(&a, "pct",  20.0);
    ramp  = gbcli_float(&a, "ramp", 10.0);
    len   = gbcli_int  (&a, "len",  150);
    rect  = gbcli_int  (&a, "rect", 1);
    if (gbcli_output_named(&a, "maskout", &mpath, &e) != 0) {
        rc = gbcli_fail("eventmask", &e);
        goto done;
    }

    if (!(pct > 0.0 && pct < 100.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "eventmask: pct=%s must lie strictly between 0 "
                "and 100; pct=0 would mask nothing\n", num(b1, pct));
        rc = 1;
        goto done;
    }
    if (!(ramp >= 0.0 && pct + ramp < 100.0)) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "eventmask: ramp=%s must not be negative and "
                "pct+ramp=%s must stay below 100\n", num(b1, ramp),
                num(b2, pct + ramp));
        rc = 1;
        goto done;
    }
    if (len < 0) {
        fprintf(stderr, "eventmask: len=%d must not be negative\n", len);
        rc = 1;
        goto done;
    }
    if (rect < 1) {
        fprintf(stderr, "eventmask: rect=%d must be positive\n", rect);
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("eventmask", &e); goto done; }

    if (gb_real_kind(in) == GB_REAL_NONE) {
        rc = gb_refuse_type("eventmask", in, NULL, GB_REAL_TAKES);
        goto done;
    }
    /* a double input is masked in double, its mask held as double; a
     * float one takes its mask narrowed to float, as it always did */
    dbl = gb_real_kind(in) == GB_REAL_DOUBLE;
    if (window_on_axis2(in, gbcli_input(&a, 0))) {
        rc = 1;
        goto done;
    }

    nd = gb_ndim(in);
    n1 = gb_axis_get(in, 1).n;
    n2 = nd >= 2 ? gb_axis_get(in, 2).n : 1;
    if (nd < 1 || n1 < 2) {
        rc = fail_msg("axis 1 needs at least two samples for an envelope");
        goto done;
    }
    if ((int64_t)2 * len > n1) {
        fprintf(stderr, "eventmask: len=%d tapers %lld samples of a window "
                "of %d\n", len, (long long)2 * len, n1);
        rc = 1;
        goto done;
    }
    if ((int64_t)2 * rect - 1 > n1) {
        fprintf(stderr, "eventmask: rect=%d puts a %lld-sample box on a "
                "window of %d\n", rect, (long long)2 * rect - 1, n1);
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 ||
        (uint64_t)total > SIZE_MAX / (dbl ? sizeof(double) : sizeof(float))) {
        rc = fail_msg("the input holds nothing to mask");
        goto done;
    }
    /* a window at a time. a file is read twice, a block of traces at
     * a time: once for the stack, and again after a seek back to the
     * window's start to apply the mask. a pipe cannot be read twice,
     * so it holds one window whole. */
    nwin  = total / ((int64_t)n1 * n2);
    twice = gb_format_get(in) != GB_ASCII_FLOAT && gb_binary_bytes(in) >= 0;
    nblk  = n2;
    if (twice) {
        nblk = CHUNK / n1;
        if (nblk > n2) nblk = n2;
        if (nblk < 1)  nblk = 1;
    }
    if (dbl) {
        ddat  = malloc((size_t)nblk * (size_t)n1 * sizeof *ddat);
        dmask = malloc((size_t)n1 * sizeof *dmask);
    } else {
        data = malloc((size_t)nblk * (size_t)n1 * sizeof *data);
        mask = malloc((size_t)n1 * sizeof *mask);
    }
    cx   = malloc((size_t)n1 * 2 * sizeof *cx);
    env  = malloc((size_t)n1 * sizeof *env);
    stk  = malloc((size_t)n1 * sizeof *stk);
    srt  = malloc((size_t)n1 * sizeof *srt);
    pfx  = malloc(((size_t)n1 + 1) * sizeof *pfx);
    plan = make_cfft_plan((size_t)n1);
    if ((dbl ? (ddat == NULL || dmask == NULL)
             : (data == NULL || mask == NULL)) || cx == NULL || env == NULL ||
        stk == NULL || srt == NULL || pfx == NULL || plan == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("eventmask", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("eventmask"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("eventmask", &e);
        goto done;
    }

    if (mpath != NULL) {
        gb_axis ax1 = gb_axis_get(in, 1);
        gb_axis axw;

        if (nd == 3) {
            axw = gb_axis_get(in, 3);
        } else {
            axw.d = 1.0; axw.o = 0.0; axw.label = "Window"; axw.unit = NULL;
        }
        axw.n = (int)nwin;
        mout = gb_open_write(mpath, &e);
        if (mout == NULL) { rc = gbcli_fail("eventmask", &e); goto done; }
        if (gbcli_stamp(mout, gb_tool_find("eventmask"), &a, 1, &e) != 0 ||
            (dbl && gb_format_set(mout, GB_NATIVE_DOUBLE, &e) != 0) ||
            gb_axis_set(mout, 1, ax1, &e) != 0 ||
            gb_axis_set(mout, 2, axw, &e) != 0) {
            rc = gbcli_fail("eventmask", &e);
            goto done;
        }
    }

    for (w = 0; w < nwin; w++) {
        /* the stacked envelope, a sum over receivers */
        for (i = 0; i < n1; i++) stk[i] = 0.0;
        for (j = 0; j < n2; j += nblk) {
            const int nb = n2 - j < nblk ? n2 - j : nblk;
            int       b;

            got = dbl ? gb_read_reals(in, ddat, (size_t)nb * (size_t)n1, &e)
                      : gb_read_floats(in, data, (size_t)nb * (size_t)n1, &e);
            if (got < 0) { rc = gbcli_fail("eventmask", &e); goto done; }
            if (got < (ssize_t)nb * n1) {
                rc = fail_msg("the input ended early");
                goto done;
            }
            for (b = 0; b < nb; b++) {
                const size_t off = (size_t)b * (size_t)n1;

                if (envelope_of(plan, dbl ? NULL : data + off,
                                dbl ? ddat + off : NULL, n1, cx, env) != 0) {
                    rc = fail_msg("the transform failed (out of memory)");
                    goto done;
                }
                for (i = 0; i < n1; i++) stk[i] += env[i];
            }
        }
        mask_of(stk, n1, n2, len, rect, pct, ramp, srt, pfx, mask, dmask);

        /* the same mask multiplies every trace of the window */
        if (twice &&
            gb_seek(in, w * (int64_t)n1 * n2, GB_SEEK_SET, &e) != 0) {
            rc = gbcli_fail("eventmask", &e);
            goto done;
        }
        for (j = 0; j < n2; j += nblk) {
            const int nb = n2 - j < nblk ? n2 - j : nblk;
            int       b;

            if (twice) {
                got = dbl ? gb_read_reals(in, ddat, (size_t)nb * (size_t)n1, &e)
                          : gb_read_floats(in, data, (size_t)nb * (size_t)n1, &e);
                if (got < 0) { rc = gbcli_fail("eventmask", &e); goto done; }
                if (got < (ssize_t)nb * n1) {
                    rc = fail_msg("the input ended early");
                    goto done;
                }
            }
            for (b = 0; b < nb; b++) {
                if (dbl) {
                    double *dtr = ddat + (size_t)b * (size_t)n1;

                    for (i = 0; i < n1; i++) dtr[i] = dtr[i] * dmask[i];
                } else {
                    float *trace = data + (size_t)b * (size_t)n1;

                    for (i = 0; i < n1; i++)
                        trace[i] = (float)((double)trace[i] * mask[i]);
                }
            }
            if ((dbl ? gb_write_reals(out, ddat, (size_t)nb * (size_t)n1, &e)
                     : gb_write_floats(out, data, (size_t)nb * (size_t)n1,
                                       &e)) < 0) {
                rc = gbcli_fail("eventmask", &e);
                goto done;
            }
        }
        if (mout != NULL &&
            (dbl ? gb_write_reals(mout, dmask, (size_t)n1, &e)
                 : gb_write_floats(mout, mask, (size_t)n1, &e)) < 0) {
            rc = gbcli_fail("eventmask", &e);
            goto done;
        }
    }

done:
    free(data);
    free(mask);
    free(ddat);
    free(dmask);
    free(cx);
    free(env);
    free(stk);
    free(srt);
    free(pfx);
    if (plan) destroy_cfft_plan(plan);
    gb_close(in, &e);
    if (rc != 0) { gb_discard(out); gb_discard(mout); }
    gb_close(mout, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("eventmask", &e);
    gbcli_free(&a);
    return rc;
}
