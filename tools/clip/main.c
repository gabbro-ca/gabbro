/* the clip tool: Clip amplitudes to a symmetric or one-sided range.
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
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

int gb_tool_clip(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    double    clip, lower, upper;
    float     lo, hi;
    int       have_clip, have_lo, have_hi;
    int64_t   total, i;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("clip"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("clip", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("clip"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("clip %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("clip"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    have_clip = gbcli_has(&a, "clip");
    have_lo   = gbcli_has(&a, "lower");
    have_hi   = gbcli_has(&a, "upper");
    if (have_clip && (have_lo || have_hi)) {
        fprintf(stderr,
                "clip: clip= and lower=/upper= are two grammars; use one\n");
        rc = 1;
        goto done;
    }
    if (!have_clip && !have_lo && !have_hi) {
        fprintf(stderr, "clip: no clip=, lower=, or upper= says where "
                "to clip\n");
        rc = 1;
        goto done;
    }
    if (have_clip) {
        clip = gbcli_float(&a, "clip", 0.0);
        if (clip < 0.0) {
            fprintf(stderr, "clip: clip= must not be negative; "
                    "lower=/upper= take a signed range\n");
            rc = 1;
            goto done;
        }
        lower = -clip;
        upper =  clip;
        have_lo = have_hi = 1;
    } else {
        lower = gbcli_float(&a, "lower", 0.0);
        upper = gbcli_float(&a, "upper", 0.0);
        if (have_lo && have_hi && lower > upper) {
            fprintf(stderr, "clip: lower= is above upper=, an empty "
                    "range\n");
            rc = 1;
            goto done;
        }
    }
    lo = (float)lower;
    hi = (float)upper;

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("clip", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr, "clip: float data only; run dd first\n");
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        fprintf(stderr, "clip: the input holds nothing to clip\n");
        rc = 1;
        goto done;
    }
    data = malloc((size_t)total * sizeof *data);
    if (data == NULL) {
        fprintf(stderr, "clip: out of memory\n");
        rc = 1;
        goto done;
    }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("clip", &e); goto done; }
    if (got < (ssize_t)total) {
        fprintf(stderr, "clip: the input ended early\n");
        rc = 1;
        goto done;
    }

    for (i = 0; i < total; i++) {
        if (have_lo && data[i] < lo) data[i] = lo;
        if (have_hi && data[i] > hi) data[i] = hi;
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("clip", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("clip"), &a, 1, &e) != 0) {
        rc = gbcli_fail("clip", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("clip", &e);
        goto done;
    }
    if (gb_write_floats(out, data, (size_t)total, &e) < 0) {
        rc = gbcli_fail("clip", &e);
        goto done;
    }

done:
    free(data);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("clip", &e);
    gbcli_free(&a);
    return rc;
}
