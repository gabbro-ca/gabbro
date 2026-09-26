/* the gain tool: Programmed gain along axis 1: t-power, exponential, and amplitude power.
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

#define CHUNK 65536     /* floats held at a time */

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

/* refuse a value the tool computes with when it is nan or inf: it
 * would write a nan output with exit 0, or index with it. */
static int need_finite(const char *key, double v)
{
    char b[GB_NUM_MAX];

    if (isfinite(v)) return 0;
    fprintf(stderr, "gain: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

int gb_tool_gain(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *buf  = NULL;
    double   *fac  = NULL;
    gb_axis   ax1;
    double    tpow, epow, gpow;
    int64_t   total, left, k;
    int       n1, i;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("gain"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("gain", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("gain"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("gain %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("gain"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    tpow = gbcli_float(&a, "tpow", 0.0);
    epow = gbcli_float(&a, "epow", 0.0);
    gpow = gbcli_float(&a, "gpow", 1.0);
    if (need_finite("tpow", tpow) || need_finite("epow", epow) ||
        need_finite("gpow", gpow)) {
        rc = 1;
        goto done;
    }
    if (tpow == 0.0 && epow == 0.0 && gpow == 1.0) {
        fprintf(stderr, "gain: tpow=0 epow=0 gpow=1 changes nothing\n");
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("gain", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr, "gain: float data only; run dd first\n");
        rc = 1;
        goto done;
    }

    ax1 = gb_axis_get(in, 1);
    n1  = ax1.n;
    if (gb_ndim(in) < 1 || n1 < 1) {
        fprintf(stderr, "gain: the input has no axis 1 to gain along\n");
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        fprintf(stderr, "gain: the input holds nothing to gain\n");
        rc = 1;
        goto done;
    }
    buf = malloc(CHUNK * sizeof *buf);
    fac = malloc((size_t)n1 * sizeof *fac);
    if (buf == NULL || fac == NULL) {
        fprintf(stderr, "gain: out of memory\n");
        rc = 1;
        goto done;
    }

    for (i = 0; i < n1; i++) {
        double t = ax1.o + (double)i * ax1.d;

        fac[i] = exp(epow * t);
        if (tpow != 0.0)
            fac[i] *= t > 0.0 ? pow(t, tpow) : 0.0;
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("gain", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("gain"), &a, 1, &e) != 0) {
        rc = gbcli_fail("gain", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("gain", &e);
        goto done;
    }

    /* one pass, a chunk at a time, i the sample's place on axis 1
     * carried across chunks: a pipe cannot be measured at open, so a
     * short stream is found here, after the output exists, and the
     * refusal discards it. */
    left = total;
    i    = 0;
    while (left > 0) {
        size_t want = left > CHUNK ? CHUNK : (size_t)left;

        got = gb_read_floats(in, buf, want, &e);
        if (got < 0) { rc = gbcli_fail("gain", &e); goto done; }
        if ((size_t)got < want) {
            fprintf(stderr, "gain: the input ended early\n");
            rc = 1;
            goto done;
        }
        for (k = 0; k < got; k++) {
            double v = (double)buf[k] * fac[i];

            if (gpow != 1.0)
                v = v > 0.0 ?  pow( v, gpow)
                  : v < 0.0 ? -pow(-v, gpow)
                  : 0.0;
            buf[k] = (float)v;
            if (++i == n1) i = 0;
        }
        if (gb_write_floats(out, buf, (size_t)got, &e) < 0) {
            rc = gbcli_fail("gain", &e);
            goto done;
        }
        left -= got;
    }

done:
    free(buf);
    free(fac);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("gain", &e);
    gbcli_free(&a);
    return rc;
}
