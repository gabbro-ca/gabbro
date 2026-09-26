/* the bandpass tool: Zero-phase Butterworth bandpass along axis 1.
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

#ifdef _OPENMP
#include <omp.h>
#endif

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbutil.h"
#include "pocketfft/pocketfft.h"
#include "tools.h"

static int fail_msg(const char *msg)
{
    fprintf(stderr, "bandpass: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* the amplitude response at frequency f, both cuts multiplied. a
 * corner that was not given passes everything on its side. */
static double response(double f, double flo, double fhi,
                       int nlo, int nhi)
{
    double h = 1.0;

    if (flo > 0.0)
        h *= f > 0.0
           ? 1.0 / sqrt(1.0 + pow(flo / f, 2.0 * (double)nlo))
           : 0.0;
    if (fhi > 0.0)
        h *= 1.0 / sqrt(1.0 + pow(f / fhi, 2.0 * (double)nhi));
    return h;
}

/* fftpack's half-complex order, r0 r1 i1 r2 i2 ... (r_{n/2}): scale
 * the bin holding frequency k/(n d) by h[k]. */
static void scale_half(double *hc, const double *h, int n)
{
    int k;

    hc[0] *= h[0];
    for (k = 1; 2 * k < n; k++) {
        hc[2 * k - 1] *= h[k];
        hc[2 * k]     *= h[k];
    }
    if (n % 2 == 0) hc[n - 1] *= h[n / 2];
}

/* one trace filtered in place: transform, scale the bins, transform
 * back. hc is this thread's scratch. */
static int filter_trace(float *trace, const double *h, double *hc,
                        rfft_plan plan, int nin)
{
    int i;

    for (i = 0; i < nin; i++) hc[i] = trace[i];
    if (rfft_forward(plan, hc, 1.0) != 0) return -1;
    scale_half(hc, h, nin);
    if (rfft_backward(plan, hc, 1.0 / (double)nin) != 0) return -1;
    for (i = 0; i < nin; i++) trace[i] = (float)hc[i];
    return 0;
}

int gb_tool_bandpass(int argc, char **argv)
{
    gb_args    a;
    gb_error   e;
    gb_file   *in   = NULL;
    gb_file   *out  = NULL;
    float     *data = NULL;
    double    *hc   = NULL;
    double    *h    = NULL;
    rfft_plan *plan = NULL;
    gb_axis    ax1;
    double     flo, fhi, nyq;
    int        nlo, nhi, nin, nc, k, nthr, nblk, t;
    int64_t    total, ntr, tr;
    ssize_t    got;
    int        rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("bandpass"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("bandpass", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("bandpass"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("bandpass %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("bandpass"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (!gbcli_has(&a, "flo") && !gbcli_has(&a, "fhi")) {
        rc = fail_msg("no flo= or fhi= names a corner");
        goto done;
    }
    flo = gbcli_float(&a, "flo", 0.0);
    fhi = gbcli_float(&a, "fhi", 0.0);
    nlo = gbcli_int(&a, "nlo", 4);
    nhi = gbcli_int(&a, "nhi", 4);
    if (gbcli_has(&a, "flo") && !(flo > 0.0)) {
        rc = fail_msg("flo= must be a positive frequency");
        goto done;
    }
    if (gbcli_has(&a, "fhi") && !(fhi > 0.0)) {
        rc = fail_msg("fhi= must be a positive frequency");
        goto done;
    }
    if (nlo < 1 || nhi < 1) {
        rc = fail_msg("nlo= and nhi= are orders; at least 1");
        goto done;
    }
    if (flo > 0.0 && fhi > 0.0 && flo >= fhi) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "bandpass: flo=%s is at or above fhi=%s, an "
                "empty band\n", num(b1, flo), num(b2, fhi));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("bandpass", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        rc = fail_msg("float data only; run dd first (a complex "
                      "spectrum already has fft1's axis to window)");
        goto done;
    }

    ax1 = gb_axis_get(in, 1);
    nin = ax1.n;
    if (gb_ndim(in) < 1 || nin < 2) {
        rc = fail_msg("axis 1 needs at least two samples to filter");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1); "
                      "put d1= first");
        goto done;
    }
    nyq = 1.0 / (2.0 * ax1.d);
    if (flo >= nyq || fhi >= nyq) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "bandpass: a corner at or past the Nyquist "
                "1/(2 d1) = %s cuts nothing\n", num(b1, nyq));
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0) {
        rc = fail_msg("the input holds nothing to filter");
        goto done;
    }
    /* a block of traces in memory at a time, a few per thread (a raw
     * day of a dense array is larger than the node it runs on),
     * filtered in parallel with a plan and a scratch row per thread. */
    ntr  = total / nin;
    nc   = nin / 2 + 1;
    nthr = 1;
#ifdef _OPENMP
    nthr = omp_get_max_threads();
#endif
    nblk = 4 * nthr;
    if (nblk > ntr) nblk = (int)ntr;
    data = malloc((size_t)nblk * (size_t)nin * sizeof *data);
    hc   = malloc((size_t)nthr * (size_t)nin * sizeof *hc);
    h    = malloc((size_t)nc * sizeof *h);
    plan = calloc((size_t)nthr, sizeof *plan);
    if (data == NULL || hc == NULL || h == NULL || plan == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }
    for (t = 0; t < nthr; t++) {
        plan[t] = make_rfft_plan((size_t)nin);
        if (plan[t] == NULL) { rc = fail_msg("out of memory"); goto done; }
    }

    for (k = 0; k < nc; k++)
        h[k] = response((double)k / ((double)nin * ax1.d),
                        flo, fhi, nlo, nhi);

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("bandpass", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("bandpass"), &a, 1, &e) != 0) {
        rc = gbcli_fail("bandpass", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("bandpass", &e);
        goto done;
    }

    for (tr = 0; tr < ntr; tr += nblk) {
        const int nb  = ntr - tr < nblk ? (int)(ntr - tr) : nblk;
        int       bad = 0;
        int       b;

        got = gb_read_floats(in, data, (size_t)nb * (size_t)nin, &e);
        if (got < 0) { rc = gbcli_fail("bandpass", &e); goto done; }
        if (got < (ssize_t)nb * nin) {
            rc = fail_msg("the input ended early");
            goto done;
        }
#ifdef _OPENMP
#pragma omp parallel for schedule(static)
#endif
        for (b = 0; b < nb; b++) {
            int th = 0;

#ifdef _OPENMP
            th = omp_get_thread_num();
#endif
            if (filter_trace(data + (size_t)b * (size_t)nin, h,
                             hc + (size_t)th * (size_t)nin, plan[th],
                             nin) != 0)
                bad = 1;
        }
        if (bad) {
            rc = fail_msg("the transform failed (out of memory)");
            goto done;
        }
        if (gb_write_floats(out, data, (size_t)nb * (size_t)nin, &e) < 0) {
            rc = gbcli_fail("bandpass", &e);
            goto done;
        }
    }

done:
    free(data);
    free(hc);
    free(h);
    if (plan) {
        for (t = 0; t < nthr; t++) if (plan[t]) destroy_rfft_plan(plan[t]);
        free(plan);
    }
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("bandpass", &e);
    gbcli_free(&a);
    return rc;
}
