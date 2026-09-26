/* the slant tool: Slant stack to the tau-p domain, and its adjoint back.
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
#include "fmt.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define KEY_N     "slant_n2"
#define KEY_O     "slant_o2"
#define KEY_D     "slant_d2"
#define KEY_LABEL "slant_label2"
#define KEY_UNIT  "slant_unit2"

static int fail_msg(const char *msg)
{
    fprintf(stderr, "slant: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* refuse a value the tool would index with when it is nan or inf:
 * every range test is false for nan, and (int) of either is
 * undefined. */
static int need_finite(const char *key, double v)
{
    char b[GB_NUM_MAX];

    if (isfinite(v)) return 0;
    fprintf(stderr, "slant: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

int gb_tool_slant(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *res  = NULL;
    gb_axis   ax1, ax2, oax;
    const char *s;
    char      unit_buf[128];
    double    p0, dp, x0, dx, dval;
    int       np, nx, inverse, n1, n2, nout, i, j, k, ival;
    int64_t   total, nrest, rest;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("slant"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("slant", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("slant"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("slant %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("slant"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    inverse = gbcli_bool(&a, "inv", 0);
    if (!inverse &&
        (!gbcli_has(&a, "p0") || !gbcli_has(&a, "dp") ||
         !gbcli_has(&a, "np"))) {
        rc = fail_msg("p0=, dp=, and np= lay out the slope axis; "
                      "all three are needed");
        goto done;
    }
    if (inverse &&
        (gbcli_has(&a, "p0") || gbcli_has(&a, "dp") ||
         gbcli_has(&a, "np"))) {
        rc = fail_msg("the slope axis rides in on the input; p0=, "
                      "dp=, and np= are the forward's");
        goto done;
    }
    if (!inverse &&
        (gbcli_has(&a, "x0") || gbcli_has(&a, "dx") ||
         gbcli_has(&a, "nx"))) {
        rc = fail_msg("x0=, dx=, and nx= are the adjoint's; the "
                      "forward reads the offsets from the input");
        goto done;
    }
    p0 = gbcli_float(&a, "p0", 0.0);
    dp = gbcli_float(&a, "dp", 0.0);
    np = gbcli_int(&a, "np", 0);
    if (!inverse && (need_finite("p0", p0) || need_finite("dp", dp))) {
        rc = 1;
        goto done;
    }
    if (!inverse && (!(dp > 0.0) || np < 1)) {
        rc = fail_msg("dp= must be positive and np= at least 1");
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("slant", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        rc = fail_msg("float data only; run dd first");
        goto done;
    }
    if (gb_ndim(in) < 2) {
        rc = fail_msg("the input has no axis 2 to stack over");
        goto done;
    }

    ax1 = gb_axis_get(in, 1);
    ax2 = gb_axis_get(in, 2);
    n1  = ax1.n;
    n2  = ax2.n;
    if (n1 < 2) {
        rc = fail_msg("axis 1 needs at least two samples to share "
                      "a line between");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1); "
                      "put d1= first");
        goto done;
    }
    if (need_finite("d1", ax1.d) || need_finite("d2", ax2.d) ||
        need_finite("o2", ax2.o)) {
        rc = 1;
        goto done;
    }

    if (inverse) {
        /* the offset axis to restore: recorded keys win, parameters
         * fill in for a foreign panel, contradictions are refused. */
        if (gb_get_int(in, KEY_N, &ival)) {
            if (gbcli_has(&a, "nx") && gbcli_int(&a, "nx", 0) != ival) {
                rc = fail_msg("nx= contradicts the slant_n2 the "
                              "forward recorded");
                goto done;
            }
            nx = ival;
        } else if (gbcli_has(&a, "nx")) {
            nx = gbcli_int(&a, "nx", 0);
        } else {
            rc = fail_msg("inv=y on a panel with no slant_ keys needs "
                          "x0=, dx=, and nx= to say the offsets");
            goto done;
        }
        if (gb_get_float(in, KEY_O, &dval)) {
            if (gbcli_has(&a, "x0") &&
                gbcli_float(&a, "x0", 0.0) != dval) {
                rc = fail_msg("x0= contradicts the slant_o2 the "
                              "forward recorded");
                goto done;
            }
            x0 = dval;
        } else if (gbcli_has(&a, "x0")) {
            x0 = gbcli_float(&a, "x0", 0.0);
        } else {
            rc = fail_msg("inv=y needs x0= when the header does not "
                          "record it");
            goto done;
        }
        if (gb_get_float(in, KEY_D, &dval)) {
            if (gbcli_has(&a, "dx") &&
                gbcli_float(&a, "dx", 0.0) != dval) {
                rc = fail_msg("dx= contradicts the slant_d2 the "
                              "forward recorded");
                goto done;
            }
            dx = dval;
        } else if (gbcli_has(&a, "dx")) {
            dx = gbcli_float(&a, "dx", 0.0);
        } else {
            rc = fail_msg("inv=y needs dx= when the header does not "
                          "record it");
            goto done;
        }
        if (need_finite("x0", x0) || need_finite("dx", dx)) {
            rc = 1;
            goto done;
        }
        if (nx < 1 || dx == 0.0) {
            rc = fail_msg("the offset axis to restore is empty");
            goto done;
        }
        nout = nx;
    } else {
        nout = np;
        x0 = 0.0;
        dx = 0.0;
        nx = 0;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        rc = fail_msg("the input holds nothing to stack");
        goto done;
    }
    nrest = total / ((int64_t)n1 * n2);
    data  = malloc((size_t)total * sizeof *data);
    res   = calloc((size_t)nrest * (size_t)n1 * (size_t)nout,
                   sizeof *res);
    if (data == NULL || res == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("slant", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    for (rest = 0; rest < nrest; rest++) {
        if (!inverse) {
            /* stack: m(tau, p) sums d(tau + p x, x) with linear
             * weights on the two time samples around the line. */
            for (k = 0; k < np; k++) {
                float  *dst = res + (rest * np + k) * n1;
                double  p   = p0 + (double)k * dp;

                for (j = 0; j < n2; j++) {
                    const float *src = data + (rest * n2 + j) * n1;
                    double       x   = ax2.o + (double)j * ax2.d;
                    double       sh  = p * x / ax1.d;

                    for (i = 0; i < n1; i++) {
                        double q = (double)i + sh;
                        int    m;
                        double f;

                        if (q < 0.0 || q > (double)(n1 - 1)) continue;
                        m = (int)q;
                        if (m > n1 - 2) m = n1 - 2;
                        f = q - (double)m;
                        dst[i] += (float)((1.0 - f) * (double)src[m]
                                        + f         * (double)src[m + 1]);
                    }
                }
            }
        } else {
            /* the adjoint: each panel value spreads back along its
             * line with the same weights the stack read with. */
            for (k = 0; k < n2; k++) {
                const float *src = data + (rest * n2 + k) * n1;
                double       p   = ax2.o + (double)k * ax2.d;

                for (j = 0; j < nx; j++) {
                    float  *dst = res + (rest * nx + j) * n1;
                    double  x   = x0 + (double)j * dx;
                    double  sh  = p * x / ax1.d;

                    for (i = 0; i < n1; i++) {
                        double q = (double)i + sh;
                        int    m;
                        double f;

                        if (q < 0.0 || q > (double)(n1 - 1)) continue;
                        m = (int)q;
                        if (m > n1 - 2) m = n1 - 2;
                        f = q - (double)m;
                        dst[m]     += (float)((1.0 - f) * (double)src[i]);
                        dst[m + 1] += (float)(f         * (double)src[i]);
                    }
                }
            }
        }
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("slant", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("slant"), &a, 1, &e) != 0) {
        rc = gbcli_fail("slant", &e);
        goto done;
    }
    if (!inverse) {
        if (gb_copy_meta(in, out, &e) != 0) {
            rc = gbcli_fail("slant", &e);
            goto done;
        }
        oax.n     = np;
        oax.d     = dp;
        oax.o     = p0;
        oax.label = "Slope";
        if (ax1.unit && ax1.unit[0] && ax2.unit && ax2.unit[0]) {
            snprintf(unit_buf, sizeof unit_buf, "%s/%s",
                     ax1.unit, ax2.unit);
            oax.unit = unit_buf;
        } else {
            oax.unit = NULL;
        }
        if (gb_axis_set(out, 2, oax, &e) != 0 ||
            gb_put_int(out, KEY_N, n2, &e) != 0 ||
            gb_put_float(out, KEY_O, ax2.o, &e) != 0 ||
            gb_put_float(out, KEY_D, ax2.d, &e) != 0 ||
            (ax2.label &&
             gb_put_string(out, KEY_LABEL, ax2.label, &e) != 0) ||
            (ax2.unit &&
             gb_put_string(out, KEY_UNIT, ax2.unit, &e) != 0)) {
            rc = gbcli_fail("slant", &e);
            goto done;
        }
    } else {
        if (gb_copy_meta_skip(in, out, "slant_", &e) != 0) {
            rc = gbcli_fail("slant", &e);
            goto done;
        }
        oax.n     = nx;
        oax.d     = dx;
        oax.o     = x0;
        oax.label = gb_get_string(in, KEY_LABEL, &s) ? s : "Offset";
        oax.unit  = gb_get_string(in, KEY_UNIT,  &s) ? s : NULL;
        if (gb_axis_set(out, 2, oax, &e) != 0) {
            rc = gbcli_fail("slant", &e);
            goto done;
        }
    }
    if (gb_write_floats(out, res,
                        (size_t)nrest * (size_t)n1 * (size_t)nout,
                        &e) < 0) {
        rc = gbcli_fail("slant", &e);
        goto done;
    }

done:
    free(data);
    free(res);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("slant", &e);
    gbcli_free(&a);
    return rc;
}
