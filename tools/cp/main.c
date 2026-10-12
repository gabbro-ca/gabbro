/* the cp tool: Copy a file, header and binary.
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

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define CHUNK 65536

int gb_tool_cp(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in  = NULL;
    gb_file    *out = NULL;
    const char *src;
    const char *dst;
    int64_t     left;
    ssize_t     got;
    int         rc  = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("cp"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("cp", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("cp"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("cp %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("cp"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    src = gbcli_input(&a, 0);
    /* `cp in.rsf out.rsf`: the second positional is the destination. */
    if (gbcli_output(&a, 1, &dst, &e) != 0) { rc = gbcli_fail("cp", &e); goto done; }

    in = gb_open_read(src, &e);
    if (in == NULL) { rc = gbcli_fail("cp", &e); goto done; }

    out = gb_open_write(dst, &e);
    if (out == NULL) { rc = gbcli_fail("cp", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("cp"), &a, 1, &e) != 0) {
        rc = gbcli_fail("cp", &e);
        goto done;
    }

    if (gb_copy_meta(in, out, &e) != 0) { rc = gbcli_fail("cp", &e); goto done; }

    /* the count is the header's, not the stream's: a pipe cannot be
     * measured at open, so a short stream and a long one are both
     * found here, and neither is copied under the declared shape. */
    if (gb_format_get(in) == GB_ASCII_FLOAT) {
        /* an ascii binary has no fixed element width, so it is copied
         * by value and re-emitted rather than by raw bytes. */
        float buf[4096];

        left = gb_size(in);
        while (left > 0) {
            size_t want = left > 4096 ? 4096 : (size_t)left;

            got = gb_read_floats(in, buf, want, &e);
            if (got < 0) { rc = gbcli_fail("cp", &e); goto done; }
            if ((size_t)got < want) {
                fprintf(stderr, "cp: the input ended early\n");
                rc = 1;
                goto done;
            }
            if (gb_write_floats(out, buf, (size_t)got, &e) < 0) {
                rc = gbcli_fail("cp", &e);
                goto done;
            }
            left -= got;
        }
        got = gb_read_floats(in, buf, 1, &e);
    } else {
        unsigned char buf[CHUNK];

        if (gb_size(in) > INT64_MAX / (int64_t)gb_esize(in)) {
            fprintf(stderr, "cp: the input's byte count overflows int64\n");
            rc = 1;
            goto done;
        }
        left = gb_size(in) * (int64_t)gb_esize(in);
        while (left > 0) {
            size_t want = left > CHUNK ? CHUNK : (size_t)left;

            got = gb_read_raw(in, buf, want, &e);
            if (got < 0) { rc = gbcli_fail("cp", &e); goto done; }
            if ((size_t)got < want) {
                fprintf(stderr, "cp: the input ended early\n");
                rc = 1;
                goto done;
            }
            if (gb_write_raw(out, buf, (size_t)got, &e) < 0) {
                rc = gbcli_fail("cp", &e);
                goto done;
            }
            left -= got;
        }
        got = gb_read_raw(in, buf, 1, &e);
    }
    if (got < 0) { rc = gbcli_fail("cp", &e); goto done; }
    if (got > 0) {
        fprintf(stderr, "cp: the input holds more than the header declares\n");
        rc = 1;
        goto done;
    }

done:
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("cp", &e);
    gbcli_free(&a);
    return rc;
}
