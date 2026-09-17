/* the deburst tool: Bring each trace's envelope, or its spectral magnitude, down to a threshold.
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
#include "gbcli.h"
#include "gbutil.h"
#include "pocketfft/pocketfft.h"
#include "tools.h"

enum { DOMAIN_TIME, DOMAIN_FREQ };

static int fail_msg(const char *msg)
{
    fprintf(stderr, "deburst: %s\n", msg);
    return 1;
}

static int cmp_double(const void *pa, const void *pb)
{
    double a = *(const double *)pa, b = *(const double *)pb;

    return a < b ? -1 : a > b ? 1 : 0;
}

/* the q-th percentile of n values, sorted here into scratch, linearly
 * interpolated between order statistics as quantile does. */
static double percentile(const double *v, int n, double q, double *scratch)
{
    double pos = q / 100.0 * (double)(n - 1);
    int    lo  = (int)floor(pos);
    double fr  = pos - (double)lo;

    memcpy(scratch, v, (size_t)n * sizeof *scratch);
    qsort(scratch, (size_t)n, sizeof *scratch, cmp_double);
    if (lo >= n - 1) return scratch[n - 1];
    return scratch[lo] + fr * (scratch[lo + 1] - scratch[lo]);
}

/* the envelope of one trace, as the envelope tool computes it */
static int envelope_of(cfft_plan plan, const float *trace, int n,
                       double *cx, double *env)
{
    int i, k;

    for (i = 0; i < n; i++) {
        cx[2 * i]     = trace[i];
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

/* domain=time: gain the trace by min(1, R/envelope); niter passes
 * repeat it on the last output, stopping early within tol of R. */
static int deburst_time(cfft_plan plan, float *trace, int n, int has_thr,
                        double thr, double pct, int niter, double tol,
                        double *cx, double *env, double *scratch)
{
    double R = thr;
    int    pass, i;

    for (pass = 0; pass < niter; pass++) {
        double emax = 0.0;

        if (envelope_of(plan, trace, n, cx, env) != 0) return -1;
        if (pass == 0 && !has_thr) R = percentile(env, n, pct, scratch);
        for (i = 0; i < n; i++) if (env[i] > emax) emax = env[i];
        if (emax <= R * (1.0 + tol)) break;
        for (i = 0; i < n; i++)
            if (env[i] > R)
                trace[i] = (float)((double)trace[i] * (R / env[i]));
    }
    return 0;
}

/* domain=freq: gain each bin of the half spectrum by min(1, R/|X|)
 * and transform back; the phase rides along untouched. */
static int deburst_freq(rfft_plan plan, float *trace, int n, int has_thr,
                        double thr, double pct, double *hc, double *mag,
                        double *scratch)
{
    int    nf = n / 2 + 1;
    double R  = thr;
    int    i, k;

    for (i = 0; i < n; i++) hc[i] = trace[i];
    if (rfft_forward(plan, hc, 1.0) != 0) return -1;

    /* halfcomplex: hc[0] is bin 0; bin k is (hc[2k-1], hc[2k]); an
     * even length puts the nyquist bin alone at hc[n-1]. */
    mag[0] = fabs(hc[0]);
    for (k = 1; k < nf; k++) {
        if (2 * k == n) mag[k] = fabs(hc[n - 1]);
        else mag[k] = sqrt(hc[2 * k - 1] * hc[2 * k - 1]
                         + hc[2 * k]     * hc[2 * k]);
    }
    if (!has_thr) R = percentile(mag, nf, pct, scratch);

    if (mag[0] > R) hc[0] *= R / mag[0];
    for (k = 1; k < nf; k++) {
        if (mag[k] <= R) continue;
        if (2 * k == n) {
            hc[n - 1] *= R / mag[k];
        } else {
            hc[2 * k - 1] *= R / mag[k];
            hc[2 * k]     *= R / mag[k];
        }
    }
    if (rfft_backward(plan, hc, 1.0 / (double)n) != 0) return -1;
    for (i = 0; i < n; i++) trace[i] = (float)hc[i];
    return 0;
}

int gb_tool_deburst(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in      = NULL;
    gb_file    *out     = NULL;
    float      *data    = NULL;
    double     *cx      = NULL;
    double     *env     = NULL;
    double     *scratch = NULL;
    cfft_plan   cplan   = NULL;
    rfft_plan   rplan   = NULL;
    const char *dom;
    double      pct, thr, tol;
    int         domain, has_thr, niter, nin;
    int64_t     total, ntr, tr;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("deburst"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("deburst", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("deburst"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("deburst %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("deburst"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    dom = gbcli_str(&a, "domain", NULL);
    if (dom == NULL || (strcmp(dom, "time") != 0 && strcmp(dom, "freq") != 0)) {
        fprintf(stderr, "deburst: domain= must be time or freq%s%s\n",
                dom ? ", not " : "", dom ? dom : "");
        rc = 1;
        goto done;
    }
    domain  = strcmp(dom, "time") == 0 ? DOMAIN_TIME : DOMAIN_FREQ;
    pct     = gbcli_float(&a, "pct",   70.0);
    has_thr = gbcli_has  (&a, "thresh");
    thr     = gbcli_float(&a, "thresh", 0.0);
    niter   = gbcli_int  (&a, "niter", 1);
    tol     = gbcli_float(&a, "tol",   1e-3);

    if (pct <= 0.0 || pct >= 100.0) {
        fprintf(stderr, "deburst: pct=%g must lie strictly between 0 and "
                "100\n", pct);
        rc = 1;
        goto done;
    }
    if (has_thr && thr < 0.0) {
        fprintf(stderr, "deburst: thresh=%g must not be negative\n", thr);
        rc = 1;
        goto done;
    }
    if (niter < 1) {
        fprintf(stderr, "deburst: niter=%d must be at least 1\n", niter);
        rc = 1;
        goto done;
    }
    if (tol < 0.0) {
        fprintf(stderr, "deburst: tol=%g must not be negative\n", tol);
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("deburst", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        rc = fail_msg("float data only; run dd first");
        goto done;
    }

    nin = gb_axis_get(in, 1).n;
    if (gb_ndim(in) < 1 || nin < 2) {
        rc = fail_msg("axis 1 needs at least two samples");
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        rc = fail_msg("the input holds nothing to deburst");
        goto done;
    }
    ntr     = total / nin;
    data    = malloc((size_t)total * sizeof *data);
    cx      = malloc((size_t)nin * 2 * sizeof *cx);
    env     = malloc((size_t)nin * sizeof *env);
    scratch = malloc((size_t)nin * sizeof *scratch);
    if (domain == DOMAIN_TIME) cplan = make_cfft_plan((size_t)nin);
    else                       rplan = make_rfft_plan((size_t)nin);
    if (data == NULL || cx == NULL || env == NULL || scratch == NULL ||
        (cplan == NULL && rplan == NULL)) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("deburst", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    for (tr = 0; tr < ntr; tr++) {
        float *trace = data + tr * nin;
        int    st;

        if (domain == DOMAIN_TIME)
            st = deburst_time(cplan, trace, nin, has_thr, thr, pct, niter,
                              tol, cx, env, scratch);
        else
            st = deburst_freq(rplan, trace, nin, has_thr, thr, pct,
                              cx, env, scratch);
        if (st != 0) {
            rc = fail_msg("the transform failed (out of memory)");
            goto done;
        }
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("deburst", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("deburst"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0 ||
        gb_write_floats(out, data, (size_t)total, &e) < 0) {
        rc = gbcli_fail("deburst", &e);
        goto done;
    }

done:
    free(data);
    free(cx);
    free(env);
    free(scratch);
    if (cplan) destroy_cfft_plan(cplan);
    if (rplan) destroy_rfft_plan(rplan);
    gb_close(in, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("deburst", &e);
    gbcli_free(&a);
    return rc;
}
