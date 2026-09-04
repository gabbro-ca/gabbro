/* the window tool: Keep a portion of a hypercube.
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
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "fmt.h"
#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

int gb_tool_window(int argc, char **argv)
{
    gb_args        a;
    gb_error       e;
    gb_file       *in  = NULL;
    gb_file       *out = NULL;
    unsigned char *tr  = NULL;  /* one input row of axis 1        */
    unsigned char *row = NULL;  /* the selected part of that row  */
    gb_win         w[GB_MAX_DIM + 1];
    gb_axis        oax[GB_MAX_DIM + 1];
    int            nin[GB_MAX_DIM + 1];
    int            nd, ax, i, nu;
    size_t         esize;
    int64_t        ntr, t;
    int            ascii;
    int            rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("window"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("window", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("window"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("window %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("window"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("window", &e); goto done; }

    nd = gb_ndim(in);
    for (ax = nd + 1; ax <= GB_MAX_DIM; ax++) {
        char key[16];
        int  fam;
        static const char *fmt[] = { "n%d", "f%d", "j%d", "min%d", "max%d" };

        for (fam = 0; fam < 5; fam++) {
            snprintf(key, sizeof key, fmt[fam], ax);
            if (gbcli_has(&a, key)) {
                fprintf(stderr,
                        "window: axis %d outside the input's %d\n", ax, nd);
                rc = 1;
                goto done;
            }
        }
    }

    /* the whole window is settled and checked before the output
     * exists, so a refusal leaves nothing behind. */
    for (ax = 1; ax <= nd; ax++) {
        gb_axis iax = gb_axis_get(in, ax);

        nin[ax] = iax.n;
        if (gbcli_axis_window(&a, "window", ax, iax, &w[ax]) != 0) {
            rc = 1;
            goto done;
        }
        oax[ax]    = iax;
        oax[ax].n  = w[ax].n;
        oax[ax].o  = gb_snap(iax.o + (double)w[ax].f * iax.d);
        oax[ax].d  = gb_snap(iax.d * (double)w[ax].j);
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("window", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("window"), &a, 1, &e) != 0) {
        rc = gbcli_fail("window", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("window", &e);
        goto done;
    }

    /* squeezing moves every length-1 axis behind the others, axes
     * keeping their order otherwise. the binary does not care: a
     * length-1 axis contributes nothing to the linearization. */
    nu = 0;
    if (gbcli_bool(&a, "squeeze", 1)) {
        int fell_back = 0;

        for (ax = 1; ax <= nd; ax++)
            if (oax[ax].n > 1) {
                if (gb_axis_set(out, ++nu, oax[ax], &e) != 0) {
                    rc = gbcli_fail("window", &e);
                    goto done;
                }
            }
        if (nu == 0) {  /* every axis is length 1; keep the first */
            if (gb_axis_set(out, ++nu, oax[1], &e) != 0) {
                rc = gbcli_fail("window", &e);
                goto done;
            }
            fell_back = 1;
        }
        for (ax = 1; ax <= nd; ax++)
            if (oax[ax].n == 1 && !(fell_back && ax == 1)) {
                if (gb_axis_set(out, ++nu, oax[ax], &e) != 0) {
                    rc = gbcli_fail("window", &e);
                    goto done;
                }
            }
    } else {
        for (ax = 1; ax <= nd; ax++)
            if (gb_axis_set(out, ax, oax[ax], &e) != 0) {
                rc = gbcli_fail("window", &e);
                goto done;
            }
    }

    ascii = gb_format_get(in) == GB_ASCII_FLOAT;
    esize = ascii ? sizeof(float) : gb_esize(in);
    tr    = malloc((size_t)nin[1] * esize);
    row   = malloc((size_t)w[1].n * esize);
    if (tr == NULL || row == NULL) {
        fprintf(stderr, "window: out of memory\n");
        rc = 1;
        goto done;
    }

    ntr = 1;
    for (ax = 2; ax <= nd; ax++) ntr *= nin[ax];

    for (t = 0; t < ntr; t++) {
        int64_t rest = t;
        int     keep = 1;
        ssize_t got;

        for (ax = 2; ax <= nd; ax++) {
            int idx = (int)(rest % nin[ax]) - w[ax].f;

            rest /= nin[ax];
            if (idx < 0 || idx % w[ax].j != 0 || idx / w[ax].j >= w[ax].n)
                keep = 0;
        }

        /* an unselected row still has to be consumed: the input may
         * be a pipe, which cannot seek. */
        if (ascii)
            got = gb_read_floats(in, (float *)(void *)tr,
                                 (size_t)nin[1], &e);
        else
            got = gb_read_raw(in, tr, (size_t)nin[1] * esize, &e);
        if (got < 0) { rc = gbcli_fail("window", &e); goto done; }
        if ((size_t)got < (ascii ? (size_t)nin[1]
                                 : (size_t)nin[1] * esize)) {
            fprintf(stderr, "window: the input ended early\n");
            rc = 1;
            goto done;
        }
        if (!keep) continue;

        for (i = 0; i < w[1].n; i++)
            memcpy(row + (size_t)i * esize,
                   tr + ((size_t)w[1].f + (size_t)i * (size_t)w[1].j) * esize,
                   esize);
        if (ascii)
            got = gb_write_floats(out, (const float *)(const void *)row,
                                  (size_t)w[1].n, &e);
        else
            got = gb_write_raw(out, row, (size_t)w[1].n * esize, &e);
        if (got < 0) { rc = gbcli_fail("window", &e); goto done; }
    }

done:
    free(tr);
    free(row);
    gb_close(in, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("window", &e);
    gbcli_free(&a);
    return rc;
}
