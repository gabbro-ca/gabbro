/* the detrend tool: Remove a slow trend from each trace: a spline through smoothed knots, or a Gaussian running mean, in passes.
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
 * Algorithm:  the natural cubic spline after de Boor (1978), A Practical
 *             Guide to Splines, Springer; the multi-pass residual scheme
 *             after Shragge (2026), MdetrendSpline, a maintainer's
 *             program.
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "pocketfft/pocketfft.h"
#include "tools.h"

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

enum { TYPE_SPLINE, TYPE_GAUSS };

static int fail_msg(const char *msg)
{
    fprintf(stderr, "detrend: %s\n", msg);
    return 1;
}

/* the gaussian-weighted mean of v around sample c with standard
 * deviation sig samples, truncated at three, normalized over the
 * samples present */
static double gauss_mean_at(const double *v, int n, double c, double sig)
{
    int    lo, hi, i;
    double ws = 0.0, vs = 0.0;

    if (sig <= 0.0) {
        i = (int)floor(c + 0.5);
        if (i < 0) i = 0;
        if (i > n - 1) i = n - 1;
        return v[i];
    }
    lo = (int)floor(c - 3.0 * sig);
    hi = (int)ceil (c + 3.0 * sig);
    if (lo < 0) lo = 0;
    if (hi > n - 1) hi = n - 1;
    for (i = lo; i <= hi; i++) {
        double u = (i - c) / sig;
        double w = exp(-0.5 * u * u);

        ws += w;
        vs += w * v[i];
    }
    return ws > 0.0 ? vs / ws : 0.0;
}

/* the natural cubic spline through (x[k], y[k]), k < nk, evaluated at
 * every sample t = 0..n-1 into out; m and rhs are scratch of nk */
static void natural_spline(const double *x, const double *y, int nk,
                           int n, double *out, double *m, double *rhs,
                           double *sub, double *dg)
{
    int i, k;

    m[0] = m[nk - 1] = 0.0;
    if (nk > 2) {
        /* the tridiagonal system in the second derivatives */
        for (k = 1; k < nk - 1; k++) {
            double h0 = x[k] - x[k - 1], h1 = x[k + 1] - x[k];

            dg[k]  = 2.0 * (h0 + h1);
            sub[k] = h1;
            rhs[k] = 6.0 * ((y[k + 1] - y[k]) / h1 - (y[k] - y[k - 1]) / h0);
        }
        for (k = 2; k < nk - 1; k++) {
            double h0 = x[k] - x[k - 1];
            double f  = h0 / dg[k - 1];

            dg[k]  -= f * sub[k - 1];
            rhs[k] -= f * rhs[k - 1];
        }
        m[nk - 2] = rhs[nk - 2] / dg[nk - 2];
        for (k = nk - 3; k >= 1; k--)
            m[k] = (rhs[k] - sub[k] * m[k + 1]) / dg[k];
    }
    k = 0;
    for (i = 0; i < n; i++) {
        double t = (double)i, h, a, b;

        while (k < nk - 2 && t > x[k + 1]) k++;
        h = x[k + 1] - x[k];
        a = x[k + 1] - t;
        b = t - x[k];
        out[i] = m[k] * a * a * a / (6.0 * h) + m[k + 1] * b * b * b / (6.0 * h)
               + (y[k] / h - m[k] * h / 6.0) * a
               + (y[k + 1] / h - m[k + 1] * h / 6.0) * b;
    }
}

/* the gaussian running mean by fft convolution, normalized over the
 * samples present (the kernel convolved with ones); nfft >= 2n */
static int gauss_running(const double *v, int n, double sig, double *out,
                         double *bufa, double *bufb, double *bufk,
                         rfft_plan plan, int nfft)
{
    int    i, half = (int)ceil(3.0 * sig), k;
    double s;

    if (half > n - 1) half = n - 1;
    for (i = 0; i < nfft; i++) { bufa[i] = 0.0; bufb[i] = 0.0; bufk[i] = 0.0; }
    for (i = 0; i < n; i++) { bufa[i] = v[i]; bufb[i] = 1.0; }
    for (k = -half; k <= half; k++) {
        double u = k / sig;

        bufk[(k + nfft) % nfft] = exp(-0.5 * u * u);
    }
    if (rfft_forward(plan, bufa, 1.0) != 0 || rfft_forward(plan, bufb, 1.0) != 0 ||
        rfft_forward(plan, bufk, 1.0) != 0) return -1;
    /* multiply in the halfcomplex packing: bin 0, then (re, im) pairs,
     * the nyquist bin alone at the end when nfft is even */
    bufa[0] *= bufk[0];
    bufb[0] *= bufk[0];
    for (k = 1; k < nfft / 2 + (nfft % 2); k++) {
        double kr = bufk[2 * k - 1], ki = bufk[2 * k];
        double ar = bufa[2 * k - 1], ai = bufa[2 * k];
        double br = bufb[2 * k - 1], bi = bufb[2 * k];

        bufa[2 * k - 1] = ar * kr - ai * ki;
        bufa[2 * k]     = ar * ki + ai * kr;
        bufb[2 * k - 1] = br * kr - bi * ki;
        bufb[2 * k]     = br * ki + bi * kr;
    }
    if (nfft % 2 == 0) {
        bufa[nfft - 1] *= bufk[nfft - 1];
        bufb[nfft - 1] *= bufk[nfft - 1];
    }
    s = 1.0 / (double)nfft;
    if (rfft_backward(plan, bufa, s) != 0 || rfft_backward(plan, bufb, s) != 0) return -1;
    for (i = 0; i < n; i++) out[i] = bufb[i] > 0.0 ? bufa[i] / bufb[i] : 0.0;
    return 0;
}

