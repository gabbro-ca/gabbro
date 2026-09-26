/* the envelope tool: The envelope of each trace, or its Hilbert quadrature.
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
#include "pocketfft/pocketfft.h"
#include "tools.h"

static int fail_msg(const char *msg)
{
    fprintf(stderr, "envelope: %s\n", msg);
    return 1;
}

int gb_tool_envelope(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    double   *cx   = NULL;
    cfft_plan plan = NULL;
    int       hilb, nin, i, k;
    int64_t   total, ntr, tr;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("envelope"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("envelope", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("envelope"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("envelope %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("envelope"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    hilb = gbcli_bool(&a, "hilbert", 0);

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("envelope", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        rc = fail_msg("float data only; run dd first");
        goto done;
    }

    nin = gb_axis_get(in, 1).n;
    if (gb_ndim(in) < 1 || nin < 2) {
        rc = fail_msg("axis 1 needs at least two samples for an "
                      "analytic signal");
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        rc = fail_msg("the input holds nothing to transform");
        goto done;
    }
    ntr  = total / nin;
    data = malloc((size_t)total * sizeof *data);
    cx   = malloc((size_t)nin * 2 * sizeof *cx);
    plan = make_cfft_plan((size_t)nin);
    if (data == NULL || cx == NULL || plan == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("envelope", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    for (tr = 0; tr < ntr; tr++) {
        float *trace = data + tr * nin;

        for (i = 0; i < nin; i++) {
            cx[2 * i]     = trace[i];
            cx[2 * i + 1] = 0.0;
        }
        if (cfft_forward(plan, cx, 1.0) != 0) {
            rc = fail_msg("the transform failed (out of memory)");
            goto done;
        }
        /* the analytic weights: keep bin 0 (and the nyquist bin of an
         * even length), double 0 < k < n/2, zero the rest. */
        for (k = 1; k < nin; k++) {
            if (2 * k < nin) {
                cx[2 * k]     *= 2.0;
                cx[2 * k + 1] *= 2.0;
            } else if (2 * k > nin) {
                cx[2 * k]     = 0.0;
                cx[2 * k + 1] = 0.0;
            }
        }
        if (cfft_backward(plan, cx, 1.0 / (double)nin) != 0) {
            rc = fail_msg("the transform failed (out of memory)");
            goto done;
        }
        for (i = 0; i < nin; i++)
            trace[i] = hilb
                     ? (float)cx[2 * i + 1]
                     : (float)sqrt(cx[2 * i]     * cx[2 * i]
                                 + cx[2 * i + 1] * cx[2 * i + 1]);
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("envelope", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("envelope"), &a, 1, &e) != 0) {
        rc = gbcli_fail("envelope", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("envelope", &e);
        goto done;
    }
    if (gb_write_floats(out, data, (size_t)total, &e) < 0) {
        rc = gbcli_fail("envelope", &e);
        goto done;
    }

done:
    free(data);
    free(cx);
    if (plan) destroy_cfft_plan(plan);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("envelope", &e);
    gbcli_free(&a);
    return rc;
}
