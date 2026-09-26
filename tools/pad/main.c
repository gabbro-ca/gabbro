/* the pad tool: Pad a hypercube with zeros.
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
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "fmt.h"
#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

int gb_tool_pad(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in  = NULL;
    gb_file       *out = NULL;
    unsigned char *row = NULL;  /* one padded output row of axis 1 */
    int            nin[GB_MAX_DIM + 1];
    int            nout[GB_MAX_DIM + 1];
    int            beg[GB_MAX_DIM + 1];
    int            nd, ax, ascii;
    size_t         esize, rowbytes;
    int64_t        otr, t;
    ssize_t        got;
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("pad"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("pad", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("pad"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("pad %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("pad"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("pad", &e); goto done; }

    nd = gb_ndim(in);
    for (ax = nd + 1; ax <= GB_MAX_DIM; ax++) {
        char key[16];
        int  fam;
        static const char *fmt[] = { "beg%d", "end%d", "n%dout" };

        for (fam = 0; fam < 3; fam++) {
            snprintf(key, sizeof key, fmt[fam], ax);
            if (gbcli_has(&a, key)) {
                fprintf(stderr,
                        "pad: axis %d outside the input's %d\n", ax, nd);
                rc = 1;
                goto done;
            }
        }
    }

    /* the whole padding is settled and checked before the output
     * exists, so a refusal leaves nothing behind. */
    for (ax = 1; ax <= nd; ax++) {
        char    bkey[16], ekey[16], okey[16];
        int     end;
        int64_t sum;                    /* beg + n + end, past int */

        snprintf(bkey, sizeof bkey, "beg%d",  ax);
        snprintf(ekey, sizeof ekey, "end%d",  ax);
        snprintf(okey, sizeof okey, "n%dout", ax);

        nin[ax] = gb_axis_get(in, ax).n;
        beg[ax] = gbcli_int(&a, bkey, 0);
        end     = gbcli_int(&a, ekey, 0);
        if (beg[ax] < 0 || end < 0) {
            fprintf(stderr, "pad: negative padding on axis %d\n", ax);
            rc = 1;
            goto done;
        }
        sum = (int64_t)beg[ax] + nin[ax] + end;
        if (gbcli_has(&a, okey)) {
            int total = gbcli_int(&a, okey, 0);

            if (gbcli_has(&a, ekey)) {
                if (total != sum) {
                    fprintf(stderr,
                            "pad: %s=%d disagrees with beg+n+end=%lld\n",
                            okey, total, (long long)sum);
                    rc = 1;
                    goto done;
                }
            } else {
                sum = (int64_t)total;
                if (sum - beg[ax] - nin[ax] < 0) {
                    fprintf(stderr,
                            "pad: %s=%d holds less than the axis; pad "
                            "never removes anything\n", okey, total);
                    rc = 1;
                    goto done;
                }
            }
        }
        if (sum > INT_MAX) {
            fprintf(stderr, "pad: axis %d would hold %lld samples, past "
                    "the int limit\n", ax, (long long)sum);
            rc = 1;
            goto done;
        }
        nout[ax] = (int)sum;
    }
    if (gb_shape_size(nout + 1, nd) < 0) {
        fprintf(stderr, "pad: the padded shape n1*..*n%d overflows int64\n",
                nd);
        rc = 1;
        goto done;
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("pad", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("pad"), &a, 1, &e) != 0) {
        rc = gbcli_fail("pad", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("pad", &e);
        goto done;
    }
    for (ax = 1; ax <= nd; ax++) {
        gb_axis oax = gb_axis_get(in, ax);

        oax.n  = nout[ax];
        oax.o  = gb_snap(oax.o - (double)beg[ax] * oax.d);
        if (gb_axis_set(out, ax, oax, &e) != 0) {
            rc = gbcli_fail("pad", &e);
            goto done;
        }
    }

    ascii    = gb_format_get(in) == GB_ASCII_FLOAT;
    esize    = ascii ? sizeof(float) : gb_esize(in);
    rowbytes = (size_t)nout[1] * esize;
    row      = malloc(rowbytes);
    if (row == NULL) {
        fprintf(stderr, "pad: out of memory\n");
        rc = 1;
        goto done;
    }

    otr = 1;
    for (ax = 2; ax <= nd; ax++) otr *= nout[ax];

    /* rows of the output in order: one inside the input's box carries
     * the next input row between its zero margins, one outside is
     * zeros end to end. the mapping is monotonic, so the input is
     * read exactly once, in order. */
    for (t = 0; t < otr; t++) {
        int64_t rest   = t;
        int     inside = 1;

        for (ax = 2; ax <= nd; ax++) {
            int idx = (int)(rest % nout[ax]) - beg[ax];

            rest /= nout[ax];
            if (idx < 0 || idx >= nin[ax]) inside = 0;
        }
        memset(row, 0, rowbytes);
        if (inside) {
            unsigned char *at = row + (size_t)beg[1] * esize;

            if (ascii)
                got = gb_read_floats(in, (float *)(void *)at,
                                     (size_t)nin[1], &e);
            else
                got = gb_read_raw(in, at, (size_t)nin[1] * esize, &e);
            if (got < 0) { rc = gbcli_fail("pad", &e); goto done; }
            if ((ascii && got < (ssize_t)nin[1]) ||
                (!ascii && (size_t)got < (size_t)nin[1] * esize)) {
                fprintf(stderr, "pad: the input ended early\n");
                rc = 1;
                goto done;
            }
        }
        if (ascii)
            got = gb_write_floats(out, (const float *)(const void *)row,
                                  (size_t)nout[1], &e);
        else
            got = gb_write_raw(out, row, rowbytes, &e);
        if (got < 0) { rc = gbcli_fail("pad", &e); goto done; }
    }

done:
    free(row);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("pad", &e);
    gbcli_free(&a);
    return rc;
}
