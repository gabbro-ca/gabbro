/* the inmo tool: Inverse normal moveout: put the hyperbolas back.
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

static int fail_msg(const char *msg)
{
    fprintf(stderr, "inmo: %s\n", msg);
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
    fprintf(stderr, "inmo: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

int gb_tool_inmo(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *vf   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *res  = NULL;
    double   *vel  = NULL;
    double   *tmap = NULL;
    gb_axis   ax1, ax2;
    double    vconst;
    int       have_v, have_vel, n1, n2, i, j;
    int64_t   total, nrest, rest;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("inmo"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("inmo", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("inmo"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("inmo %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("inmo"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    have_v   = gbcli_has(&a, "v");
    have_vel = gbcli_has(&a, "vel");
    if (have_v && have_vel) {
        rc = fail_msg("v= and vel= say the velocity twice; use one");
        goto done;
    }
    if (!have_v && !have_vel) {
        rc = fail_msg("no v= or vel= names a velocity");
        goto done;
    }
    vconst = gbcli_float(&a, "v", 0.0);
    if (have_v && need_finite("v", vconst)) {
        rc = 1;
        goto done;
    }
    if (have_v && !(vconst > 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "inmo: v=%s is not a velocity\n", num(b1, vconst));
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("inmo", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        rc = fail_msg("float data only; run dd first");
        goto done;
    }
    if (gb_ndim(in) < 2) {
        rc = fail_msg("the input has no axis 2 to carry offsets");
        goto done;
    }

    ax1 = gb_axis_get(in, 1);
    ax2 = gb_axis_get(in, 2);
    n1  = ax1.n;
    n2  = ax2.n;
    if (n1 < 2) {
        rc = fail_msg("axis 1 needs at least two samples to "
                      "interpolate between");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1); "
                      "put d1= first");
        goto done;
    }
    if (need_finite("d1", ax1.d) || need_finite("o1", ax1.o) ||
        need_finite("d2", ax2.d) || need_finite("o2", ax2.o)) {
        rc = 1;
        goto done;
    }
    if (!(ax1.o >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "inmo: the time axis starts at o1=%s; moveout "
                "wants zero-offset time, at or after zero\n", num(b1, ax1.o));
        rc = 1;
        goto done;
    }

    vel  = malloc((size_t)n1 * sizeof *vel);
    tmap = malloc((size_t)n1 * sizeof *tmap);
    if (vel == NULL || tmap == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    if (have_vel) {
        gb_axis vax;
        float  *vtr = NULL;

        vf = gb_open_read(gbcli_str(&a, "vel", NULL), &e);
        if (vf == NULL) { rc = gbcli_fail("inmo", &e); goto done; }
        if (gb_format_get(vf) != GB_NATIVE_FLOAT &&
            gb_format_get(vf) != GB_XDR_FLOAT &&
            gb_format_get(vf) != GB_ASCII_FLOAT) {
            rc = fail_msg("the velocity file must be float");
            goto done;
        }
        vax = gb_axis_get(vf, 1);
        if (gb_size(vf) != (int64_t)vax.n || vax.n != n1 ||
            vax.d != ax1.d || vax.o != ax1.o) {
            rc = fail_msg("vel= must hold a single trace on the "
                          "input's exact time axis (same n1, d1, o1)");
            goto done;
        }
        vtr = malloc((size_t)n1 * sizeof *vtr);
        if (vtr == NULL) { rc = fail_msg("out of memory"); goto done; }
        got = gb_read_floats(vf, vtr, (size_t)n1, &e);
        if (got < (ssize_t)n1) {
            free(vtr);
            rc = got < 0 ? gbcli_fail("inmo", &e)
                         : fail_msg("the velocity file ended early");
            goto done;
        }
        for (i = 0; i < n1; i++) {
            if (!(vtr[i] > 0.0f)) {
                char b1[GB_NUM_MAX];

                fprintf(stderr, "inmo: vel= holds %s at sample %d, "
                        "not a velocity\n", num(b1, vtr[i]), i + 1);
                free(vtr);
                rc = 1;
                goto done;
            }
            vel[i] = vtr[i];
        }
        free(vtr);
    } else {
        for (i = 0; i < n1; i++) vel[i] = vconst;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        rc = fail_msg("the input holds nothing to restore");
        goto done;
    }
    nrest = total / ((int64_t)n1 * n2);
    data  = malloc((size_t)total * sizeof *data);
    res   = malloc((size_t)total * sizeof *res);
    if (data == NULL || res == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("inmo", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    for (j = 0; j < n2; j++) {
        double x = ax2.o + (double)j * ax2.d;
        int    lo;

        /* the moveout map t(t0) on this offset's grid: it must rise,
         * or the inverse does not exist. */
        for (i = 0; i < n1; i++) {
            double t0 = ax1.o + (double)i * ax1.d;
            double xv = x / vel[i];

            tmap[i] = sqrt(t0 * t0 + xv * xv);
            if (i > 0 && !(tmap[i] > tmap[i - 1])) {
                char b1[GB_NUM_MAX];

                fprintf(stderr, "inmo: the velocity makes the moveout "
                        "non-monotone at offset %s; that cannot be "
                        "inverted\n", num(b1, x));
                rc = 1;
                goto done;
            }
        }

        for (rest = 0; rest < nrest; rest++) {
            const float *src = data + (rest * n2 + j) * n1;
            float       *dst = res  + (rest * n2 + j) * n1;

            lo = 0;
            for (i = 0; i < n1; i++) {
                double t = ax1.o + (double)i * ax1.d;
                double t0, p, f;
                int    k;

                if (t < tmap[0] || t > tmap[n1 - 1]) {
                    dst[i] = 0.0f;
                    continue;
                }
                while (lo < n1 - 2 && tmap[lo + 1] < t) lo++;
                t0 = ax1.o + ax1.d * ((double)lo
                   + (t - tmap[lo]) / (tmap[lo + 1] - tmap[lo]));
                p = (t0 - ax1.o) / ax1.d;
                if (p < 0.0)             p = 0.0;
                if (p > (double)(n1 - 1)) p = (double)(n1 - 1);
                k = (int)p;
                if (k > n1 - 2) k = n1 - 2;
                f = p - (double)k;
                dst[i] = (float)((1.0 - f) * (double)src[k]
                               + f         * (double)src[k + 1]);
            }
        }
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("inmo", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("inmo"), &a, 1, &e) != 0) {
        rc = gbcli_fail("inmo", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("inmo", &e);
        goto done;
    }
    if (gb_write_floats(out, res, (size_t)total, &e) < 0) {
        rc = gbcli_fail("inmo", &e);
        goto done;
    }

done:
    free(data);
    free(res);
    free(vel);
    free(tmap);
    gb_close(in, &e);
    gb_close(vf, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("inmo", &e);
    gbcli_free(&a);
    return rc;
}
