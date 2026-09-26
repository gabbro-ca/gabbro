/* the dix tool: Interval velocity from rms velocity, and back.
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
    fprintf(stderr, "dix: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

int gb_tool_dix(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    gb_axis   ax1;
    int       inverse, n1, i;
    int64_t   total, ntr, tr;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("dix"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("dix", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("dix"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("dix %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("dix"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    inverse = gbcli_bool(&a, "inv", 0);

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("dix", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        rc = fail_msg("float data only; run dd first");
        goto done;
    }

    ax1 = gb_axis_get(in, 1);
    n1  = ax1.n;
    if (gb_ndim(in) < 1 || n1 < 1) {
        rc = fail_msg("the input has no axis 1 to invert along");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1); "
                      "put d1= first");
        goto done;
    }
    if (!(ax1.o >= 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "dix: the time axis starts at o1=%s; Dix wants "
                "zero-offset time, at or after zero\n", num(b1, ax1.o));
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        rc = fail_msg("the input holds nothing to invert");
        goto done;
    }
    ntr  = total / n1;
    data = malloc((size_t)total * sizeof *data);
    if (data == NULL) { rc = fail_msg("out of memory"); goto done; }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("dix", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    for (tr = 0; tr < ntr; tr++) {
        float *v = data + tr * n1;

        for (i = 0; i < n1; i++) {
            if (!(v[i] > 0.0f)) {
                char b1[GB_NUM_MAX];

                fprintf(stderr, "dix: trace %lld holds %s at sample "
                        "%d, not a velocity\n", (long long)(tr + 1),
                        num(b1, v[i]), i + 1);
                rc = 1;
                goto done;
            }
        }

        if (!inverse) {
            /* rms to interval: vint^2 is the slope of w = t vrms^2,
             * the first sample keeping its rms value. walk from the
             * deep end so each step still reads the rms pair. */
            for (i = n1 - 1; i >= 1; i--) {
                double t1 = ax1.o + (double)i * ax1.d;
                double t0 = t1 - ax1.d;
                double dw = t1 * (double)v[i] * (double)v[i]
                          - t0 * (double)v[i - 1] * (double)v[i - 1];

                if (!(dw > 0.0)) {
                    fprintf(stderr, "dix: trace %lld falls too fast "
                            "into sample %d: Dix gives a negative "
                            "squared interval velocity there\n",
                            (long long)(tr + 1), i + 1);
                    rc = 1;
                    goto done;
                }
                v[i] = (float)sqrt(dw / ax1.d);
            }
        } else {
            /* interval to rms: accumulate w and read it back. the
             * first sample is its own rms (w = t v^2 either way). */
            double w = (ax1.o) * (double)v[0] * (double)v[0];

            for (i = 1; i < n1; i++) {
                double t = ax1.o + (double)i * ax1.d;

                w += (double)v[i] * (double)v[i] * ax1.d;
                v[i] = (float)sqrt(w / t);
            }
        }
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("dix", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("dix"), &a, 1, &e) != 0) {
        rc = gbcli_fail("dix", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("dix", &e);
        goto done;
    }
    if (gb_write_floats(out, data, (size_t)total, &e) < 0) {
        rc = gbcli_fail("dix", &e);
        goto done;
    }

done:
    free(data);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("dix", &e);
    gbcli_free(&a);
    return rc;
}
