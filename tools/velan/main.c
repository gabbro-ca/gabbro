/* the velan tool: Semblance velocity analysis of a CMP gather.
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
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

static int fail_msg(const char *msg)
{
    fprintf(stderr, "velan: %s\n", msg);
    return 1;
}

int gb_tool_velan(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *res  = NULL;
    double   *stk  = NULL;
    double   *nrg  = NULL;
    double   *pfx  = NULL;
    double   *pfy  = NULL;
    gb_axis   ax1, ax2, vax;
    char      unit_buf[128];
    double    v0, dv;
    int       nv, rect, n1, n2, i, j, k;
    int64_t   total, nrest, rest;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("velan"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("velan", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("velan"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("velan %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("velan"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (!gbcli_has(&a, "v0") || !gbcli_has(&a, "dv") ||
        !gbcli_has(&a, "nv")) {
        rc = fail_msg("v0=, dv=, and nv= lay out the velocity axis; "
                      "all three are needed");
        goto done;
    }
    v0   = gbcli_float(&a, "v0", 0.0);
    dv   = gbcli_float(&a, "dv", 0.0);
    nv   = gbcli_int(&a, "nv", 0);
    rect = gbcli_int(&a, "rect", 5);
    if (!(v0 > 0.0) || !(dv > 0.0) || nv < 1) {
        rc = fail_msg("v0= and dv= must be positive and nv= at least 1");
        goto done;
    }
    if (rect < 1) {
        fprintf(stderr, "velan: rect=%d must be positive\n", rect);
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("velan", &e); goto done; }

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
    if (ax1.o < 0.0) {
        fprintf(stderr, "velan: the time axis starts at o1=%g; moveout "
                "wants zero-offset time, at or after zero\n", ax1.o);
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        rc = fail_msg("the input holds nothing to scan");
        goto done;
    }
    nrest = total / ((int64_t)n1 * n2);
    data  = malloc((size_t)total * sizeof *data);
    res   = malloc((size_t)nrest * (size_t)n1 * (size_t)nv * sizeof *res);
    stk   = malloc((size_t)n1 * sizeof *stk);
    nrg   = malloc((size_t)n1 * sizeof *nrg);
    pfx   = malloc(((size_t)n1 + 1) * sizeof *pfx);
    pfy   = malloc(((size_t)n1 + 1) * sizeof *pfy);
    if (data == NULL || res == NULL || stk == NULL || nrg == NULL ||
        pfx == NULL || pfy == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("velan", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    for (rest = 0; rest < nrest; rest++) {
        for (k = 0; k < nv; k++) {
            double v = v0 + (double)k * dv;

            /* moveout-correct at this trial velocity, accumulating
             * the stack and the energy per time sample. */
            for (i = 0; i < n1; i++) {
                stk[i] = 0.0;
                nrg[i] = 0.0;
            }
            for (j = 0; j < n2; j++) {
                const float *src = data + (rest * n2 + j) * n1;
                double       x   = ax2.o + (double)j * ax2.d;

                for (i = 0; i < n1; i++) {
                    double t0 = ax1.o + (double)i * ax1.d;
                    double xv = x / v;
                    double t  = sqrt(t0 * t0 + xv * xv);
                    double p  = (t - ax1.o) / ax1.d;
                    double f, s;
                    int    m;

                    if (p > (double)(n1 - 1)) continue;
                    if (p < 0.0) p = 0.0;
                    m = (int)p;
                    if (m > n1 - 2) m = n1 - 2;
                    f = p - (double)m;
                    s = (1.0 - f) * (double)src[m]
                      + f         * (double)src[m + 1];
                    stk[i] += s;
                    nrg[i] += s * s;
                }
            }

            /* windowed semblance via prefix sums, the window clipped
             * at the ends of the axis. */
            pfx[0] = pfy[0] = 0.0;
            for (i = 0; i < n1; i++) {
                pfx[i + 1] = pfx[i] + stk[i] * stk[i];
                pfy[i + 1] = pfy[i] + nrg[i];
            }
            for (i = 0; i < n1; i++) {
                int    lo  = i - rect + 1 < 0 ? 0 : i - rect + 1;
                int    hi  = i + rect - 1 > n1 - 1 ? n1 - 1 : i + rect - 1;
                double num = pfx[hi + 1] - pfx[lo];
                double den = (double)n2 * (pfy[hi + 1] - pfy[lo]);

                res[(rest * nv + k) * n1 + i] =
                    den > 0.0 ? (float)(num / den) : 0.0f;
            }
        }
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("velan", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("velan"), &a, 1, &e) != 0) {
        rc = gbcli_fail("velan", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("velan", &e);
        goto done;
    }
    vax.n     = nv;
    vax.d     = dv;
    vax.o     = v0;
    vax.label = "Velocity";
    if (ax2.unit && ax2.unit[0] && ax1.unit && ax1.unit[0]) {
        snprintf(unit_buf, sizeof unit_buf, "%s/%s", ax2.unit, ax1.unit);
        vax.unit = unit_buf;
    } else {
        vax.unit = NULL;
    }
    if (gb_axis_set(out, 2, vax, &e) != 0) {
        rc = gbcli_fail("velan", &e);
        goto done;
    }
    if (gb_write_floats(out, res,
                        (size_t)nrest * (size_t)n1 * (size_t)nv,
                        &e) < 0) {
        rc = gbcli_fail("velan", &e);
        goto done;
    }

done:
    free(data);
    free(res);
    free(stk);
    free(nrg);
    free(pfx);
    free(pfy);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("velan", &e);
    gbcli_free(&a);
    return rc;
}
