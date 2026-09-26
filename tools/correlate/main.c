/* the correlate tool: Cross-correlate traces along axis 1 onto a lag axis.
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
#include "gbutil.h"
#include "tools.h"

static int fail_msg(const char *msg)
{
    fprintf(stderr, "correlate: %s\n", msg);
    return 1;
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

static int float_format(const gb_file *f)
{
    gb_format fmt = gb_format_get(f);

    return fmt == GB_NATIVE_FLOAT || fmt == GB_XDR_FLOAT ||
           fmt == GB_ASCII_FLOAT;
}

int gb_tool_correlate(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *fa   = NULL;
    gb_file  *fb   = NULL;
    gb_file  *out  = NULL;
    float    *da   = NULL;
    float    *db   = NULL;
    float    *res  = NULL;
    gb_axis   axa, axb, oax;
    int64_t   total, ntr, tr;
    int       na, nb, maxlag, nlag, one_b, i, l;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("correlate"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("correlate", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("correlate"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("correlate %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("correlate"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    if (gbcli_ninput(&a) < 2) {
        rc = fail_msg("two inputs to correlate");
        goto done;
    }

    fa = gb_open_read(gbcli_input(&a, 0), &e);
    if (fa == NULL) { rc = gbcli_fail("correlate", &e); goto done; }
    fb = gb_open_read(gbcli_input(&a, 1), &e);
    if (fb == NULL) { rc = gbcli_fail("correlate", &e); goto done; }

    if (!float_format(fa) || !float_format(fb)) {
        rc = fail_msg("float data only; run dd first");
        goto done;
    }

    axa = gb_axis_get(fa, 1);
    axb = gb_axis_get(fb, 1);
    na  = axa.n;
    nb  = axb.n;
    if (gb_ndim(fa) < 1 || na < 1) {
        rc = fail_msg("the first input has no axis 1 to correlate along");
        goto done;
    }
    if (!(axa.d > 0.0)) {
        rc = fail_msg("axis 1 has no positive sampling interval (d1); "
                      "put d1= first");
        goto done;
    }
    if (axb.d != axa.d) {
        char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

        fprintf(stderr, "correlate: the second input's d1=%s is not the "
                "first's d1=%s\n", num(b1, axb.d), num(b2, axa.d));
        rc = 1;
        goto done;
    }

    total = gb_size(fa);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        rc = fail_msg("the first input holds nothing to correlate");
        goto done;
    }
    ntr   = total / na;
    one_b = gb_size(fb) == (int64_t)nb;
    if (!one_b && (gb_size(fb) != total || nb != na)) {
        rc = fail_msg("the second input must be one trace or the "
                      "first's shape exactly");
        goto done;
    }

    maxlag = gbcli_int(&a, "maxlag",
                       (na < nb ? na : nb) - 1);
    if (maxlag < 0) {
        fprintf(stderr, "correlate: maxlag=%d must not be negative\n",
                maxlag);
        rc = 1;
        goto done;
    }
    if (maxlag > (na > nb ? na : nb) - 1) {
        fprintf(stderr, "correlate: maxlag=%d is past any overlap of "
                "%d and %d samples\n", maxlag, na, nb);
        rc = 1;
        goto done;
    }
    nlag = 2 * maxlag + 1;

    da  = malloc((size_t)total * sizeof *da);
    db  = malloc((size_t)gb_size(fb) * sizeof *db);
    res = malloc((size_t)ntr * (size_t)nlag * sizeof *res);
    if (da == NULL || db == NULL || res == NULL) {
        rc = fail_msg("out of memory");
        goto done;
    }

    got = gb_read_floats(fa, da, (size_t)total, &e);
    if (got < (ssize_t)total) {
        rc = got < 0 ? gbcli_fail("correlate", &e)
                     : fail_msg("the first input ended early");
        goto done;
    }
    got = gb_read_floats(fb, db, (size_t)gb_size(fb), &e);
    if (got < (ssize_t)gb_size(fb)) {
        rc = got < 0 ? gbcli_fail("correlate", &e)
                     : fail_msg("the second input ended early");
        goto done;
    }

    for (tr = 0; tr < ntr; tr++) {
        const float *pa = da + tr * na;
        const float *pb = one_b ? db : db + tr * nb;
        float       *dst = res + tr * nlag;

        for (l = -maxlag; l <= maxlag; l++) {
            double acc = 0.0;

            for (i = 0; i < nb; i++) {
                int j = i + l;

                if (j >= 0 && j < na)
                    acc += (double)pa[j] * (double)pb[i];
            }
            dst[l + maxlag] = (float)acc;
        }
    }

    out = gb_open_write(gbcli_output(&a, 2), &e);
    if (out == NULL) { rc = gbcli_fail("correlate", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("correlate"), &a, 2, &e) != 0) {
        rc = gbcli_fail("correlate", &e);
        goto done;
    }
    if (gb_copy_meta(fa, out, &e) != 0) {
        rc = gbcli_fail("correlate", &e);
        goto done;
    }
    oax       = axa;
    oax.n     = nlag;
    oax.o     = gb_snap(axa.o - axb.o - (double)maxlag * axa.d);
    oax.label = "Lag";
    if (gb_axis_set(out, 1, oax, &e) != 0) {
        rc = gbcli_fail("correlate", &e);
        goto done;
    }
    if (gb_write_floats(out, res, (size_t)ntr * (size_t)nlag, &e) < 0) {
        rc = gbcli_fail("correlate", &e);
        goto done;
    }

done:
    free(da);
    free(db);
    free(res);
    gb_close(fa, &e);
    gb_close(fb, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("correlate", &e);
    gbcli_free(&a);
    return rc;
}
