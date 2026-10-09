/* the put tool: Set header keys, leaving the binary alone.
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

#define CHUNK 65536

/* the keys the container owns; putting them would let a header lie
 * about the binary beside it. */
static int reserved(const char *key)
{
    return strcmp(key, "in") == 0 || strcmp(key, "esize") == 0 ||
           strcmp(key, "data_format") == 0;
}

/* the universal options travel in the same dict as the bindings but
 * are not header keys. */
static int universal(const char *key)
{
    int i;

    for (i = 0; i < gb_universal_count; i++)
        if (strcmp(gb_universal_params[i].name, key) == 0) return 1;
    return 0;
}

int gb_tool_put(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in  = NULL;
    gb_file    *out = NULL;
    int         i, ax;
    int64_t     total, left;
    ssize_t     got;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("put"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("put", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("put"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("put %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("put"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("put", &e); goto done; }

    /* every check happens before the output exists. reshaping must
     * conserve the element count, with a binding's n winning over
     * the input's on each axis. */
    for (i = 0; i < gb_dict_count(&a.opt); i++) {
        const char *key = gb_dict_key_at(&a.opt, i);
        const char *val = gb_dict_val_at(&a.opt, i);
        double      dv;

        if (reserved(key)) {
            fprintf(stderr,
                    "put: %s describes the binary; dd changes that\n",
                    key);
            rc = 1;
            goto done;
        }
        /* d<k> and o<k> are the axis coordinates every reader parses
         * as numbers; a value that is not one would be written and
         * then silently replaced by the default on every read. */
        if ((key[0] == 'd' || key[0] == 'o') && key[1] >= '1' &&
            key[1] <= '9' && key[2] == '\0' && !gb_parse_double(val, &dv)) {
            fprintf(stderr, "put: %s=%s is not a number\n", key, val);
            rc = 1;
            goto done;
        }
    }
    total = 1;
    for (ax = 1; ax <= GB_MAX_DIM; ax++) {
        char key[16];
        int  n;

        snprintf(key, sizeof key, "n%d", ax);
        n = ax <= gb_ndim(in) ? gb_axis_get(in, ax).n : 1;
        if (gbcli_has(&a, key)) {
            n = gbcli_int(&a, key, -1);
            if (n < 1) {
                fprintf(stderr, "put: %s must be a positive count\n", key);
                rc = 1;
                goto done;
            }
        }
        total *= n;
    }
    if (total != gb_size(in)) {
        fprintf(stderr,
                "put: the axes multiply to %lld elements but the "
                "binary holds %lld; put never resizes\n",
                (long long)total, (long long)gb_size(in));
        rc = 1;
        goto done;
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("put", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("put"), &a, 1, &e) != 0) {
        rc = gbcli_fail("put", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("put", &e);
        goto done;
    }

    for (i = 0; i < gb_dict_count(&a.opt); i++) {
        const char *key = gb_dict_key_at(&a.opt, i);
        const char *val = gb_dict_val_at(&a.opt, i);
        char       *end;
        long long   iv;
        double      dv;

        if (universal(key)) continue;

        iv = strtoll(val, &end, 10);
        if (end != val && *end == '\0') {
            if (gb_put_int64(out, key, (int64_t)iv, &e) != 0) {
                rc = gbcli_fail("put", &e);
                goto done;
            }
            continue;
        }
        dv = strtod(val, &end);
        if (end != val && *end == '\0') {
            if (gb_put_float(out, key, dv, &e) != 0) {
                rc = gbcli_fail("put", &e);
                goto done;
            }
            continue;
        }
        if (gb_put_string(out, key, val, &e) != 0) {
            rc = gbcli_fail("put", &e);
            goto done;
        }
    }

    /* the count is the header's, not the stream's: a pipe cannot be
     * measured at open, so a short stream and a long one are both
     * found here, and neither is passed through under the declared
     * shape. */
    if (gb_format_get(in) == GB_ASCII_FLOAT) {
        float buf[4096];

        left = gb_size(in);
        while (left > 0) {
            size_t want = left > 4096 ? 4096 : (size_t)left;

            got = gb_read_floats(in, buf, want, &e);
            if (got < 0) { rc = gbcli_fail("put", &e); goto done; }
            if ((size_t)got < want) {
                fprintf(stderr, "put: the input ended early\n");
                rc = 1;
                goto done;
            }
            if (gb_write_floats(out, buf, (size_t)got, &e) < 0) {
                rc = gbcli_fail("put", &e);
                goto done;
            }
            left -= got;
        }
        got = gb_read_floats(in, buf, 1, &e);
    } else {
        unsigned char buf[CHUNK];

        if (gb_size(in) > INT64_MAX / (int64_t)gb_esize(in)) {
            fprintf(stderr, "put: the input's byte count overflows int64\n");
            rc = 1;
            goto done;
        }
        left = gb_size(in) * (int64_t)gb_esize(in);
        while (left > 0) {
            size_t want = left > CHUNK ? CHUNK : (size_t)left;

            got = gb_read_raw(in, buf, want, &e);
            if (got < 0) { rc = gbcli_fail("put", &e); goto done; }
            if ((size_t)got < want) {
                fprintf(stderr, "put: the input ended early\n");
                rc = 1;
                goto done;
            }
            if (gb_write_raw(out, buf, (size_t)got, &e) < 0) {
                rc = gbcli_fail("put", &e);
                goto done;
            }
            left -= got;
        }
        got = gb_read_raw(in, buf, 1, &e);
    }
    if (got < 0) { rc = gbcli_fail("put", &e); goto done; }
    if (got > 0) {
        fprintf(stderr, "put: the input holds more than the header declares\n");
        rc = 1;
        goto done;
    }

done:
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("put", &e);
    gbcli_free(&a);
    return rc;
}
