/* the histogram tool: Count every value of the input into bins.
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
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "tools.h"

int gb_tool_histogram(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    int32_t  *cnt  = NULL;
    gb_axis   oax;
    double    lo, hi, width;
    int64_t   total, i, dropped;
    int       nbin, k;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("histogram"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("histogram", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("histogram"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("histogram %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("histogram"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    nbin = gbcli_int(&a, "n1", 101);
    if (nbin < 1) {
        fprintf(stderr, "histogram: n1=%d bins is not a histogram\n", nbin);
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("histogram", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr, "histogram: float data only; run dd first\n");
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        fprintf(stderr, "histogram: the input holds nothing to count\n");
        rc = 1;
        goto done;
    }
    data = malloc((size_t)total * sizeof *data);
    cnt  = calloc((size_t)nbin, sizeof *cnt);
    if (data == NULL || cnt == NULL) {
        fprintf(stderr, "histogram: out of memory\n");
        rc = 1;
        goto done;
    }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("histogram", &e); goto done; }
    if (got < (ssize_t)total) {
        fprintf(stderr, "histogram: the input ended early\n");
        rc = 1;
        goto done;
    }

    if (gbcli_has(&a, "min")) {
        lo = gbcli_float(&a, "min", 0.0);
    } else {
        lo = data[0];
        for (i = 1; i < total; i++)
            if (data[i] < lo) lo = data[i];
    }
    if (gbcli_has(&a, "max")) {
        hi = gbcli_float(&a, "max", 0.0);
    } else {
        hi = data[0];
        for (i = 1; i < total; i++)
            if (data[i] > hi) hi = data[i];
    }
    if (lo >= hi) {
        if (gbcli_has(&a, "min") || gbcli_has(&a, "max"))
            fprintf(stderr, "histogram: min=%g is not below max=%g\n",
                    lo, hi);
        else
            fprintf(stderr, "histogram: the data is constant at %g; "
                    "give min= and max= to bin it\n", lo);
        rc = 1;
        goto done;
    }
    width = (hi - lo) / (double)nbin;

    dropped = 0;
    for (i = 0; i < total; i++) {
        double v = data[i];

        if (v < lo || v > hi) {
            dropped++;
            continue;
        }
        k = (int)((v - lo) / width);
        if (k >= nbin) k = nbin - 1;    /* the top bin is closed */
        cnt[k]++;
    }
    if (dropped > 0)
        fprintf(stderr, "histogram: %lld values outside [%g, %g] "
                "dropped\n", (long long)dropped, lo, hi);

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("histogram", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("histogram"), &a, 1, &e) != 0) {
        rc = gbcli_fail("histogram", &e);
        goto done;
    }
    oax.n     = nbin;
    oax.d     = gb_snap(width);
    oax.o     = gb_snap(lo + width / 2.0);
    oax.label = "Value";
    oax.unit  = NULL;
    if (gb_format_set(out, GB_NATIVE_INT, &e) != 0 ||
        gb_axis_set(out, 1, oax, &e) != 0) {
        rc = gbcli_fail("histogram", &e);
        goto done;
    }
    if (gb_write_ints(out, cnt, (size_t)nbin, &e) < 0) {
        rc = gbcli_fail("histogram", &e);
        goto done;
    }

done:
    free(data);
    free(cnt);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("histogram", &e);
    gbcli_free(&a);
    return rc;
}
