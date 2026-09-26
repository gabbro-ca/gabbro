/* the threshold tool: Zero the small values, hard or soft.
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

enum { MODE_HARD, MODE_SOFT };

static int parse_mode(const char *s)
{
    if (strcmp(s, "hard") == 0) return MODE_HARD;
    if (strcmp(s, "soft") == 0) return MODE_SOFT;
    return -1;
}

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
    fprintf(stderr, "threshold: %s=%s is not finite\n", key, num(b, v));
    return 1;
}

int gb_tool_threshold(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in   = NULL;
    gb_file  *out  = NULL;
    float    *data = NULL;
    double    value;
    float     thr;
    int       mode;
    int64_t   total, i;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("threshold"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("threshold", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("threshold"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("threshold %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("threshold"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    mode = parse_mode(gbcli_str(&a, "mode", "hard"));
    if (mode < 0) {
        fprintf(stderr, "threshold: mode=%s is not hard or soft\n",
                gbcli_str(&a, "mode", "hard"));
        rc = 1;
        goto done;
    }
    if (!gbcli_has(&a, "value")) {
        fprintf(stderr, "threshold: no value= says where to threshold\n");
        rc = 1;
        goto done;
    }
    value = gbcli_float(&a, "value", 0.0);
    if (need_finite("value", value)) {
        rc = 1;
        goto done;
    }
    if (value < 0.0) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "threshold: value=%s is negative; the threshold "
                "is on |x|\n", num(b1, value));
        rc = 1;
        goto done;
    }
    if (value == 0.0) {
        fprintf(stderr, "threshold: value=0 changes nothing\n");
        rc = 1;
        goto done;
    }
    thr = (float)value;

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("threshold", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr, "threshold: float data only; run dd first\n");
        rc = 1;
        goto done;
    }

    total = gb_size(in);
    if (total <= 0 || (uint64_t)total > SIZE_MAX / sizeof(float)) {
        fprintf(stderr, "threshold: the input holds nothing to threshold\n");
        rc = 1;
        goto done;
    }
    data = malloc((size_t)total * sizeof *data);
    if (data == NULL) {
        fprintf(stderr, "threshold: out of memory\n");
        rc = 1;
        goto done;
    }

    got = gb_read_floats(in, data, (size_t)total, &e);
    if (got < 0) { rc = gbcli_fail("threshold", &e); goto done; }
    if (got < (ssize_t)total) {
        fprintf(stderr, "threshold: the input ended early\n");
        rc = 1;
        goto done;
    }

    for (i = 0; i < total; i++) {
        float v = data[i];
        float m = fabsf(v);

        if (m < thr)
            data[i] = 0.0f;
        else if (mode == MODE_SOFT)
            data[i] = v > 0.0f ? m - thr : thr - m;
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("threshold", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("threshold"), &a, 1, &e) != 0) {
        rc = gbcli_fail("threshold", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("threshold", &e);
        goto done;
    }
    if (gb_write_floats(out, data, (size_t)total, &e) < 0) {
        rc = gbcli_fail("threshold", &e);
        goto done;
    }

done:
    free(data);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("threshold", &e);
    gbcli_free(&a);
    return rc;
}
