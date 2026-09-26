/* the stack tool: Collapse an axis to one sample.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated September 2026.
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
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

enum { ST_MEAN, ST_SUM, ST_RMS, ST_MIN, ST_MAX, ST_PROD };

int gb_tool_stack(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in  = NULL;
    gb_file    *out = NULL;
    float      *buf = NULL;
    double     *acc = NULL;
    const char *ops;
    int         op, axis, nd, ax, na, k;
    int64_t     inner, outer, t, i;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("stack"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("stack", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("stack"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("stack %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("stack"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    ops = gbcli_str(&a, "op", "mean");
    if (strcmp(ops, "mean") == 0)      op = ST_MEAN;
    else if (strcmp(ops, "sum") == 0)  op = ST_SUM;
    else if (strcmp(ops, "rms") == 0)  op = ST_RMS;
    else if (strcmp(ops, "min") == 0)  op = ST_MIN;
    else if (strcmp(ops, "max") == 0)  op = ST_MAX;
    else if (strcmp(ops, "prod") == 0) op = ST_PROD;
    else {
        fprintf(stderr, "stack: no op named '%s'\n", ops);
        gbcli_free(&a);
        return 1;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("stack", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr, "stack: float data only; run dd first\n");
        rc = 1;
        goto done;
    }

    nd   = gb_ndim(in);
    axis = gbcli_int(&a, "axis", 2);
    if (axis < 1 || axis > nd) {
        fprintf(stderr, "stack: axis=%d outside the input's %d\n",
                axis, nd);
        rc = 1;
        goto done;
    }
    na = gb_axis_get(in, axis).n;
    if (na == 0) {
        fprintf(stderr, "stack: axis %d holds no samples to stack\n", axis);
        rc = 1;
        goto done;
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("stack", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("stack"), &a, 1, &e) != 0) {
        rc = gbcli_fail("stack", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("stack", &e);
        goto done;
    }
    {
        gb_axis oax = gb_axis_get(in, axis);

        oax.n = 1;
        if (gb_axis_set(out, axis, oax, &e) != 0) {
            rc = gbcli_fail("stack", &e);
            goto done;
        }
    }

    inner = 1;
    for (ax = 1; ax < axis; ax++) inner *= gb_axis_get(in, ax).n;
    outer = 1;
    for (ax = axis + 1; ax <= nd; ax++) outer *= gb_axis_get(in, ax).n;

    if ((uint64_t)inner > SIZE_MAX / sizeof *acc) {
        fprintf(stderr, "stack: block too large\n");
        rc = 1;
        goto done;
    }
    buf = malloc((size_t)inner * sizeof *buf);
    acc = malloc((size_t)inner * sizeof *acc);
    if (buf == NULL || acc == NULL) {
        fprintf(stderr, "stack: out of memory\n");
        rc = 1;
        goto done;
    }

    for (t = 0; t < outer; t++) {
        for (k = 0; k < na; k++) {
            got = gb_read_floats(in, buf, (size_t)inner, &e);
            if (got < 0) { rc = gbcli_fail("stack", &e); goto done; }
            if (got < (ssize_t)inner) {
                fprintf(stderr, "stack: the input ended early\n");
                rc = 1;
                goto done;
            }
            for (i = 0; i < inner; i++) {
                double v = (double)buf[i];

                if (k == 0) {
                    acc[i] = op == ST_RMS ? v * v : v;
                } else if (op == ST_MIN) {
                    if (v < acc[i]) acc[i] = v;
                } else if (op == ST_MAX) {
                    if (v > acc[i]) acc[i] = v;
                } else if (op == ST_PROD) {
                    acc[i] *= v;
                } else {
                    acc[i] += op == ST_RMS ? v * v : v;
                }
            }
        }
        for (i = 0; i < inner; i++) {
            double v = acc[i];

            if (op == ST_MEAN)      v /= (double)na;
            else if (op == ST_RMS)  v = sqrt(v / (double)na);
            buf[i] = (float)v;
        }
        if (gb_write_floats(out, buf, (size_t)inner, &e) < 0) {
            rc = gbcli_fail("stack", &e);
            goto done;
        }
    }

done:
    free(buf);
    free(acc);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("stack", &e);
    gbcli_free(&a);
    return rc;
}
