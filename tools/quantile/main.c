/* the quantile tool: Percentiles of the whole input, one value per request.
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
#include "tools.h"

#define MAX_PCT 128

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

static int cmp_float(const void *pa, const void *pb)
{
    float x = *(const float *)pa;
    float y = *(const float *)pb;

    return x < y ? -1 : x > y ? 1 : 0;
}

int gb_tool_quantile(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in   = NULL;
    gb_file    *out  = NULL;
    float      *data = NULL;
    float      *res  = NULL;
    gb_axis     oax;
    char        b1[GB_NUM_MAX];
    double      pct[MAX_PCT];
    const char *pct_s, *p;
    int         npct, use_abs, k;
    int64_t     total, nfin, i;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("quantile"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("quantile", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("quantile"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("quantile %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("quantile"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    use_abs = gbcli_bool(&a, "abs", 0);
    pct_s   = gbcli_str(&a, "pct", "50");
    npct    = 1;
    for (p = pct_s; *p; p++)
        if (*p == ',') npct++;
    if (npct > MAX_PCT) {
        fprintf(stderr, "quantile: pct= holds %d entries; at most %d\n",
                npct, MAX_PCT);
        rc = 1;
        goto done;
    }
    if (gbcli_list("quantile", "pct", pct_s, npct, pct) != 0) {
        rc = 1;
        goto done;
    }
    for (k = 0; k < npct; k++) {
        if (!(pct[k] >= 0.0 && pct[k] <= 100.0)) {
            fprintf(stderr, "quantile: pct=%s is not between 0 and "
                    "100\n", num(b1, pct[k]));
            rc = 1;
            goto done;
        }
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("quantile", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr, "quantile: float data only; run dd first\n");
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        fprintf(stderr, "quantile: the input holds nothing to rank\n");
        rc = 1;
        goto done;
    }
    data = malloc((size_t)total * sizeof *data);
    res  = malloc((size_t)npct * sizeof *res);
    if (data == NULL || res == NULL) {
        fprintf(stderr, "quantile: out of memory\n");
        rc = 1;
        goto done;
    }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("quantile", &e); goto done; }
    if (got < (ssize_t)total) {
        fprintf(stderr, "quantile: the input ended early\n");
        rc = 1;
        goto done;
    }

    /* a nan or inf is not an order statistic and would break the
     * sort's ordering: the finite values are packed to the front,
     * the rest counted and said, and the percentiles are of the
     * finite values alone. */
    nfin = 0;
    for (i = 0; i < total; i++) {
        float v = use_abs ? fabsf(data[i]) : data[i];

        if (isfinite(v)) data[nfin++] = v;
    }
    if (nfin < total)
        fprintf(stderr, "quantile: %lld nan or inf values left out; the "
                "percentiles are of the %lld finite values\n",
                (long long)(total - nfin), (long long)nfin);
    if (nfin == 0) {
        fprintf(stderr, "quantile: no value is finite; nothing to rank\n");
        rc = 1;
        goto done;
    }
    qsort(data, (size_t)nfin, sizeof *data, cmp_float);

    for (k = 0; k < npct; k++) {
        double  h  = pct[k] / 100.0 * (double)(nfin - 1);
        int64_t lo = (int64_t)h;
        double  f  = h - (double)lo;

        res[k] = lo + 1 < nfin
               ? (float)((1.0 - f) * (double)data[lo]
                       + f         * (double)data[lo + 1])
               : data[lo];
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("quantile", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("quantile"), &a, 1, &e) != 0) {
        rc = gbcli_fail("quantile", &e);
        goto done;
    }
    oax.n     = npct;
    oax.d     = 1.0;
    oax.o     = 0.0;
    oax.label = "Quantile";
    oax.unit  = NULL;
    if (gb_axis_set(out, 1, oax, &e) != 0) {
        rc = gbcli_fail("quantile", &e);
        goto done;
    }
    if (gb_write_floats(out, res, (size_t)npct, &e) < 0) {
        rc = gbcli_fail("quantile", &e);
        goto done;
    }

done:
    free(data);
    free(res);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("quantile", &e);
    gbcli_free(&a);
    return rc;
}
