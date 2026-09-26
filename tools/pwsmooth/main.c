/* the pwsmooth tool: Triangle smoothing along the local dip.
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
#include "tools.h"

static int fail_msg(const char *msg)
{
    fprintf(stderr, "pwsmooth: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* refuse a value the tool computes with when it is nan or inf: it
 * would write a nan output with exit 0, or index with it. */
static int need_finite(const char *key, double v)
{
    char b[GB_NUM_MAX];

    if (isfinite(v)) return 0;
    fprintf(stderr, "pwsmooth: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

/* (int) of a double past int's range is undefined, and arm64 and
 * x86-64 give different bytes for it; saturate instead, so both
 * give the same. nan lands at INT_MIN. */
static int sat_int(double v)
{
    if (v >= 2147483647.0)    return INT_MAX;
    if (!(v > -2147483648.0)) return INT_MIN;
    return (int)v;
}

/* read a trace at fractional position q with the clamped three-point
 * lagrange stencil pwd uses. */
static double read3(const float *tr, int n1, double q)
{
    int    c = sat_int(floor(q + 0.5));
    double u, w0, w1, w2;

    if (c < 1)      c = 1;
    if (c > n1 - 2) c = n1 - 2;
    u  = q - (double)c;
    w0 = 0.5 * u * (u - 1.0);
    w1 = (1.0 - u) * (1.0 + u);
    w2 = 0.5 * u * (u + 1.0);
    return w0 * (double)tr[c - 1] + w1 * (double)tr[c]
         + w2 * (double)tr[c + 1];
}

/* the slope of trace j at fractional position q, linearly
 * interpolated in time and clamped to the axis. */
static double slope_at(const float *dip, double pconst, int n1,
                       int64_t at, double q)
{
    int    k;
    double f;

    if (dip == NULL) return pconst;
    if (!(q >= 0.0))          q = 0.0;
    if (q > (double)(n1 - 1)) q = (double)(n1 - 1);
    k = sat_int(q);
    if (k > n1 - 2) k = n1 - 2;
    f = q - (double)k;
    return (1.0 - f) * (double)dip[at + k]
         + f         * (double)dip[at + k + 1];
}

int gb_tool_pwsmooth(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *df   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *dip  = NULL;
    float    *res  = NULL;
    double   *q    = NULL;
    double   *acc  = NULL;
    double   *wsum = NULL;
    gb_axis   ax1, ax2;
    double    pconst;
    int       have_p, have_dip, rect, n1, n2, i, j, m;
    int64_t   total, nrest, rest;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("pwsmooth"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("pwsmooth", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("pwsmooth"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("pwsmooth %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("pwsmooth"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    have_p   = gbcli_has(&a, "p");
    have_dip = gbcli_has(&a, "dip");
    if (have_p && have_dip) {
        rc = fail_msg("p= and dip= say the slope twice; use one");
        goto done;
    }
    if (!have_p && !have_dip) {
        rc = fail_msg("no p= or dip= names the slope");
        goto done;
    }
    pconst = gbcli_float(&a, "p", 0.0);
    rect   = gbcli_int(&a, "rect", 3);
    if (have_p && need_finite("p", pconst)) {
        rc = 1;
        goto done;
    }
    if (rect < 2) {
        fprintf(stderr, "pwsmooth: rect=%d reaches no neighbour and "
                "changes nothing\n", rect);
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("pwsmooth", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        rc = fail_msg("float data only; run dd first");
        goto done;
    }
    if (gb_ndim(in) < 2) {
        rc = fail_msg("the input has no axis 2 to smooth across");
        goto done;
    }

    ax1 = gb_axis_get(in, 1);
    ax2 = gb_axis_get(in, 2);
    n1  = ax1.n;
    n2  = ax2.n;
    if (n1 < 3) {
        rc = fail_msg("axis 1 needs at least three samples for the "
                      "three-point shift");
        goto done;
    }
    if (n2 < 2) {
        rc = fail_msg("axis 2 needs at least two traces to smooth "
                      "between");
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(double)) {
        rc = fail_msg("the input holds nothing to smooth");
        goto done;
    }
    nrest = total / ((int64_t)n1 * n2);
    data  = malloc((size_t)total * sizeof *data);
    res   = malloc((size_t)total * sizeof *res);
    q     = malloc((size_t)n1 * sizeof *q);
    acc   = malloc((size_t)n1 * sizeof *acc);
    wsum  = malloc((size_t)n1 * sizeof *wsum);
    if (data == NULL || res == NULL || q == NULL || acc == NULL ||
        wsum == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    if (have_dip) {
        gb_axis dax1, dax2;

        df = gb_open_read(gbcli_str(&a, "dip", NULL), &e);
        if (df == NULL) { rc = gbcli_fail("pwsmooth", &e); goto done; }
        if (gb_format_get(df) != GB_NATIVE_FLOAT &&
            gb_format_get(df) != GB_XDR_FLOAT &&
            gb_format_get(df) != GB_ASCII_FLOAT) {
            rc = fail_msg("the dip file must be float");
            goto done;
        }
        dax1 = gb_axis_get(df, 1);
        dax2 = gb_axis_get(df, 2);
        if (gb_size(df) != total || dax1.n != n1 || dax2.n != n2 ||
            dax1.d != ax1.d || dax1.o != ax1.o ||
            dax2.d != ax2.d || dax2.o != ax2.o) {
            rc = fail_msg("dip= must have the input's exact shape "
                          "and axes");
            goto done;
        }
        dip = malloc((size_t)total * sizeof *dip);
        if (dip == NULL) { rc = fail_msg("out of memory"); goto done; }
        got = gb_read_floats(df, dip, (size_t)total, &e);
        if (got < (ssize_t)total) {
            rc = got < 0 ? gbcli_fail("pwsmooth", &e)
                         : fail_msg("the dip file ended early");
            goto done;
        }
    }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("pwsmooth", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    for (rest = 0; rest < nrest; rest++) {
        const float *panel = data + rest * n1 * n2;
        const float *dp    = dip != NULL ? dip + rest * n1 * n2 : NULL;

        for (j = 0; j < n2; j++) {
            float *dst = res + (rest * n2 + j) * n1;
            double w0  = (double)rect / ((double)rect * (double)rect);

            for (i = 0; i < n1; i++) {
                acc[i]  = w0 * (double)panel[j * n1 + i];
                wsum[i] = w0;
            }

            /* walk right: each step adds the slope of the trace it
             * leaves, the pairing pwd destroys. */
            for (i = 0; i < n1; i++) q[i] = (double)i;
            for (m = 1; m < rect && j + m < n2; m++) {
                double wm = (double)(rect - m)
                          / ((double)rect * (double)rect);

                for (i = 0; i < n1; i++) {
                    q[i] += slope_at(dp, pconst, n1,
                                     (int64_t)(j + m - 1) * n1, q[i]);
                    acc[i]  += wm * read3(panel + (j + m) * n1, n1, q[i]);
                    wsum[i] += wm;
                }
            }

            /* walk left: each step subtracts the slope of the trace
             * it lands on. */
            for (i = 0; i < n1; i++) q[i] = (double)i;
            for (m = 1; m < rect && j - m >= 0; m++) {
                double wm = (double)(rect - m)
                          / ((double)rect * (double)rect);

                for (i = 0; i < n1; i++) {
                    q[i] -= slope_at(dp, pconst, n1,
                                     (int64_t)(j - m) * n1, q[i]);
                    acc[i]  += wm * read3(panel + (j - m) * n1, n1, q[i]);
                    wsum[i] += wm;
                }
            }

            for (i = 0; i < n1; i++)
                dst[i] = (float)(acc[i] / wsum[i]);
        }
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("pwsmooth", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("pwsmooth"), &a, 1, &e) != 0) {
        rc = gbcli_fail("pwsmooth", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("pwsmooth", &e);
        goto done;
    }
    if (gb_write_floats(out, res, (size_t)total, &e) < 0) {
        rc = gbcli_fail("pwsmooth", &e);
        goto done;
    }

done:
    free(data);
    free(dip);
    free(res);
    free(q);
    free(acc);
    free(wsum);
    gb_close(in, &e);
    gb_close(df, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("pwsmooth", &e);
    gbcli_free(&a);
    return rc;
}
