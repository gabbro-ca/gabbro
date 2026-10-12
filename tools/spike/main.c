/* the spike tool: Generate a hypercube of spikes on a zero background.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated October 2026.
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
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "fmt.h"
#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

int gb_tool_spike(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *out = NULL;
    double   *mag = NULL;
    double   *kd  = NULL;     /* one parsed k list, reused per axis */
    int      *k[GB_MAX_DIM + 1];
    int       n[GB_MAX_DIM + 1];
    float    *trace = NULL;
    int       nd, ax, s, nsp;
    int64_t   ntr, t;
    int       rc = 0;

    for (ax = 0; ax <= GB_MAX_DIM; ax++) k[ax] = NULL;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("spike"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("spike", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("spike"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("spike %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("spike"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (!gbcli_has(&a, "n1")) {
        fprintf(stderr, "spike: n1 is required\n");
        gbcli_free(&a);
        return 1;
    }

    /* the highest axis given explicitly fixes the dimensionality;
     * axes below it that were not given default to length one. */
    nd = 1;
    for (ax = 1; ax <= GB_MAX_DIM; ax++) {
        char key[16];

        snprintf(key, sizeof key, "n%d", ax);
        if (gbcli_has(&a, key)) nd = ax;
    }
    for (ax = 1; ax <= nd; ax++) {
        char key[16];

        snprintf(key, sizeof key, "n%d", ax);
        n[ax] = gbcli_int(&a, key, 1);
        if (n[ax] < 1) {
            fprintf(stderr, "spike: %s=%d must be positive\n", key, n[ax]);
            rc = 1;
            goto done;
        }
    }
    if (gb_shape_size(n + 1, nd) < 0) {
        fprintf(stderr, "spike: the product n1*..*n%d overflows int64\n", nd);
        rc = 1;
        goto done;
    }

    nsp = gbcli_int(&a, "nsp", 1);
    if (nsp < 0) {
        fprintf(stderr, "spike: nsp=%d must not be negative\n", nsp);
        rc = 1;
        goto done;
    }

    /* every list is validated before the output exists, so a bad
     * parameter leaves nothing behind. */
    if (nsp > 0) {
        mag = malloc((size_t)nsp * sizeof *mag);
        kd  = malloc((size_t)nsp * sizeof *kd);
        if (mag == NULL || kd == NULL) {
            fprintf(stderr, "spike: out of memory\n");
            rc = 1;
            goto done;
        }
        if (gbcli_list("spike", "mag",
                       gbcli_str(&a, "mag", "1"), nsp, mag) != 0) {
            rc = 1;
            goto done;
        }
        for (ax = 1; ax <= nd; ax++) {
            char key[16];

            snprintf(key, sizeof key, "k%d", ax);
            if (gbcli_list("spike", key,
                           gbcli_str(&a, key, "0"), nsp, kd) != 0) {
                rc = 1;
                goto done;
            }
            k[ax] = malloc((size_t)nsp * sizeof **k);
            if (k[ax] == NULL) {
                fprintf(stderr, "spike: out of memory\n");
                rc = 1;
                goto done;
            }
            for (s = 0; s < nsp; s++) {
                k[ax][s] = (int)kd[s];
                if ((double)k[ax][s] != kd[s] ||
                    k[ax][s] < 0 || k[ax][s] > n[ax]) {
                    char num[GB_NUM_MAX];

                    gb_fmt_double(num, sizeof num, kd[s]);
                    fprintf(stderr,
                            "spike: %s=%s outside 0..n%d=%d\n",
                            key, num, ax, n[ax]);
                    rc = 1;
                    goto done;
                }
            }
        }
    }

    out = gb_open_write(gbcli_output(&a, 0), &e);
    if (out == NULL) { rc = gbcli_fail("spike", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("spike"), &a, 0, &e) != 0) {
        rc = gbcli_fail("spike", &e);
        goto done;
    }

    for (ax = 1; ax <= nd; ax++) {
        char    dkey[16], okey[16], lkey[16], ukey[16];
        gb_axis axis;

        snprintf(dkey, sizeof dkey, "d%d",     ax);
        snprintf(okey, sizeof okey, "o%d",     ax);
        snprintf(lkey, sizeof lkey, "label%d", ax);
        snprintf(ukey, sizeof ukey, "unit%d",  ax);
        axis.n     = n[ax];
        axis.d     = gbcli_float(&a, dkey, ax == 1 ? 0.004 : 0.1);
        axis.o     = gbcli_float(&a, okey, 0.0);
        /* an axis is laid out by its interval: zero gives every sample
         * one coordinate, and a negative one reverses an axis this
         * tool has no reason to reverse (reverse does that), so both
         * are refused rather than written. */
        if (!(axis.d > 0.0)) {
            char b1[GB_NUM_MAX];

            fprintf(stderr, "spike: %s=%s must be positive\n", dkey,
                    gb_fmt_double(b1, sizeof b1, axis.d) < 0 ? "?" : b1);
            rc = 1;
            goto done;
        }
        axis.label = gbcli_str(&a, lkey, ax == 1 ? "Time" : "Distance");
        axis.unit  = gbcli_str(&a, ukey, ax == 1 ? "s"    : "km");
        if (gb_axis_set(out, ax, axis, &e) != 0) {
            rc = gbcli_fail("spike", &e);
            goto done;
        }
    }

    trace = malloc((size_t)n[1] * sizeof *trace);
    if (trace == NULL) {
        fprintf(stderr, "spike: out of memory\n");
        rc = 1;
        goto done;
    }

    ntr = 1;
    for (ax = 2; ax <= nd; ax++) ntr *= n[ax];

    for (t = 0; t < ntr; t++) {
        int64_t rest = t;
        int     idx[GB_MAX_DIM + 1];
        int     i;

        for (ax = 2; ax <= nd; ax++) {
            idx[ax] = (int)(rest % n[ax]) + 1;
            rest   /= n[ax];
        }
        memset(trace, 0, (size_t)n[1] * sizeof *trace);
        for (s = 0; s < nsp; s++) {
            int hit = 1;

            for (ax = 2; ax <= nd; ax++)
                if (k[ax][s] != 0 && k[ax][s] != idx[ax]) { hit = 0; break; }
            if (!hit) continue;
            if (k[1][s] == 0)
                for (i = 0; i < n[1]; i++) trace[i] += (float)mag[s];
            else
                trace[k[1][s] - 1] += (float)mag[s];
        }
        if (gb_write_floats(out, trace, (size_t)n[1], &e) < 0) {
            rc = gbcli_fail("spike", &e);
            goto done;
        }
    }

done:
    free(trace);
    free(mag);
    free(kd);
    for (ax = 0; ax <= GB_MAX_DIM; ax++) free(k[ax]);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("spike", &e);
    gbcli_free(&a);
    return rc;
}
