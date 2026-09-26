/* the filter tool: Shape the spectrum with a piecewise-linear amplitude response.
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
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "gbutil.h"
#include "pocketfft/pocketfft.h"
#include "tools.h"

#define MAX_PTS 128

static int fail_msg(const char *msg)
{
    fprintf(stderr, "filter: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

static int count_list(const char *s)
{
    int n = 1;

    for (; *s; s++)
        if (*s == ',') n++;
    return n;
}

/* the response at frequency f: the straight line between the
 * breakpoints around it, flat beyond the ends. */
static double response(double f, const double *fp, const double *ap,
                       int np)
{
    int k;

    if (f <= fp[0])      return ap[0];
    if (f >= fp[np - 1]) return ap[np - 1];
    for (k = 1; k < np; k++)
        if (f <= fp[k])
            return ap[k - 1] + (ap[k] - ap[k - 1])
                 * (f - fp[k - 1]) / (fp[k] - fp[k - 1]);
    return ap[np - 1];
}

/* the next length at or above n with no prime factor beyond 11: the
 * ones pocketfft has a codelet for. */
static int good_size(int n)
{
    for (;;) {
        int m = n;
        int p;
        static const int primes[] = { 2, 3, 5, 7, 11 };

        for (p = 0; p < 5; p++)
            while (m % primes[p] == 0) m /= primes[p];
        if (m == 1) return n;
        n++;
    }
}

/* pad=y: a piecewise-linear response has no exponential decay; each
 * break leaves an impulse-response tail falling as 1/t^2 on a time
 * scale of the narrowest interval, 1/df. sixteen of those, and never
 * less than the trace, puts the wrap past where that tail matters. */
static double effective_len(const double *fp, int np, double d, int n)
{
    double dfmin = HUGE_VAL, len;
    int    k;

    for (k = 1; k < np; k++)
        if (fp[k] - fp[k - 1] < dfmin) dfmin = fp[k] - fp[k - 1];
    len = ceil(16.0 / (dfmin * d));
    return len < (double)n ? (double)n : len;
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

int gb_tool_filter(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    double   *hc   = NULL;
    double   *h    = NULL;
    rfft_plan plan = NULL;
    gb_axis   ax1;
    double    fp[MAX_PTS], ap[MAX_PTS];
    double    nyq;
    int       np, na, nin, nfft, nc, k, i, constant, pad;
    int64_t   total, ntr, tr;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("filter"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("filter", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("filter"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("filter %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("filter"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (!gbcli_has(&a, "f") || !gbcli_has(&a, "a")) {
        rc = fail_msg("f= and a= name the breakpoints; both are needed");
        goto done;
    }
    np = count_list(gbcli_str(&a, "f", ""));
    na = count_list(gbcli_str(&a, "a", ""));
    if (np != na) {
        fprintf(stderr, "filter: f= holds %d breakpoints and a= holds "
                "%d; one amplitude per frequency\n", np, na);
        rc = 1;
        goto done;
    }
    if (np < 2) {
        rc = fail_msg("one breakpoint is a constant; give at least two");
        goto done;
    }
    if (np > MAX_PTS) {
        fprintf(stderr, "filter: %d breakpoints; at most %d\n",
                np, MAX_PTS);
        rc = 1;
        goto done;
    }
    if (gbcli_list("filter", "f", gbcli_str(&a, "f", ""), np, fp) != 0 ||
        gbcli_list("filter", "a", gbcli_str(&a, "a", ""), np, ap) != 0) {
        rc = 1;
        goto done;
    }
    if (fp[0] < 0.0) {
        rc = fail_msg("a breakpoint frequency must not be negative");
        goto done;
    }
    constant = 1;
    for (k = 0; k < np; k++) {
        if (k > 0 && fp[k] <= fp[k - 1]) {
            rc = fail_msg("f= must ascend strictly");
            goto done;
        }
        if (ap[k] < 0.0) {
            rc = fail_msg("a breakpoint amplitude must not be negative");
            goto done;
        }
        if (ap[k] != ap[0]) constant = 0;
    }
    if (constant) {
        rc = fail_msg("every amplitude is the same, a plain scale; "
                      "scale does that without a transform");
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("filter", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        rc = fail_msg("float data only; run dd first");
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
    if (fp[np - 1] > nyq) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "filter: f=%s is past the Nyquist 1/(2 d1) = "
                "%s, a frequency the data cannot hold\n",
                num(b1, fp[np - 1]), num(b2, nyq));
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        rc = fail_msg("the input holds nothing to filter");
        goto done;
    }
    /* pad=y: the transform reaches past the trace by the filter's
     * effective length, so its end no longer wraps onto its start */
    pad  = gbcli_bool(&a, "pad", 0);
    nfft = nin;
    if (pad) {
        double len = effective_len(fp, np, ax1.d, nin);

        if (!(len <= (double)(INT_MAX / 2 - nin))) {
            char b1[GB_NUM_MAX];

            fprintf(stderr, "filter: pad=y needs a transform of %s "
                    "samples, more than an int counts\n",
                    num(b1, len + (double)nin));
            rc = 1;
            goto done;
        }
        nfft = good_size(nin + (int)len);
    }
    ntr  = total / nin;
    nc   = nfft / 2 + 1;
    data = malloc((size_t)total * sizeof *data);
    hc   = malloc((size_t)nfft * sizeof *hc);
    h    = malloc((size_t)nc * sizeof *h);
    plan = make_rfft_plan((size_t)nfft);
    if (data == NULL || hc == NULL || h == NULL || plan == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    for (k = 0; k < nc; k++)
        h[k] = response((double)k / ((double)nfft * ax1.d), fp, ap, np);

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("filter", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    for (tr = 0; tr < ntr; tr++) {
        float *trace = data + tr * nin;

        for (i = 0; i < nin; i++)  hc[i] = trace[i];
        for (i = nin; i < nfft; i++) hc[i] = 0.0;
        if (rfft_forward(plan, hc, 1.0) != 0) {
            rc = fail_msg("the transform failed (out of memory)");
            goto done;
        }
        scale_half(hc, h, nfft);
        if (rfft_backward(plan, hc, 1.0 / (double)nfft) != 0) {
            rc = fail_msg("the transform failed (out of memory)");
            goto done;
        }
        for (i = 0; i < nin; i++) trace[i] = (float)hc[i];
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("filter", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("filter"), &a, 1, &e) != 0) {
        rc = gbcli_fail("filter", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("filter", &e);
        goto done;
    }
    if (gb_write_floats(out, data, (size_t)total, &e) < 0) {
        rc = gbcli_fail("filter", &e);
        goto done;
    }

done:
    free(data);
    free(hc);
    free(h);
    if (plan) destroy_rfft_plan(plan);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("filter", &e);
    gbcli_free(&a);
    return rc;
}