int gb_tool_detrend(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in = NULL, *out = NULL, *tf = NULL;
    float      *trace = NULL;
    double     *work = NULL, *trend = NULL, *total = NULL;
    double     *kx = NULL, *ky = NULL, *km = NULL, *krhs = NULL, *ksub = NULL, *kdg = NULL;
    double     *bufa = NULL, *bufb = NULL, *bufk = NULL;
    rfft_plan   plan = NULL;
    const char *tpath, *ts;
    gb_axis     ax1;
    double      knot, smooth, conv, taper, dt;
    int         type, npass, subtract, nin, nk, nfft = 0, ntap;
    int64_t     ntr, tr;
    int         i, k, p, rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("detrend"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("detrend", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("detrend"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("detrend %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("detrend"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    ts = gbcli_str(&a, "type", "spline");
    if (strcmp(ts, "spline") == 0)     type = TYPE_SPLINE;
    else if (strcmp(ts, "gauss") == 0) type = TYPE_GAUSS;
    else {
        fprintf(stderr, "detrend: type=%s is not spline or gauss\n", ts);
        rc = 1;
        goto done;
    }
    npass    = gbcli_int  (&a, "npass", 1);
    conv     = gbcli_float(&a, "conv", 1e-4);
    taper    = gbcli_float(&a, "taper", 0.0);
    subtract = gbcli_bool (&a, "subtract", 1);
    tpath    = gbcli_str  (&a, "trendout", NULL);
    if (type == TYPE_SPLINE) {
        if (!gbcli_has(&a, "knot")) {
            rc = fail_msg("type=spline needs knot=, the knot spacing");
            goto done;
        }
        knot   = gbcli_float(&a, "knot", 0.0);
        smooth = gbcli_has(&a, "smooth") ? gbcli_float(&a, "smooth", 0.0) : 0.5 * knot;
        if (!(knot > 0.0) || smooth < 0.0) {
            rc = fail_msg("need knot= positive and smooth= not negative");
            goto done;
        }
    } else {
        knot = 0.0;
        if (!gbcli_has(&a, "smooth") || !(gbcli_float(&a, "smooth", 0.0) > 0.0)) {
            rc = fail_msg("type=gauss needs smooth= positive, the running mean's width");
            goto done;
        }
        smooth = gbcli_float(&a, "smooth", 0.0);
    }
    if (npass < 1 || conv < 0.0 || taper < 0.0) {
        rc = fail_msg("need npass at least 1, conv and taper not negative");
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("detrend", &e); goto done; }
    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        rc = fail_msg("float data only; run dd first");
        goto done;
    }
    ax1 = gb_axis_get(in, 1);
    nin = ax1.n;
    dt  = ax1.d;
    if (gb_ndim(in) < 1 || nin < 2 || !(dt > 0.0)) {
        rc = fail_msg("axis 1 needs at least two samples and a positive d1");
        goto done;
    }
    ntr  = gb_size(in) / nin;
    ntap = (int)floor(taper / dt);
    if (2 * ntap > nin) {
        rc = fail_msg("taper= covers more than the trace");
        goto done;
    }
    if (type == TYPE_SPLINE) {
        double span = (double)(nin - 1) * dt;

        nk = (int)floor(span / knot + 1e-9) + 1;
        if (span - (double)(nk - 1) * knot > 1e-9 * knot) nk++;      /* the end knot */
        if (nk < 2 || span < knot) {
            fprintf(stderr, "detrend: a trace of %g is shorter than two knots at "
                    "knot=%g\n", span, knot);
            rc = 1;
            goto done;
        }
    } else {
        nk = 0;
    }

    trace = malloc((size_t)nin * sizeof *trace);
    work  = malloc((size_t)nin * sizeof *work);
    trend = malloc((size_t)nin * sizeof *trend);
    total = malloc((size_t)nin * sizeof *total);
    if (trace == NULL || work == NULL || trend == NULL || total == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    if (type == TYPE_SPLINE) {
        kx = malloc((size_t)nk * sizeof *kx);
        ky = malloc((size_t)nk * sizeof *ky);
        km = malloc((size_t)nk * sizeof *km);
        krhs = malloc((size_t)nk * sizeof *krhs);
        ksub = malloc((size_t)nk * sizeof *ksub);
        kdg  = malloc((size_t)nk * sizeof *kdg);
        if (kx == NULL || ky == NULL || km == NULL || krhs == NULL || ksub == NULL || kdg == NULL) {
            rc = fail_msg("out of memory");
            goto done;
        }
        for (k = 0; k < nk - 1; k++) kx[k] = k * knot / dt;
        kx[nk - 1] = (double)(nin - 1);
        if (kx[nk - 1] < kx[nk - 2] + 0.5) kx[nk - 2] = 0.5 * (kx[nk - 3 >= 0 ? nk - 3 : 0] + kx[nk - 1]);
    } else {
        nfft = 1;
        while (nfft < 2 * nin) nfft *= 2;
        bufa = malloc((size_t)nfft * sizeof *bufa);
        bufb = malloc((size_t)nfft * sizeof *bufb);
        bufk = malloc((size_t)nfft * sizeof *bufk);
        plan = make_rfft_plan((size_t)nfft);
        if (bufa == NULL || bufb == NULL || bufk == NULL || plan == NULL) {
            rc = fail_msg("out of memory");
            goto done;
        }
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("detrend", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("detrend"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("detrend", &e);
        goto done;
    }
    if (tpath != NULL) {
        tf = gb_open_write(tpath, &e);
        if (tf == NULL) { rc = gbcli_fail("detrend", &e); goto done; }
        if (gbcli_stamp(tf, gb_tool_find("detrend"), &a, 1, &e) != 0 ||
            gb_copy_meta(in, tf, &e) != 0) {
            rc = gbcli_fail("detrend", &e);
            goto done;
        }
    }

    for (tr = 0; tr < ntr; tr++) {
        double drms = 0.0;

        if (gb_read_floats(in, trace, (size_t)nin, &e) < nin) {
            rc = gb_error_ok(&e) ? fail_msg("the input ended early") : gbcli_fail("detrend", &e);
            goto done;
        }
        for (i = 0; i < nin; i++) {
            work[i]  = trace[i];
            total[i] = 0.0;
            drms    += work[i] * work[i];
        }
        drms = sqrt(drms / nin);
        for (p = 0; p < npass; p++) {
            double trms = 0.0;

            /* the copy the trend is estimated from, tapered */
            memcpy(trend, work, (size_t)nin * sizeof *trend);
            for (i = 0; i < ntap; i++) {
                double w = 0.5 * (1.0 - cos(M_PI * (i + 0.5) / ntap));

                trend[i]           *= w;
                trend[nin - 1 - i] *= w;
            }
            if (type == TYPE_SPLINE) {
                double sig = smooth / dt;

                for (k = 0; k < nk; k++) ky[k] = gauss_mean_at(trend, nin, kx[k], sig);
                natural_spline(kx, ky, nk, nin, trend, km, krhs, ksub, kdg);
            } else {
                if (gauss_running(trend, nin, smooth / dt, trend, bufa, bufb, bufk,
                                  plan, nfft) != 0) {
                    rc = fail_msg("the transform failed (out of memory)");
                    goto done;
                }
            }
            for (i = 0; i < nin; i++) {
                work[i]  -= trend[i];
                total[i] += trend[i];
                trms     += trend[i] * trend[i];
            }
            trms = sqrt(trms / nin);
            if (conv > 0.0 && drms > 0.0 && trms / drms < conv) break;
        }
        for (i = 0; i < nin; i++) trace[i] = (float)(subtract ? work[i] : total[i]);
        if (gb_write_floats(out, trace, (size_t)nin, &e) < 0) {
            rc = gbcli_fail("detrend", &e);
            goto done;
        }
        if (tf != NULL) {
            for (i = 0; i < nin; i++) trace[i] = (float)total[i];
            if (gb_write_floats(tf, trace, (size_t)nin, &e) < 0) {
                rc = gbcli_fail("detrend", &e);
                goto done;
            }
        }
    }

done:
    free(trace);
    free(work);
    free(trend);
    free(total);
    free(kx); free(ky); free(km); free(krhs); free(ksub); free(kdg);
    free(bufa); free(bufb); free(bufk);
    if (plan) destroy_rfft_plan(plan);
    gb_close(in, &e);
    gb_close(tf, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("detrend", &e);
    gbcli_free(&a);
    return rc;
}
