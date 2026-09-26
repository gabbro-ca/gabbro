/* the convolve tool: Convolve each trace with a filter along axis 1.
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
    fprintf(stderr, "convolve: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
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

static int float_format(const gb_file *f)
{
    gb_format fmt = gb_format_get(f);

    return fmt == GB_NATIVE_FLOAT || fmt == GB_XDR_FLOAT ||
           fmt == GB_ASCII_FLOAT;
}

int gb_tool_convolve(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *fin  = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    float    *flt  = NULL;
    float    *res  = NULL;
    gb_axis   ax1, axf;
    double    lag;
    int64_t   total, ntr, tr;
    int       nin, nf, lag0, i, k;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("convolve"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("convolve", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("convolve"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("convolve %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("convolve"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (gbcli_ninput(&a) < 2) {
        rc = fail_msg("two inputs: the data and the filter");
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("convolve", &e); goto done; }
    fin = gb_open_read(gbcli_input(&a, 1), &e);
    if (fin == NULL) { rc = gbcli_fail("convolve", &e); goto done; }

    if (!float_format(in) || !float_format(fin)) {
        rc = fail_msg("float data only; run dd first");
        goto done;
    }

    ax1 = gb_axis_get(in, 1);
    axf = gb_axis_get(fin, 1);
    nin = ax1.n;
    nf  = axf.n;
    if (gb_ndim(in) < 1 || nin < 1) {
        rc = fail_msg("the input has no axis 1 to convolve along");
        goto done;
    }
    if (nf < 1 || gb_size(fin) != (int64_t)nf) {
        rc = fail_msg("the filter must hold a single trace");
        goto done;
    }
    if (!(ax1.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1); "
                      "put d1= first");
        goto done;
    }
    if (axf.d != ax1.d) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "convolve: the filter's d1=%s is not the "
                "data's d1=%s\n", num(b1, axf.d), num(b2, ax1.d));
        rc = 1;
        goto done;
    }
    lag = axf.o / ax1.d;
    if (!isfinite(lag)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "convolve: the filter's o1=%s is not finite\n",
                num(b1, axf.o));
        rc = 1;
        goto done;
    }
    lag0 = sat_int(floor(lag + 0.5));
    if (fabs(lag - (double)lag0) > 1e-6) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "convolve: the filter's o1=%s does not land on "
                "the data's grid of d1=%s\n", num(b1, axf.o), num(b2, ax1.d));
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        rc = fail_msg("the input holds nothing to convolve");
        goto done;
    }
    ntr  = total / nin;
    data = malloc((size_t)total * sizeof *data);
    flt  = malloc((size_t)nf * sizeof *flt);
    res  = malloc((size_t)total * sizeof *res);
    if (data == NULL || flt == NULL || res == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = gb_read_floats(fin, flt, (size_t)nf, &e);
    if (got < (ssize_t)nf) {
        rc = got < 0 ? gbcli_fail("convolve", &e)
                     : fail_msg("the filter ended early");
        goto done;
    }
    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("convolve", &e); goto done; }
    if (got < (ssize_t)total) {
        rc = fail_msg("the input ended early");
        goto done;
    }

    for (tr = 0; tr < ntr; tr++) {
        const float *src = data + tr * nin;
        float       *dst = res  + tr * nin;

        for (i = 0; i < nin; i++) {
            double acc = 0.0;

            for (k = 0; k < nf; k++) {
                int j = i - lag0 - k;

                if (j >= 0 && j < nin)
                    acc += (double)flt[k] * (double)src[j];
            }
            dst[i] = (float)acc;
        }
    }

    out = gb_open_write(gbcli_output(&a, 2), &e);
    if (out == NULL) { rc = gbcli_fail("convolve", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("convolve"), &a, 2, &e) != 0) {
        rc = gbcli_fail("convolve", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("convolve", &e);
        goto done;
    }
    if (gb_write_floats(out, res, (size_t)total, &e) < 0) {
        rc = gbcli_fail("convolve", &e);
        goto done;
    }

done:
    free(data);
    free(flt);
    free(res);
    gb_close(in, &e);
    gb_close(fin, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("convolve", &e);
    gbcli_free(&a);
    return rc;
}
